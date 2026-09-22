"""
页面冒烟测试

逐一访问所有路由，验证模板能正常渲染、无 Jinja2 语法错误。
直接运行：
    python tests/smoke_test.py

说明：不使用 pytest，避免额外依赖，保持开箱即用。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402

PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        PASS.append(name)
        print(f"  [通过] {name}")
    else:
        FAIL.append(name)
        print(f"  [失败] {name}  {detail}")


def main() -> int:
    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    print("=" * 66)
    print("页面冒烟测试")
    print("=" * 66)

    # ---------- 未登录可访问的页面 ----------
    print("\n[1] 公开页面")
    r = client.get("/")
    check("首页 GET /", r.status_code == 200, f"status={r.status_code}")
    check("首页含气象卡片", "当前气象条件" in r.get_data(as_text=True))

    r = client.get("/auth/login")
    check("登录页 GET /auth/login", r.status_code == 200, f"status={r.status_code}")

    r = client.get("/auth/register")
    check("注册页 GET /auth/register", r.status_code == 200, f"status={r.status_code}")

    # ---------- 未登录应被重定向 ----------
    print("\n[2] 未登录访问受保护页面（应跳转登录）")
    for path in ("/wardrobe/", "/recommend/"):
        r = client.get(path)
        check(
            f"{path} 重定向到登录",
            r.status_code == 302 and "/auth/login" in r.headers.get("Location", ""),
            f"status={r.status_code} loc={r.headers.get('Location')}",
        )

    # ---------- 登录 ----------
    print("\n[3] 登录演示账号（demo / demo123）")
    r = client.post("/auth/login", data={"username": "demo", "password": "demo123"},
                    follow_redirects=True)
    check("登录成功", r.status_code == 200, f"status={r.status_code}")
    body = r.get_data(as_text=True)
    check("导航栏显示用户名", "demo" in body)

    # ---------- 登录后的页面 ----------
    print("\n[4] 衣柜页面")
    r = client.get("/wardrobe/")
    check("衣柜页 GET /wardrobe/", r.status_code == 200, f"status={r.status_code}")
    body = r.get_data(as_text=True)
    check("衣柜页含衣物列表", "内层" in body or "外层" in body)
    check("衣柜页含添加表单", "衣物类别" in body)

    print("\n[5] 推荐页面")
    r = client.get("/recommend/")
    check("推荐页 GET /recommend/", r.status_code == 200, f"status={r.status_code}")
    body = r.get_data(as_text=True)
    if "无法生成推荐" in body:
        check("推荐页渲染（气象接口不可用，走错误分支）", True)
        print("       提示：气象接口当前不可访问，推荐主体未验证")
    else:
        check("推荐页含目标热阻", "目标热阻求解" in body)
        check("推荐页含反馈表单", "穿后反馈" in body)
        check("推荐页含候选方案", "方案 1" in body)

    print("\n[6] 接口")
    r = client.get("/recommend/api/preview")
    check("接口 /recommend/api/preview 返回 200 或 502",
          r.status_code in (200, 502), f"status={r.status_code}")

    # ---------- 反馈提交 ----------
    print("\n[7] 反馈提交")
    r = client.post(
        "/recommend/feedback",
        data={"rec_id": "", "tsv": "cold", "wore_recommended": "yes", "local_parts": ["neck"]},
        follow_redirects=True,
    )
    check("反馈提交无异常", r.status_code == 200, f"status={r.status_code}")

    # ---------- 汇总 ----------
    print("\n" + "=" * 66)
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败项：")
        for f in FAIL:
            print(f"  - {f}")
    print("=" * 66)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
