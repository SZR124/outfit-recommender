"""
机器学习偏差修正服务

作用
----
PMV 模型给出的是**理论最优着装热阻**。但用 82,733 条真实热舒适调研数据
检验后发现：PMV 基线预测实际着装热阻的 MAE 为 0.3557 clo，R² 为 **−1.5436**
（负值意味着比直接取均值还差）。经机器学习修正后 MAE 降至 0.1238，
**降低 65.2%**（详见 docs 与 results/ 下的实验产物）。

本模块把训练好的修正模型封装为服务，供推荐流水线调用。

设计要点
--------
1. **可降级**：模型文件缺失或依赖不全时自动退回 PMV 基线，不影响系统运行。
   这一点很重要——模型是训练产物，不应成为系统能否启动的前提。

2. **兜底取训练集分布**：室外温度、年龄等字段在访客模式或用户未填资料时为缺失，
   兜底值取自训练集的中位数（随模型包一起保存），而非硬编码常数，
   保证兜底值与模型见过的数据分布一致。

3. **输入口径与训练时严格一致**：特征顺序、单位、编码方式必须与
   scripts/train_correction_model.py 完全对应，否则会静默产生错误结果。
   故特征名随模型包一起保存，推理时按名取值而非按位置。
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import numpy as np

# 使本模块可直接运行（python app/services/correction.py）做自检：
# 直接执行脚本时 Python 只把脚本所在目录加入 sys.path，项目根目录不在其中。
_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import config  # noqa: E402

MODEL_PATH = config.BaseConfig.MODELS_DIR / "bias_correction.pkl"


def _season_code(month: int) -> int:
    """月份 → 季节编码，与训练脚本的 SEASON_MAP 保持一致。"""
    if month in (3, 4, 5):
        return 2   # spring
    if month in (6, 7, 8):
        return 0   # summer
    if month in (9, 10, 11):
        return 3   # autumn
    return 1       # winter


class BiasCorrector:
    """PMV 理论基线的机器学习修正器。"""

    def __init__(self, model_path: Path | None = None):
        self.path = Path(model_path or MODEL_PATH)
        self._bundle: dict | None = None
        self._load_error: str | None = None
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            self._load_error = "模型文件不存在（可运行 scripts/train_correction_model.py 生成）"
            return
        try:
            import joblib

            self._bundle = joblib.load(self.path)
            if not isinstance(self._bundle, dict) or "model" not in self._bundle:
                self._bundle = None
                self._load_error = "模型文件格式不符"
        except Exception as exc:  # noqa: BLE001 - 任何加载失败都应降级而非崩溃
            self._bundle = None
            self._load_error = f"{type(exc).__name__}: {exc}"

    # ---------------- 状态 ----------------
    @property
    def available(self) -> bool:
        return self._bundle is not None

    @property
    def reason(self) -> str:
        return self._load_error or ""

    @property
    def meta(self) -> dict:
        return (self._bundle or {}).get("train_meta", {})

    # ---------------- 训练适用域 ----------------
    @property
    def domain(self) -> tuple[float, float] | None:
        """
        训练时的气温适用域 (ta_min, ta_max)。

        模型包里没记录时返回 None——此时不做域外回退，行为与改动前一致，
        保证旧模型文件仍可正常使用。
        """
        m = self.meta
        lo, hi = m.get("ta_min"), m.get("ta_max")
        if lo is None or hi is None:
            return None
        try:
            return float(lo), float(hi)
        except (TypeError, ValueError):
            return None

    def domain_weight(self, ta: float) -> float:
        """
        返回「回退到理论基线的比重」：0 = 完全采信模型，1 = 完全用基线。

        域内返回 0；域外按超出距离在 ML_DOMAIN_MARGIN 宽度内线性过渡到 1。
        模型不可用、未记录适用域、或功能被关闭时一律返回 0（即不干预）。
        """
        if not self.available or not config.BaseConfig.ML_DOMAIN_FALLBACK:
            return 0.0
        dom = self.domain
        if dom is None:
            return 0.0

        lo, hi = dom
        if lo <= ta <= hi:
            return 0.0

        beyond = (lo - ta) if ta < lo else (ta - hi)
        margin = config.BaseConfig.ML_DOMAIN_MARGIN
        if margin <= 0:
            return 1.0
        return min(beyond / margin, 1.0)

    def domain_note(self, ta: float) -> str:
        """生成给用户看的说明；域内返回空串。"""
        w = self.domain_weight(ta)
        if w <= 0:
            return ""
        dom = self.domain
        if dom is None:
            return ""
        lo, hi = dom
        where = "低于" if ta < lo else "高于"
        if w >= 1.0:
            action = "已改用理论计算"
        else:
            action = f"已按 {w * 100:.0f}% 的比重并回理论计算"
        return (
            f"气温 {ta:.1f}℃ {where}模型训练范围（{lo:.1f}~{hi:.1f}℃），"
            f"{action}，结果仅供参考"
        )

    # ---------------- 推理 ----------------
    def correct(
        self,
        ta: float,
        rh: float,
        vel: float,
        met: float,
        pmv_baseline: float,
        tr: float | None = None,
        t_out: float | None = None,
        month: int | None = None,
        gender: str | None = None,
        birth_year: int | None = None,
    ) -> float | None:
        """
        对 PMV 基线热阻做修正。

        返回修正后的热阻 (clo)；模型不可用时返回 None，由调用方决定降级策略。

        参数
        ----
        ta           空气温度 (℃)
        rh           相对湿度 (%)
        vel          相对风速 (m/s)
        met          代谢率 (met)
        pmv_baseline PMV 反解得到的理论最优热阻 (clo) —— 作为特征之一送入模型
        tr           平均辐射温度 (℃)，缺省取 ta
        t_out        室外温度 (℃)，缺省取训练集中位数
        month        月份，用于推导季节编码，缺省取当前月
        gender       性别字符串，缺省视为未知 (0.5)
        birth_year   出生年份，用于推导年龄，缺省取训练集中位数
        """
        if not self.available:
            return None

        b = self._bundle
        defaults = b.get("feature_defaults", {})
        model = b["model"]

        # ---- 逐特征构造，顺序按模型包中记录的特征名 ----
        age = defaults.get("age", 30.0)
        if birth_year:
            age = max(10.0, min(90.0, dt.date.today().year - int(birth_year)))

        g = defaults.get("gender_code", 0.5)
        if gender:
            gs = str(gender).strip().lower()
            if gs in ("male", "man", "m", "男"):
                g = 0.0
            elif gs in ("female", "woman", "f", "女"):
                g = 1.0

        month = month or dt.date.today().month

        values = {
            "ta": float(ta),
            "tr": float(tr if tr is not None else ta),
            "rh": float(rh),
            "vel": float(vel),
            "met": float(met),
            "t_out": float(t_out if t_out is not None else defaults.get("t_out", ta)),
            "season_code": float(_season_code(month)),
            "gender_code": float(g),
            "age": float(age),
            "pmv_baseline": float(pmv_baseline),
        }

        try:
            vec = np.array([[values[name] for name in b["features"]]], dtype=float)
            out = float(model.predict(vec)[0])
        except Exception:  # noqa: BLE001 - 推理异常同样降级
            return None

        # 物理边界：着装热阻不会为负，也不应超出日常服装可达范围
        return max(0.0, min(2.6, out))


# ---------------- 模块级单例（避免每次请求重复加载 18 MB 模型） ----------------
_corrector: BiasCorrector | None = None


def get_corrector() -> BiasCorrector:
    global _corrector
    if _corrector is None:
        _corrector = BiasCorrector()
    return _corrector


def preload_corrector() -> tuple[bool, str]:
    """
    主动加载模型，供部署时预热。

    为什么需要
    ----------
    BiasCorrector 是懒加载单例：首次调用 get_corrector() 才读盘，
    而 18 MB 的随机森林实测加载耗时约 11 秒。公网部署后若不做预热，
    第一个访问的用户要白等这 11 秒，还可能撞上网关超时并把
    502 抛给用户；若这位用户恰好是来验收的老师，体验会很差。

    与 gunicorn 的配合
    ------------------
    配合 `gunicorn --preload` 使用时，本函数在**主进程**执行一次，
    随后 fork 出的各 worker 通过写时复制共享已加载的模型，
    因此内存占用与 worker 数量无关（实测模型驻留约 198 MB，
    不预热时 4 个 worker 会各占一份，白白多花约 600 MB）。

    返回 (是否可用, 说明文字)。
    """
    c = get_corrector()
    if c.available:
        return True, f"模型已加载（{c.path.name}）"
    return False, c.reason or "模型不可用"


if __name__ == "__main__":  # 手动自检：python app/services/correction.py
    c = get_corrector()
    print("=" * 68)
    print("机器学习偏差修正服务自检")
    print("=" * 68)
    print(f"  模型可用：{c.available}")
    if not c.available:
        print(f"  原因：{c.reason}")
        raise SystemExit(0)
    print(f"  模型信息：{c.meta}")
    print()

    from app.services.thermal import solve_optimal_clo

    print(f"  {'气温':>7}{'PMV基线':>10}{'ML修正':>10}{'差值':>9}")
    print("  " + "-" * 38)
    for t in (0, 5, 10, 15, 20, 25, 30, 35):
        r = solve_optimal_clo(ta=t, vr=0.15, rh=55.0, met=1.2)
        ml = c.correct(ta=t, rh=55.0, vel=0.15, met=1.2, pmv_baseline=r.target_clo)
        if ml is None:
            continue
        print(f"  {t:>6}℃{r.target_clo:>10.2f}{ml:>10.2f}{ml - r.target_clo:>+9.2f}")
