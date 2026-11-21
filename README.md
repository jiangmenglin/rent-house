# rent_house · 安居客 / 58 房源批量运营

面向「移动经纪人（中国网络经纪人）」后台的一套自动化脚本：抓取房源、按地图生成 30 字标题、批量写入、40 个端口取舍、刷新今日编辑，并提供一键执行入口。

> 当前版本：**v1.0.0**

核心原则：**只走页面模拟人工操作，不直接调用保存接口**；每条动作都有回读校验和日志，可重复执行。

## 环境要求

| 项 | 要求 |
|---|---|
| 系统 | macOS |
| 浏览器 | Google Chrome，已登录 `vip.anjuke.com` |
| Python | 3.x（只用标准库） |
| 浏览器设置 | Chrome 菜单「视图 → 开发者 → 勾选 *允许 Apple Events 中的 JavaScript*」 |
| 系统权限 | 系统设置 → 隐私与安全性 → 自动化：允许运行环境控制 Chrome |
| 地图 key | 高德 Web 服务 key，写入 `data/amap.txt`，或设环境变量 `AMAP_KEY`（没有 key 时标题退回旧词表） |

## 快速开始

```bash
cd /Users/jiangmenglin/workspace/rent_house
python3 scripts/run_flow.py             # 全自动执行（启动时自动 caffeinate，防熄屏）
./run.sh                                # 同上，显式用 caffeinate 包一层
python3 scripts/run_flow.py --dry-run   # 只算方案，不写入
```

一键脚本按顺序执行五步，任一步失败即停：

| 步骤 | 内容 | 退出码 |
|---|---|---|
| 0 登录 | 打开 `https://vip.anjuke.com/portal/login_mobile`，等待自动跳转 | `2` 登录失败 |
| 1 标题 | 只改「未推广 + 核验成功」，生成 30 字标题 → 写入 → 核对 | `3` 核对未通过 |
| 2 精选推广 | 循环分批下单（≤20/批，30 币/天 × 2 天），直到名额用完/候选为空/余额不足 | —（失败不阻断） |
| 3 端口取舍 | 取数 → 算 40 端口方案 → 先取消后加推 → 回抓复核 | `4` 端口复核失败 |
| 4 刷新今日编辑 | 处理「推广中且非今日编辑」的房源 | `5` 未达标 |

`0` 为全部通过。日志在 `logs/run_YYYYmmdd_HHMMSS.log`。

可选参数：`--skip titles|coins|ports|touch`（可重复），`--dry-run`。

## 脚本一览

| 脚本 | 作用 | 写线上 |
|---|---|---|
| `run_flow.py` | 一键执行全流程 | 是（`--dry-run` 否） |
| `fetch_listings.py` | 抓全库房源 + 核验状态 → `data/listings.tsv` | 否 |
| `gen_titles.py` | 生成 30 字标题 → `data/titles.csv` | 否 |
| `map_poi.py` | 查某小区周边地标（调试用） | 否 |
| `apply_titles.py` | 批量改标题 / 演练 / 核对 | `--apply` 是 |
| `fetch_promotion_stats.py` | 抓推广中点击/房态/端口 → `promotion_stats.tsv`；未推广房态 → `unspread_stats.tsv` | 否 |
| `plan_port_allocation.py` | 算 40 端口取舍方案 → `data/port_allocation_40.csv` | 否 |
| `port_cancel.py` | 取消端口推广（下架） | 是 |
| `port_add.py` | 加推端口 | 是 |
| `coins_plan.py` | 读精选名额；未推广候选为空时回退到「推广中普通推广」，产出 `data/coin_candidates.csv` | 否 |
| `coins_apply.py` | 按候选下单精选推广（30 币/天 × 2 天） | 是（`--dry-run` 否） |
| `touch_edit.py` | 刷新「今日编辑」 | `--apply` 是 |

常用分步命令：

