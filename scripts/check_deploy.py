"""
部署自检 —— 上线前与上线后都该跑一遍

用法：
    python scripts/check_deploy.py                # 全部检查（部署后运行）
    python scripts/check_deploy.py --local-only   # 仅本地检查（构建阶段运行）
    python scripts/check_deploy.py --quiet        # 精简输出

为什么需要这个脚本
------------------
这个项目有一个危险的容错设计：机器学习模型缺失时**不会报错**，
而是静默降级为纯 PMV 基线。开发期这是优点（模型没训练好也能跑通流程），
但在线上意味着「服务看着一切正常，推荐结果却和训练时不一样」。

而模型文件 models/bias_correction.pkl 恰好被 .gitignore 排除，
任何「git clone 到服务器」的部署方式都会漏掉它。等发现时往往是
演示当天。所以这里把它做成硬性检查。

退出码：0 = 全部通过；1 = 存在失败项。
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PASS: list[str] = []
WARN: list[str] = []
FAIL: list[str] = []


def ok(name: str, detail: str = "") -> None:
    PASS.append(name)
    print(f"  [OK]   {name}" + (f"  —— {detail}" if detail else ""))


def warn(name: str, detail: str = "") -> None:
    WARN.append(name)
    print(f"  [警告] {name}" + (f"  —— {detail}" if detail else ""))


def bad(name: str, detail: str = "") -> None:
    FAIL.append(name)
    print(f"  [失败] {name}" + (f"  —— {detail}" if detail else ""))


# ==================================================================
def check_runtime() -> None:
    print("\n[1] 运行环境")
    import os

    v = sys.version_info
    if v >= (3, 10):
        ok("Python 版本", f"{v.major}.{v.minor}.{v.micro}")
    else:
        bad("Python 版本过低", f"{v.major}.{v.minor}，需 3.10+")

    env = os.getenv("APP_ENV", "development")
    if env == "production":
        ok("运行环境", "production")
    else:
        warn("运行环境", f"当前为 {env}，公网部署应设为 production"
                         "（production 会关闭调试信息与自动重载）")


def check_files() -> None:
    print("\n[2] 必需文件")
    import config as cfg

    # ⚠️ 关键项：模型文件在 .gitignore 中，git clone 不会带下来
    model = cfg.BaseConfig.MODELS_DIR / "bias_correction.pkl"
    if model.exists():
        size = model.stat().st_size / 1024 / 1024
        ok("机器学习模型", f"{model.name}  {size:.1f} MB")
    else:
        bad(
            "机器学习模型缺失",
            f"{model} 不存在。该文件已加入 .gitignore，"
            "从 git 拉取代码部署时不会被带下来。"
            "请用 scp/rsync 单独上传，或在服务器上运行 "
            "scripts/train_correction_model.py 重新生成"
            "（需先下载训练数据集）。缺少它系统不报错，"
            "但会静默降级为纯 PMV 基线。",
        )

    city = cfg.BaseConfig.DATA_DIR / "china_cities.csv"
    if city.exists():
        ok("城市检索库", f"{city.name}  {city.stat().st_size / 1024:.0f} KB")
    else:
        bad("城市检索库缺失", f"{city} 不存在，城市搜索将退化为仅在线检索")

    if cfg.BaseConfig.GARMENT_CSV.exists():
        ok("服装热阻字典", cfg.BaseConfig.GARMENT_CSV.name)
    else:
        bad("服装热阻字典缺失", str(cfg.BaseConfig.GARMENT_CSV))

    for sub in ("templates", "static"):
        d = ROOT / "app" / sub
        if d.is_dir() and any(d.iterdir()):
            ok(f"前端资源 app/{sub}")
        else:
            bad(f"前端资源 app/{sub} 缺失或为空")


def check_model() -> None:
    print("\n[3] 模型加载与推理")
    try:
        from app.services.correction import BiasCorrector, get_corrector
    except Exception as exc:  # noqa: BLE001
        bad("导入修正服务", f"{type(exc).__name__}: {exc}")
        return

    # ---- 先独立加载一次，捕获 pickle 的跨版本反序列化告警 ----
    #
    # 模型是用 pickle 序列化的。若运行环境的 scikit-learn 版本与训练时不同，
    # sklearn 会抛 InconsistentVersionWarning，官方提示「可能导致代码失效
    # 或结果错误」。这类问题不会让服务崩溃，只会让推荐结果悄悄变得不可信，
    # 正好属于本脚本要拦下的那类隐患。
    try:
        import warnings

        from sklearn.exceptions import InconsistentVersionWarning

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            BiasCorrector()  # 重新加载以触发告警（get_corrector 会缓存，抓不到）
        mismatches = [w for w in caught
                      if issubclass(w.category, InconsistentVersionWarning)]

        if mismatches:
            w0 = mismatches[0]
            bad(
                "scikit-learn 版本与训练模型时不一致",
                f"模型由 {getattr(w0, 'original_version', '?')} 训练，"
                f"当前环境为 {getattr(w0, 'current_version', '?')}"
                f"（涉及 {len(mismatches)} 个估计器）。"
                "跨版本反序列化官方提示可能导致结果错误。"
                "解决办法：把 requirements.txt 中的 scikit-learn 锁到训练版本，"
                "或在当前环境重新运行 scripts/train_correction_model.py。",
            )
        else:
            import sklearn

            ok("scikit-learn 版本与模型匹配", f"v{sklearn.__version__}")
    except ImportError:
        pass  # 未安装 sklearn 时由后续检查兜住

    c = get_corrector()
    if not c.available:
        bad("模型加载", c.reason or "不可用")
        return
    ok("模型加载", f"训练元信息 {c.meta or '（无）'}")

    # 真实推理一次，确认模型能跑而不只是能读
    from app.services.thermal import solve_optimal_clo

    try:
        r = solve_optimal_clo(ta=10.0, vr=0.15, rh=55.0, met=1.2)
        ml = c.correct(ta=10.0, rh=55.0, vel=0.15, met=1.2,
                       pmv_baseline=r.target_clo)
        if ml is None:
            bad("模型推理", "correct() 返回 None")
        else:
            ok("模型推理", f"10℃ 工况：PMV 基线 {r.target_clo:.2f} clo → "
                           f"ML 修正 {ml:.2f} clo")
    except Exception as exc:  # noqa: BLE001
        bad("模型推理", f"{type(exc).__name__}: {exc}")


def check_database() -> None:
    print("\n[4] 数据库")
    import config as cfg

    url = cfg.BaseConfig.DATABASE_URL
    if url.startswith("sqlite"):
        ok("数据库类型", "SQLite（单机部署足够；多实例需换 MySQL/PostgreSQL）")
    else:
        ok("数据库类型", url.split("://", 1)[0])

    try:
        from sqlalchemy import text

        from app.db import init_db, session_scope
        from app.models import GarmentCategory

        # 全新容器里数据库文件尚不存在，必须先建表再查，
        # 否则会因「no such table」误判为数据库故障（镜像构建阶段就是这种情形）。
        init_db()

        with session_scope() as s:
            s.execute(text("SELECT 1"))
            n_cat = s.query(GarmentCategory).count()

        if n_cat > 0:
            ok("服装类别已灌入", f"{n_cat} 条")
        else:
            # 首次启动时 create_app() 会自动灌入，这里补灌一次以便自检可独立运行
            from scripts.init_db import seed_categories

            seed_categories()
            with session_scope() as s:
                n_cat = s.query(GarmentCategory).count()
            if n_cat > 0:
                ok("服装类别已灌入", f"{n_cat} 条（本次自检时补灌）")
            else:
                bad("服装类别为空", "seed_categories() 执行后仍无数据，请检查服装热阻字典")
    except Exception as exc:  # noqa: BLE001
        bad("数据库", f"{type(exc).__name__}: {exc}")


def check_writable() -> None:
    print("\n[5] 目录可写性")
    import config as cfg

    for name, d in (("data", cfg.BaseConfig.DATA_DIR),
                    ("models", cfg.BaseConfig.MODELS_DIR)):
        try:
            d.mkdir(parents=True, exist_ok=True)
            probe = d / ".write_probe"
            probe.write_text("x", encoding="utf-8")
            probe.unlink()
            ok(f"{name}/ 可写")
        except Exception as exc:  # noqa: BLE001
            bad(f"{name}/ 不可写", f"{type(exc).__name__}: {exc}")


def check_secrets() -> None:
    print("\n[6] 配置安全")
    import os

    import config as cfg

    secret = cfg.BaseConfig.SECRET_KEY
    if secret == "dev-secret-key-change-me":
        if os.getenv("APP_ENV", "development") == "production":
            bad(
                "SECRET_KEY 仍为默认值",
                "生产环境必须改为随机字符串，否则任何人可伪造登录会话。"
                '生成方式：python -c "import secrets;print(secrets.token_hex(32))"',
            )
        else:
            warn("SECRET_KEY 为默认值", "开发环境可接受，部署前务必更换")
    elif len(secret) < 16:
        warn("SECRET_KEY 偏短", f"长度 {len(secret)}，建议 32 字节以上")
    else:
        ok("SECRET_KEY", f"已自定义（长度 {len(secret)}）")

    if (ROOT / ".env").exists():
        ok(".env 存在（本地开发）")
    else:
        warn(".env 不存在", "将使用 config.py 中的默认值；容器部署通常靠环境变量注入，属正常")

    if (ROOT / ".env").exists() and not (ROOT / ".gitignore").exists():
        warn(".gitignore 缺失", ".env 可能被误提交到版本库")


def check_network() -> None:
    print("\n[7] 外部依赖连通性")
    import config as cfg
    import requests

    url = cfg.BaseConfig.WEATHER_BASE_URL
    params = {"latitude": 29.0784, "longitude": 119.6474,
              "current": "temperature_2m"}
    timeout = cfg.BaseConfig.WEATHER_TIMEOUT

    # Open-Meteo 在国内网络下偶发连接超时（实测约三次里有一次），
    # 单次失败不足以判定「接口不可用」。因此重试三次再下结论，
    # 避免自动化部署流程被偶发网络抖动误判为失败。
    last_err = ""
    for attempt in range(1, 4):
        try:
            t0 = time.perf_counter()
            r = requests.get(url, params=params, timeout=timeout)
            cost = time.perf_counter() - t0
            if r.status_code == 200:
                tmp = r.json().get("current", {}).get("temperature_2m")
                retry_note = f"，第 {attempt} 次尝试才成功" if attempt > 1 else ""
                ok("气象接口", f"Open-Meteo 可达，金华当前 {tmp}℃"
                               f"（{cost:.1f}s{retry_note}）")
                return
            last_err = f"HTTP {r.status_code}"
        except Exception as exc:  # noqa: BLE001
            last_err = f"{type(exc).__name__}: {exc}"
        if attempt < 3:
            time.sleep(2)

    bad(
        "气象接口不可达",
        f"连续 3 次失败，最后一次：{last_err}。"
        "服务不会崩溃（首页会显示取数失败提示），但核心功能不可用。"
        "注意：国内服务器出网通常正常，若持续失败请检查安全组出方向规则；"
        "若只是偶发超时，可忽略——系统有 30 分钟气象缓存兜底。",
    )


# ==================================================================
def main() -> int:
    ap = argparse.ArgumentParser(description="部署自检")
    ap.add_argument("--local-only", action="store_true",
                    help="仅做本地检查（跳过外网与密钥检查），供镜像构建阶段使用")
    ap.add_argument("--quiet", action="store_true", help="精简输出")
    args = ap.parse_args()

    print("=" * 70)
    print("  部署自检" + ("（仅本地检查）" if args.local_only else "（完整检查）"))
    print("=" * 70)

    check_runtime()
    check_files()
    check_model()
    check_database()
    check_writable()
    if not args.local_only:
        check_secrets()
        check_network()

    print("\n" + "=" * 70)
    print(f"  通过 {len(PASS)} 项，警告 {len(WARN)} 项，失败 {len(FAIL)} 项")
    print("=" * 70)

    if FAIL:
        print("\n必须解决的问题：")
        for f in FAIL:
            print(f"  · {f}")
        return 1

    if WARN:
        print("\n建议关注：")
        for w in WARN:
            print(f"  · {w}")

    print("\n自检通过，可以上线。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
