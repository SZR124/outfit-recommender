"""
页面与流程冒烟测试

运行：
    python tests/smoke_test.py

覆盖：
    · 访客模式（未登录即可获得基础推荐）
    · 登录流程
    · 衣柜管理
    · 个性化推荐与反馈提交
    · 调试接口
"""

from __future__ import annotations

import atexit
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 与 pytest 的 conftest 同样先隔离数据库，避免直接运行冒烟脚本时
# 改写 data/outfit_rec.db 里的演示账号、位置和反馈。
_TMP_DIR = Path(tempfile.mkdtemp(prefix="outfit-smoke-"))
os.environ["DATABASE_URL"] = "sqlite:///" + (_TMP_DIR / "smoke.db").as_posix()
atexit.register(shutil.rmtree, _TMP_DIR, ignore_errors=True)
sys.stdout.reconfigure(encoding="utf-8")

from app import create_app  # noqa: E402

PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        PASS.append(name)
        print(f"  \u2713 {name}")
    else:
        FAIL.append(name)
        print(f"  \u2717 {name}   {detail}")


def main() -> int:
    app = create_app()
    app.config["TESTING"] = True
    # 关闭 CSRF：测试客户端不是浏览器、拿不到令牌。
    # CSRF 本身由 tests/test_services.py 的 TestCsrfProtection 单独验证。
    app.config["WTF_CSRF_ENABLED"] = False
    client = app.test_client()

    print("=" * 68)
    print("冒烟测试")
    print("=" * 68)

    # ---------------- 访客模式 ----------------
    print("\n[1] 访客模式：未登录即可获得基础推荐")
    r = client.get("/")
    body = r.get_data(as_text=True)
    check("访客可访问首页", r.status_code == 200, f"status={r.status_code}")

    if "无法获取气象数据" in body:
        check("气象接口可用", False, "气象请求失败，无法验证推荐内容")
    else:
        check("首页显示气象读数", "气温" in body and "体感" in body)
        check("访客获得搭配推荐", "今天搭配" in body and "outfit-name" in body)
        check("显示访客预置衣柜", "系统预置衣柜" in body)
        check("不显示个性化修正数值", "访客模式不启用" in body)
        check("显示注册引导", "登录后" in body and "注册" in body)
        check("不显示反馈表单", "穿着反馈" not in body)

    # ---------------- 日期切换 ----------------
    print("\n[1b] 日期切换（昨天 / 今天 / 明天）")
    if "无法获取气象数据" not in body:
        check("日期切换标签存在", "daynav" in body)
        check("含三个日期标签", all(x in body for x in ("昨天", "今天", "明天")))
        check("默认选中今天", "daynav-item on" in body)
        check("天气区块存在", "hero-metrics" in body)

        for key, expect in (
            ("yesterday", "昨天搭配"),
            ("today", "今天搭配"),
            ("tomorrow", "明天搭配"),
        ):
            sub = client.get(f"/?day={key}").get_data(as_text=True)
            check(f"{key} 视图穿搭标题正确", expect in sub)

        t = client.get("/?day=tomorrow").get_data(as_text=True)
        # 断言「对比块以今天为基准」，而不是某一种固定措辞。
        #
        # 原断言 `"与今天" in t or "比今天" in t` 只在明天与今天温度接近时成立：
        # label 按温差分五档，只有 same 档输出「与今天相当」，warmer/colder 档
        # 输出「略偏暖／略偏冷」，advice 里也只写「今天」。该断言因此依赖实时
        # 天气——实测 2026-10-01 明天比今天低 2.8℃，渲染为「略偏冷／可在今天的
        # 基础上加一件薄层」，功能完全正常但断言失败。
        mc = re.search(r'<div class="hero-cmp[^"]*">(.*?)</div>\s*</div>', t, re.S)
        check("明天视图渲染出对比块", mc is not None)
        check("明天视图对比基准为今天", bool(mc) and "今天" in mc.group(1))

        y = client.get("/?day=yesterday").get_data(as_text=True)
        check("昨天视图显示对比基准占位",
              "hero-cmp" in y and "cmp-none" in y and "对比基准" in y)

        bad = client.get("/?day=bogus").get_data(as_text=True)
        check("非法日期参数回落到今天", "今天搭配" in bad)
    else:
        print("       气象接口不可用，跳过")

    # ---------------- 位置设置 ----------------
    print("\n[1c] 位置设置")
    check("首页含位置切换按钮", "locToggle" in body)
    check("首页含位置面板", "locPanel" in body)
    check("首页含快捷城市", "loc-chip" in body)
    check("首页含浏览器定位按钮", "locGeoBtn" in body)
    check("搭配方案切换器存在", "alt-switch" in body and "outfitRest" in body)
    check("首选方案直接展示", "outfit-first" in body)

    r = client.get("/location/hot")
    check("快捷城市接口", r.status_code == 200 and len(r.get_json()["cities"]) >= 5)

    r = client.get("/location/search?q=杭州")
    j = r.get_json()
    check("城市检索接口", r.status_code == 200 and j["ok"] and len(j["results"]) > 0)
    if j["results"]:
        p = j["results"][0]
        check("检索结果含坐标",
              isinstance(p["latitude"], float) and isinstance(p["longitude"], float))

    r = client.post("/location/set", json={"city": "哈尔滨"})
    j = r.get_json()
    check("设置城市成功", r.status_code == 200 and j["ok"], str(j))
    body2 = client.get("/").get_data(as_text=True)
    check("切换后首页生效", "哈尔滨" in body2)

    r = client.post("/location/set", json={"latitude": 30.29, "longitude": 120.16,
                                           "source": "geolocation"})
    j = r.get_json()
    check("按坐标设置（模拟定位）", r.status_code == 200 and j["ok"], str(j))

    r = client.post("/location/set", json={"latitude": 999, "longitude": 0})
    check("非法坐标被拒绝", r.status_code == 400)

    r = client.post("/location/reset")
    check("恢复默认位置", r.status_code == 200 and r.get_json()["ok"])
    body3 = client.get("/").get_data(as_text=True)
    check("恢复后不再显示哈尔滨", "哈尔滨" not in body3)

    # ---------------- 旧路径兼容 ----------------
    print("\n[2] 路径兼容")
    r = client.get("/recommend/")
    check("/recommend/ 重定向到首页",
          r.status_code == 302 and r.headers.get("Location", "").endswith("/"),
          f"status={r.status_code}")

    # ---------------- 认证 ----------------
    print("\n[3] 认证")
    check("登录页可访问", client.get("/auth/login").status_code == 200)
    check("注册页可访问", client.get("/auth/register").status_code == 200)

    r = client.get("/wardrobe/")
    check("未登录访问衣柜被重定向",
          r.status_code == 302 and "/auth/login" in r.headers.get("Location", ""))

    smoke_user = "smoke_user"
    smoke_pwd = "smoke123456"
    r = client.post(
        "/auth/register",
        data={"username": smoke_user, "password": smoke_pwd, "password2": smoke_pwd},
        follow_redirects=False,
    )
    check("测试账号注册成功", r.status_code == 302, f"status={r.status_code}")
    client.get("/auth/logout")

    r = client.post("/auth/login", data={"username": smoke_user, "password": smoke_pwd},
                    follow_redirects=True)
    body = r.get_data(as_text=True)
    check("测试账号登录成功", r.status_code == 200 and "用户名或密码错误" not in body)
    check("导航显示用户名", smoke_user in body)

    # 冒烟测试自带完整衣柜，后续检查不依赖开发库残留数据。
    client.post("/wardrobe/apply-template/full", follow_redirects=True)

    # ---------------- 登录后 ----------------
    print("\n[4] 登录后的个性化推荐")
    r = client.get("/")
    body = r.get_data(as_text=True)
    check("首页可访问", r.status_code == 200)
    if "无法获取气象数据" not in body:
        check("显示用户衣柜", "基于你的衣柜" in body)
        check("显示反馈表单", "穿着反馈" in body)
        check("显示热阻求解三段", "理论基线" in body and "目标热阻" in body)
        check("显示机器学习修正环节", "机器学习修正" in body)
        check("不显示访客引导", "系统预置衣柜" not in body)

    print("\n[5] 衣柜管理")
    r = client.get("/wardrobe/")
    body = r.get_data(as_text=True)
    check("衣柜页可访问", r.status_code == 200)
    check("显示分层清单", "内层" in body or "外层" in body)
    check("显示添加表单", "添加衣物" in body)

    # ---------------- 反馈 ----------------
    print("\n[6] 反馈提交")
    r = client.post(
        "/recommend/feedback",
        data={"rec_id": "", "tsv": "cold", "wore_recommended": "yes",
              "local_parts": ["neck"]},
        follow_redirects=True,
    )
    check("反馈提交无异常", r.status_code == 200, f"status={r.status_code}")

    # ---------------- 接口 ----------------
    print("\n[7] 调试接口")
    r = client.get("/recommend/api/preview")
    check("接口返回 200 或 502", r.status_code in (200, 502), f"status={r.status_code}")
    if r.status_code == 200:
        data = r.get_json()
        check("接口返回目标热阻", data.get("ok") and "target_clo" in data)
        print(f"       目标热阻 {data['target_clo']} clo ｜ PMV {data['pmv']}")

    # ---------------- 汇总 ----------------
    print("\n" + "=" * 68)
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("\n失败项：")
        for f in FAIL:
            print(f"  - {f}")
    print("=" * 68)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
