"""测试隔离：**测试绝不能碰 data/outfit_rec.db**

背景（真实事故，已发生）
--------------------------------
app/db.py 的 `engine` 是**模块级**的，在 import 时就按
`config.BaseConfig.DATABASE_URL` 建好——它不理会 `TestingConfig.DATABASE_URL`
（后者写的是 `sqlite:///:memory:`，形同虚设）。而 tests/test_services.py 里有：

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

于是每跑一次 `pytest tests`，本地开发库就被**整库清空重建**，测试自己注册的
账号（wtest / rtest / …）、套用的模板衣物都写进了真实库。本地账号
（demo / REDACTED）连同衣柜与反馈就是这样消失的——不是密码丢了，是账号那一行没了。

修法
----
pytest 会先导入 conftest.py，早于任何测试模块；在这里把 DATABASE_URL 指到
一个临时文件，app/db.py 的 engine 自然就建在临时库上。
`.env` 不会覆盖已有的环境变量（load_dotenv 默认 override=False），所以这一手有效。

保险
----
文件末尾断言 engine 真的不在 data/ 下：万一将来有人改了导入顺序，测试会
直接红着停下，而不是悄悄把开发库清了。
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

# ---- 必须在任何 config / app 模块被导入之前设置 ----
_TMP_DIR = Path(tempfile.mkdtemp(prefix="outfit-tests-"))
_TMP_DB = _TMP_DIR / "test.db"
os.environ["DATABASE_URL"] = "sqlite:///" + _TMP_DB.as_posix()

import config  # noqa: E402
from app.db import engine  # noqa: E402

_URL = str(engine.url)
assert "outfit_rec.db" not in _URL, (
    f"测试连到了开发库：{_URL}\n"
    "不要删除 tests/conftest.py —— 它把测试库指到临时目录；"
    "没有它，pytest 会 drop_all 掉 data/outfit_rec.db（本地账号就是这么丢的）。"
)


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    """跑完把临时库删掉（失败也不影响测试结果）。"""
    shutil.rmtree(_TMP_DIR, ignore_errors=True)
