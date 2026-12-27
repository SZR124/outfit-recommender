# 穿搭日刊本地验收

## 复现

以指定 V5 三份补丁恢复后的工作树为基线。运行时覆盖包中 21 个 app 文件与基线逐字节相同。工作区没有生产模型和线上数据库。所有浏览器脚本使用独立 SQLite、测试帐号和模拟天气。反馈和衣柜变更通过现有路由落库。测试关闭了 CSRF 校验，未覆盖生产会话环境。

安装 requirements.txt 和 Python Playwright，准备 Chromium。使用已获许可的现有 app/static/fonts/LeeeafHei-Regular.ttf 时标题为狸叶，文件不随仓库或证据包分发。

```sh
(cd frontend && npm ci && npm run build && node --test src/*.test.mjs)
export QA_ARTIFACT_DIR="$PWD/../replay"
mkdir -p "$QA_ARTIFACT_DIR"
# 已有浏览器可设置 CHROMIUM_EXECUTABLE 指向可执行文件，否则使用 Playwright Chromium
python scripts/qa_homepage_v5.py
python scripts/qa_comic_wardrobe.py
python scripts/qa_journal_scale.py
python scripts/qa_comic_location_state.py
python scripts/qa_comic_auth.py
python scripts/qa_recommendation_queries.py
python -m pytest -q
```

## 图像对照

同为 1672 × 941、设备像素比 1。首页设计稿为杭州 18°，截图保留 V5 的义乌 4° 测试条件，第二套从后端返回。外套与鞋款因天气不同而不同。衣柜使用全类别模板 26 件，外层选风衣。将两张原始参考图放在当前目录后运行下列命令。MAE 为全图颜色平均绝对误差，越低越近，不是还原度得分。

```sh
compare -metric MAE Outfit-Journal-Home.png "$QA_ARTIFACT_DIR/homepage-v5-reference.png" null:
compare -metric MAE Outfit-Journal-Wardrobe.png "$QA_ARTIFACT_DIR/wardrobe-v5-full-desktop.png" null:
```

## 功能边界

首页箱盖按钮和清单共用当前选择，反馈仍带真实 chose_index，失败保留输入。衣柜默认在挂杆内滚动，左右方向键及 Home、End 可选单品。搜索和启用状态筛选会更新各分类命中数，切换紧凑总览后纵向浏览。当前策略仍将所有衣物的表单保留在 HTML 中。压测规模是 126 件，未验证上千件或实体触屏手势。

## 已知基线

本地 9 项 TestCorrection 用例依赖缺失的偏差修正模型或其元数据。另 1 项 TestRecencyWiring.test_consecutive_similar_days_vary 在连续六次相近天气下得到同一搭配。保留原断言，不对推荐策略做修改。