```bash
python3 scripts/fetch_listings.py
python3 scripts/gen_titles.py
python3 scripts/apply_titles.py --dry-run --tab unSpread --limit 5
python3 scripts/apply_titles.py --apply   --tab unSpread --limit 20
python3 scripts/apply_titles.py --audit   --tab unSpread

python3 scripts/fetch_promotion_stats.py
python3 scripts/plan_port_allocation.py
python3 scripts/port_cancel.py <hid> <hid>
python3 scripts/port_add.py    <hid> <hid>

python3 scripts/coins_plan.py
python3 scripts/coins_apply.py --dry-run   # 填好参数不提交
python3 scripts/coins_apply.py             # 正式下单
python3 scripts/touch_edit.py --apply --limit 30
```

## 目录结构

```
scripts/                     自动化脚本（Python + AppleScript）
data/                        运行时数据与缓存
  listings.tsv               全库房源（最新一次抓取）
  titles.csv                 标题方案（含原标题，可回滚）
  promotion_stats.tsv        推广中房源的点击 / 房态 / 端口
  unspread_stats.tsv         未推广房源的房态 / 核验（端口加推优先从这里选）
  port_allocation_40.csv     端口取舍方案
  map_cache/<小区>.json      高德 POI 缓存
  title_overrides.csv        人工指定标题（优先于地图）
  touch_exceptions.txt       无法编辑的企业库房源（刷新时跳过）
  amap.txt                   高德 key
logs/                        每次执行的日志（apply / touch_edit / port_* / run_*）
移动经纪人租房标准流程.md      标准流程（权威口径）
流程说明.md                   旧 SOP，已作废，仅作历史对照
```

## 常用操作

- **只跑某一步**：`python3 scripts/run_flow.py --skip ports --skip touch`
- **只改指定房源**：`apply_titles.py --apply --only 编号1,编号2`
- **标题人工指定**：在 `data/title_overrides.csv` 加一行 `小区,标题`（必须 30 字）
- **跳过企业库房源**：把编号写进 `data/touch_exceptions.txt`，一行一个
- **回滚标题**：`data/titles.csv` 保留每条的「原标题」，按原标题重建 plan 后重写

## 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `-10004 权限违例` | 未允许运行环境控制 Chrome；到「系统设置 → 隐私与安全性 → 自动化」放行 |
| 登录失败 | 20 秒内未跳出登录页；人工确认账号状态后重试，流程会停在此步 |
| 弹「建筑面积偏差较大」 | 统一点「使用系统面积」，脚本已自动化 |
| 点保存没反应 | 未勾选《房源发布规则》，脚本已自动勾选 |
| 标题存完少 1 字 | 名称里的「·」被平台吞掉，取词阶段已统一去除 |
| 加推结果显示 `UNKNOWN` | 旧版只截页脚导致误报，已修复；复核仍以回抓的端口归属为准 |
| 跑到一半熄屏后大量 `LOAD_FAIL` | 显示器睡眠会让 Chrome 降频、页面加载变慢；脚本已自动 `caffeinate` 并重试失败项，运行期间不要合盖或手动锁屏 |
| 企业库房源改不了 | 编辑入口跳「发布房源」页；记 `UNKNOWN` 并跳过 |

## 版本控制

仓库已初始化，脚本与文档入库；日志、运行时数据、高德 key 已排除。

```bash
git status
git add -A
git commit -m "说明这次改了什么"
git log --oneline
```

`data/title_overrides.csv`、`data/touch_exceptions.txt`、`data/coin_exceptions.txt` 属于配置，会随代码一起入库。

## 注意

- 脚本只操作 Chrome **前台活动标签页**，运行期间不要切换标签页或操作页面。
- 运行期间脚本会用 `caffeinate` 阻止显示器与系统睡眠；仍建议不要合盖、不要手动锁屏。
- 端口取舍会下架/上架真实房源，正式执行前先 `--dry-run` 看方案。
- 批量动作速度：改标题 12~15 秒/条，刷新编辑 10~12 秒/条，端口约 15 秒/条。
