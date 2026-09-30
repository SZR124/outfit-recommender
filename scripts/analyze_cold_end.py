"""
端到端检查：低温下系统究竟推荐什么

为什么要查
----------
训练数据（ASHRAE 现场调研）的温度范围是 10.1~39.8℃，**10℃ 以下没有任何样本**。
随机森林在训练分布之外只能返回最近的叶均值，实测在 -10~10℃ 区间一律输出
约 1.1~1.2 clo，而 PMV 理论解在同样条件下是 2.99~3.00 clo（封顶）。

若系统直接把 ML 输出当作目标热阻，冬季就会推荐严重偏薄的搭配。金华冬季
常见 0~10℃，这直接影响系统在真实使用中的可用性。

本脚本沿温度轴跑**真实的推荐流水线**，看目标热阻与最终搭配是否合理。
不写入任何文件（persist=False）。
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.gettempdir()) / "outfit_cold.db"
if _TMP.exists():
    _TMP.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + _TMP.as_posix()

from app import create_app  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.models import User, WardrobeItem  # noqa: E402
from app.services.pipeline import build_recommendation  # noqa: E402
from app.services.weather import Weather  # noqa: E402

app = create_app()
# 诊断脚本用测试客户端，不是浏览器、拿不到 CSRF 令牌
app.config["WTF_CSRF_ENABLED"] = False
c = app.test_client()
c.post("/auth/register", data={"username": "cold", "password": "cold12345",
                               "password2": "cold12345"}, follow_redirects=True)
c.post("/auth/login", data={"username": "cold", "password": "cold12345"},
       follow_redirects=True)
# 套用学生基础款衣柜（含冬装），确保衣柜本身不是瓶颈
c.post("/wardrobe/apply-template/student_basic", follow_redirects=True)

with session_scope() as s:
    u = s.query(User).filter_by(username="cold").one()
    items = s.query(WardrobeItem).filter_by(user_id=u.id).all()
    warmest = max((it.effective_clo, it.category.name) for it in items
                  if it.effective_clo)
    print(f"  衣柜 {len(items)} 件；单件最高热阻 {warmest[0]} clo（{warmest[1]}）")

print()
print(f"  {'气温':>5}{'PMV基线':>10}{'ML修正':>10}{'最终目标':>10}"
      f"{'可行':>6}  推荐搭配")
print("  " + "-" * 78)

for t in (-10, -5, 0, 5, 10, 15, 20, 25, 30, 35):
    w = Weather(ta=float(t), apparent_ta=float(t) - 1, rh=60.0,
                wind_speed=2.0, precip_prob=0.0, precip=0.0,
                weather_code=0, city_name="金华")
    with session_scope() as s:
        u = s.query(User).filter_by(username="cold").one()
        r = build_recommendation(s, u, w, activity="sitting", persist=False)

    names = ""
    if r.candidates:
        top = r.candidates[0]
        names = " + ".join(x["name"] for x in top["items"] if x.get("name"))
        got = top.get("total_clo")
    else:
        got = None

    print(f"  {t:>5}{r.target_raw:>10.3f}{r.target_ml:>10.3f}"
          f"{r.target_user:>10.3f}{str(r.feasible):>6}  "
          f"{names[:44] if names else '（无候选）'}"
          + (f"  共 {got:.2f} clo" if got else ""))

print()
print("  说明：PMV基线 = 理论最优热阻；ML修正 = 机器学习修正后；")
print("        最终目标 = 叠加用户个性化后的目标热阻（搭配搜索以此为准）。")
