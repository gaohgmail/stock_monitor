# A股情绪看板（stock_monitor）软件操作说明

> 适用版本：2026-12-31（双页面版：旧页面同源每日更新 + 新页面默认 CNB、可切 GitCode）
> 维护仓库：GitHub `gaohgmail/stock_monitor`、CNB `gaohgmail/a-share-monitor`、GitCode `gaoh17/sentiment`

## 一、这套软件是什么

A股情绪看板由三部分组成：

1. **数据采集与计算**：GitHub Actions / CNB 流水线采集竞价、收盘行情，计算情绪总表和情绪分；
2. **数据存储**：HuggingFace 数据仓保存原始行情与派生的情绪总表；
3. **网页看板**：GitHub Pages 上并存两个互相独立的页面：
   - 旧页面 `index.html`：读取 Pages 同源 `daily_sentiment_trend.csv`，每天随情绪总表自动部署更新；
   - 新页面 `local.html`：页面本身不带数据，打开时默认从 CNB 公开镜像读取最新 CSV（Pages 构建时暂存为同源快照），可切换 GitCode，并保存到浏览器本地。

### 访问地址

| 入口 | 地址 | 说明 |
|---|---|---|
| 旧页面（GitHub Pages） | https://gaohgmail.github.io/stock_monitor/ | 读取 Pages 同源情绪总表 CSV，每日随数据自动部署更新 |
| 新页面（本地数据版） | https://gaohgmail.github.io/stock_monitor/local.html | 页面不带数据；默认 CNB、可切 GitCode，加本地浏览器缓存，支持手动导入 |
| Streamlit 应用 | https://stockmonitor-888.streamlit.app | 传统 Streamlit 页面 |
| GitCode Pages 镜像 | https://gitcode.host/gaoh17/sentiment | 国内镜像看板 |
| GitHub 源码仓库 | https://github.com/gaohgmail/stock_monitor | Pages 源码、工作流、说明文档 |
| GitCode 镜像仓库 | https://gitcode.com/gaoh17/sentiment | 情绪总表 CSV 与简化看板 |

### 数据仓库

| 仓库 | 用途 |
|---|---|
| HF `GAOH17/stock-monitor-data` | 原始行情、交易日历、情绪总表、分析结果 |
| HF `GAOH17/stock-monitor-intraday` | 盘中每分钟快照和 09:25 竞价最终快照 |

> 说明：本系统是客观数据看板，不构成投资建议。行情数据来自公开接口，非交易所授权行情，可能存在延迟、缺失或接口变动。

### 双页面说明（2026-12-30）

两个页面在同一个 GitHub Pages 站点下，但入口、manifest、数据来源彼此独立，可在同一台手机/电脑同时使用：

| 项目 | 旧页面 `index.html` | 新页面 `local.html` |
|---|---|---|
| 访问地址 | `/stock_monitor/` | `/stock_monitor/local.html` |
| 页面数据 | 读取 Pages 同源 `daily_sentiment_trend.csv` | 默认读取 CNB 暂存快照 `cnb_daily_sentiment_trend.csv`；可切 GitCode API；支持手动导入 CSV |
| 数据更新 | GitHub 计算情绪表 → 提交 CSV → 自动触发 Pages 部署 | CNB 更新公开镜像 → Pages 构建时暂存 CNB 快照 → 新页面自动获取；也可“数据刷新”重新获取 |
| 页面是否带数据 | Pages artifact 带同源 CSV | Pages artifact 不带数据，只是固定静态空壳 |
| PWA 安装 | `manifest.webmanifest`，名称“A股情绪看板” | `manifest.local.webmanifest`，名称“A股情绪总表 · 本地数据版”/简称“情绪本地版” |
| 本地缓存 | 无（浏览器/Service Worker 缓存页面和旧逻辑） | `localStorage` 键 `stock_monitor_local_csv_v1` 保存最近一次 CSV；`sentiment_data_source` 保存数据源（默认 `cnb`） |
| 离线 | 依赖浏览器缓存 | 有本地 CSV 时可离线查看；数据不会上传 |

说明：

- 两页共用同一个域名和同一个 `sw.js`，但 `sw.js` 分别缓存 `index.html` / `local.html`，不缓存任何 CSV；正常同时使用互不覆盖；
- 清理浏览器站点数据会同时清掉两页的缓存；新页面的本地 CSV 与数据源选择也会被清掉，重新打开会恢复默认 CNB；
- 新页面默认 CNB：`https://cnb.cool/gaohgmail/temp/-/git/raw/main/daily_sentiment_trend.csv` 的 CORS 只允许 `https://docs.cnb.cool`，浏览器不能跨域直读；因此 `pages_deploy.yml` 在 GitHub Actions runner 侧拉取 CNB raw，校验后暂存为同源 `cnb_daily_sentiment_trend.csv`，页面默认读取它（不可用或落后时回退到 Pages 同源 `daily_sentiment_trend.csv`）；
- 新页面“更多 ▾ → 数据源”可切换 CNB（默认） / GitCode，选择保存在浏览器本地；
- GitCode 数据源仍使用公开只读 contents API：`https://api.gitcode.com/api/v5/repos/gaoh17/sentiment/contents/daily_sentiment_trend.csv?ref=main`（不带 token，偶发 HTTP 429）；
- “下载源文件”跟随当前数据源：CNB 打开 CNB 文件页，GitCode 打开 GitCode 文件页。

> 2026-12-31 新增新页面「竞价明细」页签（首版 v1.0）：口径、字段、计算时机与数据加载方式见 [`竞价个股明细_v1_说明.md`](./竞价个股明细_v1_说明.md)；旧页面 `index.html` 暂未同步。

## 二、GitHub Pages 看板使用说明

> 以下 1~3 小节主要描述旧页面 `index.html`；新页面 `local.html` 的图表与旧页面一致，差异在顶部按钮（日期选择 / ◀ / ▶ / 当前日 / 数据刷新 / 更多 ▾）和数据获取方式：默认从 CNB 获取，另有“数据源 / 下载源文件 / 导入 / 安装App”折叠菜单。

### 1. 顶部导航栏

从左到右：

- **日期下拉**：按月分组选择交易日；
- **◀ / ▶**：逐日向前/向后切换；
- **最新**：跳到最新交易日；
- **⟳（强制刷新）**：清空 Service Worker 和浏览器缓存后，带时间戳重新加载页面；
- **📲 安装App**：支持 PWA 的浏览器可安装到桌面/主屏幕。

键盘支持：`←` / `→` 切换交易日。

### 2. 自动刷新（2026-12-29 改为“数据到位再刷新”）

页面打开期间，交易日会在两个窗口内探测同源 CSV，确认当天对应阶段数据已经上线后，再自动清缓存并强刷一次：

- **09:26–09:40（竞价）**：今日行的 `竞价_全场涨跌比` 有值后刷新；
- **15:45–16:15（收盘）**：今日行的 `收盘_全场涨跌比` 有值后刷新。

刷新会注销旧 Service Worker、清空 Cache Storage，并在 URL 后追加 `?t=时间戳` 重新请求页面和 CSV。每个时段每天只自动刷新一次，避免循环刷新。此前固定 15:43–15:45 刷新会早于收盘数据部署完成（约 15:47），容易刷到旧表，现已废弃。

### 3. 四个页签

#### 总览

同屏展示收盘与竞价：

- **收盘核心指标**（8 张卡片）：
  - 总额、上海额、创业额、科创额、全场涨跌比、涨停/跌停、强势≥7%/极弱≤-7%、前15占比；
  - 全场涨跌比：主值 `<1` 绿色，`≥1` 红色；
  - 涨停/跌停、强势/极弱为合并卡片，分别保留两列数值、较前日变化和窗口分位条，**不计算百分比**；
  - 卡片中的百分比按自身正负着色：正红、负绿；
  - 窗口分位条：≥80% 强势红、60–80% 偏强黄、40–60% 中性灰、20–40% 偏弱蓝、≤20% 冰点绿。
- **盘面结构与情绪锚**：上涨/下跌家数、四大指数涨跌幅、核心溢价/妖股溢价、核心赚钱/承接、妖股赚钱/承接。
- **竞价核心指标 + 竞价盘面结构**：同口径展示竞价数据。
- 当日收盘尚未生成时：隐藏收盘区块，顶部显示“总览 · 竞价（今日收盘尚未生成）”，情绪分位页自动切换到竞价口径。
- **趋势图**（共用同一个窗口选择：30 / 60 / 90 / 120 / 全部）：
  1. 收盘 / 竞价情绪分趋势（第一张）；
  2. 竞价总额、收盘总额；
  3. 竞价涨跌比、竞价/收盘合并折线、收盘涨跌比；
  4. 竞价/收盘涨停跌停；
  5. 竞价/收盘前15成交占比 + 成交额副轴。

图表操作：

- 鼠标/手指悬浮显示十字线和浮窗数值；
- 点击图表某一天可切换顶部日期；
- 合并涨跌比折线支持 Y 轴 `0–2 / 0–3 / 0–5 / 全量`，超过上限的极值截顶并用对应颜色 ▲ 标记，浮窗显示真实值。

#### 情绪分位

- 可切换收盘 / 竞价口径；
- 展示各指标的当前值、全样本 P10/P50/P90、近30日窗口分位；
- 窗口分位颜色与卡片分位条同口径。

#### 明细

- 展示情绪总表全部 69 列；
- 支持按竞价 / 收盘 / 心法 / 跨日 / 说明分组、日期关键字筛选；
- 手机端横向滑动，首列日期固定；
- 点击某一行可把顶部日期切到该交易日。

#### 口径说明

页面内置完整口径、指标公式、颜色规则、日期导航和文件说明，可随时查阅。

## 三、核心指标口径

### 1. 情绪总表文件

源文件：`analysis_results/market_daily/daily_sentiment_trend.csv`

- 69 列，包含竞价和收盘两套指标；
- 页面只保留 `收盘_全场涨跌比` 或 `竞价_全场涨跌比` 有值的交易日；
- Pages 部署时会把该文件原样复制为站点目录下的 `daily_sentiment_trend.csv`，供**旧页面** `index.html` 直接 `fetch` 同源文件；
- 新页面 `local.html` 默认读取 Pages 构建时暂存的 CNB 快照 `cnb_daily_sentiment_trend.csv`，并写入浏览器本地缓存；也可在“更多 → 数据源”切到 GitCode API；
- 2026-12-30 恢复旧页面每日数据部署后，Pages artifact 重新包含同源 CSV；新页面默认不读它，仅在 CNB 快照缺失时回退。

### 2. 情绪分公式

与 Streamlit「情绪深度分析」同口径：

- 收盘 6 项：`收盘_全场涨跌比`、`收盘_强力`、`收盘_极弱`、`收盘_涨停`、`收盘_跌停`、`收盘_核心赚钱`；
- 竞价 5 项：`竞价_全场涨跌比`、`竞价_强力`、`竞价_极弱`、`竞价_涨停`、`竞价_跌停`（总表无竞价核心赚钱）；
- 每项先做近 10 个交易日滚动百分位；
- `极弱`、`跌停` 为反向指标：`100 - 百分位`；
- 对可用指标取均值，得到 0–100 情绪分；
- 分区：0–20 冰点、20–40 偏冷、40–60 中性、60–80 偏暖、80–100 过热。

### 3. 其他口径

- 成交额单位：亿元；
- 涨跌比 = 上涨家数 / 下跌家数；
- 前15占比 = 成交额 Top15 占全场比例；
- `*涨跌幅` 原表为百分数（如 -0.29 表示 -0.29%）；
- `*增减幅` 原表为小数，页面按 ×100% 显示；
- 心法列原表为百分点，空值显示 `--` 表示缺失，不是 0。

## 四、自动化流水线

### 1. 竞价 / 收盘主流程：Stock Monitor Task

工作流文件：`.github/workflows/run_script.yml`

- 不启用 GitHub 自带 `schedule`（历史延迟严重）；
- 由 **cron-job.org** 外部定时触发 `repository_dispatch: stock_monitor_trigger`；
- 触发时点：**09:25（竞价）**、**15:40（收盘）**；
- 也可在 GitHub Actions 页面手动 `Run workflow`。

主流程步骤：

1. 检出代码；
2. 克隆 HF 数据仓 `GAOH17/stock-monitor-data`；
3. 配置 Python / Node 和依赖缓存；
4. 运行 `python main.py` 采集并计算；
5. 推送数据更新到 HF，并在竞价/收盘行情更新后触发 `Compute Sentiment`；
6. 更新 `代码.csv` 到 GitHub；
7. 失败时发送钉钉通知。

#### 实测耗时（2026-12-29 竞价流程）

| 阶段 | 时间 | 耗时 |
|---|---|---:|
| 外部触发，workflow 创建 | 09:25:08 | — |
| 环境准备，Python 开始执行 | 09:25:34 | 26 秒 |
| `main.py` 执行 | 09:26:14 | 40 秒 |
| 推送 HF 数据 | 09:26:21 | 7 秒 |
| 触发 Compute Sentiment | 09:26:22 | 1 秒 |
| Compute Sentiment 完成 | 09:26:52 | 30 秒 |
| Pages workflow 创建 | 09:26:48 | — |
| Pages build | 09:27:19 | 15 秒 |
| Pages deploy 完成 | 09:27:35 | 6 秒 |

结论：从触发到 Pages 上线约 **2分27秒**。

### 2. 盘中采集：Intraday Collect (1-min)

工作流文件：`.github/workflows/intraday_collect.yml`，由外部触发或在 Actions 手动触发。

时间表（北京时间）：

- 09:14:00：第一帧；
- 09:15–09:24：每分钟 :00.35 抓一帧；
- **09:25:10**：抓全市场集合竞价最终撮合结果，校验行数≥4000、成交额>0≥1000，不通过每10秒重试，09:29:40 停止；
- 09:30–11:30、13:00–15:00：每分钟一帧；
- 数据写 HF `GAOH17/stock-monitor-intraday`，按 10 分钟一个 `.csv.gz` 块上传。

### 3. 情绪表计算：Compute Sentiment

工作流文件：`.github/workflows/compute_sentiment.yml`

- 由主流程触发，或手动 `workflow_dispatch`；
- 读取 HF 数据仓，生成 `analysis_results/market_daily/daily_sentiment_trend.csv` 等文件；
- 提交结果到 GitHub，并触发 `pages_deploy`。

### 4. Pages 部署：Deploy GitHub Pages

工作流文件：`.github/workflows/pages_deploy.yml`

触发条件：

- `docs/**` 变更；
- `analysis_results/market_daily/daily_sentiment_trend.csv` 变更；
- 工作流文件变更；
- `workflow_dispatch`；
- `repository_dispatch: pages_deploy`。

构建内容：

- 复制 `docs/` 全部静态资源到 `_site`（含旧页面 `index.html`、新页面 `local.html`、两个独立 manifest、`sw.js`）；
- 复制情绪总表为 `_site/daily_sentiment_trend.csv`（供旧页面读取）；
- 不生成 `data.json`；
- 上传 Pages artifact 并部署。

**实测 Pages 部署耗时**：全流程约 **48–56 秒**，其中 build 约15秒、deploy 步骤约6–23秒，另有队列等待约8–10秒。

### 5. Pages 是否需要每日推送？

2026-12-30 已恢复：**旧页面需要每日自动部署一次；新页面默认 CNB 快照也随 Pages 部署更新**。

- 旧页面 `index.html` 读取 Pages 构建产物里的同源 CSV；
- `Compute Sentiment` 每天更新 `analysis_results/market_daily/daily_sentiment_trend.csv` 后自动提交，并显式触发 `pages_deploy`；Pages 构建时复制 CSV，旧页面随之更新；
- 新页面 `local.html` 默认读取 Pages 构建时从 CNB 公开镜像暂存的 `cnb_daily_sentiment_trend.csv`（CNB 抓取失败或数据落后时回退仓库 CSV），也可切换 GitCode API；
- 两页同时存在时：旧页面看 GitHub 每日数据，新页面默认看 CNB 镜像快照，互不覆盖。

## 五、手动操作

### 1. 手动触发流水线

GitHub 仓库 → **Actions** → 选择对应工作流 → **Run workflow**：

- `Stock Monitor Task`：重新采集竞价/收盘；
- `Compute Sentiment (existing code)`：只重算情绪总表和 Pages 数据；
- `Deploy GitHub Pages (旧页面同源数据 + 新页面静态壳)`：重新部署页面并携带旧页面同源 CSV；
- `Intraday Collect (1-min)`：盘中采集。

### 2. 本地查看页面

```bash
python3 -m http.server 8000
# 浏览器打开 http://localhost:8000/
```

本地预览旧页面时需确保 `daily_sentiment_trend.csv` 与 `index.html` 同目录；新页面默认读取同目录 `cnb_daily_sentiment_trend.csv`（不存在时回退 `daily_sentiment_trend.csv`），直接打开时需先准备这个快照文件；也可切 GitCode 或手动导入（本地 `file://` 可能受 CORS 限制，建议用 `python3 -m http.server`）。

### 3. 页面数据不更新怎么办

1. 点击顶部 **⟳** 强制刷新；
2. 仍不更新：关闭页面后重新打开，或清除浏览器该站点数据；
3. 检查 GitHub Actions 最近一次 `Deploy GitHub Pages` 是否成功；
4. 检查 `https://gaohgmail.github.io/stock_monitor/daily_sentiment_trend.csv?t=时间戳` 最后一行日期是否为最新交易日；
5. 盘中 09:25 竞价数据通常约 **09:27:35** 后上线，收盘数据约在 15:40 触发后 2–3 分钟上线；
6. 如果收盘尚未生成，总览只显示竞价，收盘卡片显示 `--` 是正常现象；
7. 如果总表仓库文件已有收盘列、线上 CSV 仍为空：是 Pages 部署 checkout 了旧提交，检查 `Deploy GitHub Pages` 日志的 `pages site built ... close_total=` 一行；2026-12-29 起 `pages_deploy.yml` 已显式 `ref: main` 拉最新提交，`compute_sentiment.yml` 推送后等待 2 秒再触发 Pages。

## 六、竞价虚拟撮合数据（已接入正式流水线）

> 详细字段、下载、读取和拼接示例见独立文档 **`docs/竞价虚拟撮合数据说明.md`**。

### 1. 接口与数据口径

- 数据来源：`tdx-python`（非官方通达信行情 SDK）的 `get_call_auction(code)`；
- 返回单只股票当日 **09:15–09:24:57** 的虚拟撮合序列（每条约 9 秒一条，普通 50–70 条），字段 `time / price / match / unmatched / flag`；
- 一次只能查一只股票；09:25 后仍可拉当天完整序列，但不支持指定历史日期，次日会切换为新交易日数据；
- **不包含 09:25:00 / 09:25:03 的最终开盘撮合**；最终开盘结果仍沿用现有 09:25 全市场竞价快照（`data/auction/YYYY-MM-DD_竞价行情.csv`，有效窗口 09:25:03–09:29:59）。

### 2. 存储位置

HF 数据集 `GAOH17/stock-monitor-intraday`（私有，需 HF_TOKEN）：

```text
auction_virtual/YYYY-MM-DD/sequence.csv.gz   # 逐条虚拟撮合序列
auction_virtual/YYYY-MM-DD/summary.csv       # 每只股票汇总 + 入池原因
auction_virtual/YYYY-MM-DD/candidates.csv    # 候选池清单
auction_virtual/README.md                    # 数据说明副本
```

### 3. 候选池规则（已实现）

不拉全市场，只拉有信号股票，普通日约 300–600 只，极端日最多 1000 只（按优先级截断）：

- 昨日涨停 / 跌停 / 炸板；
- 昨日成交额 Top200；
- 近 5 个交易日涨跌停过；
- 当日竞价涨跌幅绝对值 ≥7%；
- 当日竞价量比 ≥3；
- 当日竞价成交额 Top100；
- 流通市值 ≥300 亿且竞价涨跌幅绝对值 ≥2%；
- 当日竞价涨停 / 跌停。

剔除 ST/*ST、退市整理、N/C 开头新股次新；北交所保留但单独统计。

### 4. 与 09:25 最终撮合的关系

**分开存，使用时按「日期 + 代码」关联**：

- 虚拟序列只保留过程数据，不塞进情绪总表或每日竞价 CSV；
- 09:25 最终快照继续走现有 `data/auction/`；
- 需要分析时用 pandas 按 `代码` merge，补上首末价、匹配价变化、最大未匹配量、末未匹配量等列即可。

### 5. 自动流程与耗时

- 正式流程 `Stock Monitor Task` 在 09:25 竞价快照更新并推送 HF 后，若 `AUCTION_UPDATED == 1`，在触发 `Compute Sentiment` 之后追加采集步骤并上传 HF；
- 与情绪计算、Pages 部署并行，不阻塞页面更新；失败只发钉钉通知；
- 实测 GitHub Actions 采集 425 只耗时约 101 秒（约 0.24 秒/只，主要受行情服务器网络往返影响），1000 只约 4 分钟；
- 独立 workflow `Auction Virtual Collect` 支持手动补采（可指定日期和最多只数）。

## 七、目录与关键文件

| 文件 | 作用 |
|---|---|
| `docs/index.html` | 旧页面（每日同源 CSV 版，内联 CSS/JS） |
| `docs/local.html` | 新页面（本地数据版：默认 CNB 快照 + 可切 GitCode API + 手动导入 + 本地缓存） |
| `docs/sw.js` | Service Worker，只缓存静态页面壳；分别处理 index/local 导航，不缓存 CSV |
| `docs/manifest.webmanifest` | 旧页面 PWA 配置（名称“A股情绪看板”，start_url `./`） |
| `docs/manifest.local.webmanifest` | 新页面独立 PWA 配置（名称“A股情绪总表 · 本地数据版”，start_url `./local.html?source=pwa`） |
| `docs/icons/` | PWA 图标 |
| `.github/workflows/run_script.yml` | 竞价/收盘主采集流程 |
| `.github/workflows/compute_sentiment.yml` | 情绪总表计算 |
| `.github/workflows/pages_deploy.yml` | Pages 构建与部署 |
| `.github/workflows/intraday_collect.yml` | 盘中 1 分钟快照采集 |
| `.github/workflows/auction_virtual.yml` | 竞价虚拟撮合独立补采/手动触发 |
| `scripts/collect_auction_virtual.py` | 竞价虚拟撮合候选池筛选、采集与 HF 上传 |
| `docs/竞价虚拟撮合数据说明.md` | 虚拟撮合字段、下载、使用、拼接说明 |
| `analysis_results/market_daily/daily_sentiment_trend.csv` | 情绪总表（69 列） |
| `scripts/compute_sentiment.py` | 情绪总表生成脚本 |
| `scripts/intraday_collect.py` | 盘中行情与 09:25 最终竞价快照采集 |

## 八、更新与发布注意事项

1. 修改 `docs/index.html` 或 `docs/sw.js` 后，要同步提升 `sw.js` 里的 `CACHE` 版本号，避免旧 Service Worker/缓存残留；
2. 不要往 GitHub 仓库提交 HF 数据文件或行情原始 CSV（GitHub 仓库只保留代码和 `analysis_results/market_daily/daily_sentiment_trend.csv` 这一份情绪总表；Pages 构建产物仅为旧页面携带同源 CSV）；
3. 不要把任何 Token / Secret 写进代码、文档或 workflow 文件，全部放 GitHub Secrets / CNB secrets；
4. 修改策略口径、阈值、评分规则前先确认，再提交；
5. 发布后查看 Actions 的 `pages_deploy.yml` 是否成功，并用带时间戳的地址验证线上数据；
6. 本文档同步存放于三个仓库：
   - GitHub：`docs/A股情绪看板_stock_monitor_软件操作说明.md`
   - CNB：`docs/A股情绪看板_stock_monitor_软件操作说明.md`
   - GitCode：`docs/A股情绪看板_stock_monitor_软件操作说明.md`

## 九、常见问题

### 1. GitHub Pages 能直接读取云效、GitCode 等国内仓库的文件吗？

- Pages 页面是浏览器里的纯静态前端，**只能 `fetch` 公开且响应头允许跨域（CORS）的 URL**；
- 私有云效仓库 / 私有 GitCode 仓库需要令牌，但**令牌不能放在前端页面**（会被任何人看到），所以 Pages 不能直接读私有仓库；
- 公开 GitCode 仓库的 raw 地址实测返回 HTML 且不带 CORS，不能直接当前端 CSV 地址用；
- 公开 GitCode 仓库可用 **contents API**：
  `https://api.gitcode.com/api/v5/repos/gaoh17/sentiment/contents/daily_sentiment_trend.csv?ref=main`
  实测返回 JSON（base64 内容），并带 `Access-Control-Allow-Origin`（会回显请求 Origin），不需要 token；新页面 `local.html` 就是走这个公开 API 自动获取 CSV；
- 云效仓库的公开 raw 地址与 CORS 需要具体验证；
- 私有仓库仍需令牌，令牌不能放前端；私有数据应走 GitHub Actions/CNB 构建阶段用 Secrets 拉取，不放在浏览器。

### 2. 为什么 GitHub 推送情绪总表感觉那么慢？

以 2026-12-29 09:25 竞价流程实测为例：

| 阶段 | 耗时 |
|---|---|
| 外部 cron 触发 → workflow 创建 | 约 8 秒 |
| 环境准备（checkout/clone HF/setup） | 约 26 秒 |
| `main.py` 采集并写入数据 | 约 40 秒 |
| git commit + push 到 HF | 约 1 秒 |
| 推送 HF 后触发 `Compute Sentiment` | 09:26:22 → 09:26:52，约 30 秒 |
| 触发 Pages 部署 | 09:26:48 → 09:27:35，约 48–56 秒 |

从触发到 Pages 上线合计约 **2 分 27 秒**。慢的不是 git push 本身（约 1 秒），而是 **GitHub Actions 启动排队、clone HF 数据仓、单独一次 Compute Sentiment 工作流、以及 Pages 构建部署**；虚拟撮合采集已经放到触发 Pages 之后并行执行，不会再额外拖慢页面。

## 十、快速检查清单

- [ ] 旧页面 `index.html` 能打开，09:27 / 15:47 左右能看到当日新数据
- [ ] 新页面 `local.html` 打开后默认从 CNB 获取最新 CSV（无本地缓存时也能加载）
- [ ] 新页面 `更多 ▾ → 数据源` 可在 CNB（默认）/ GitCode 间切换，下载源文件 / 导入 / 安装App 正常，可安装为“情绪本地版”
- [ ] 旧页面“A股情绪”和新页面“情绪本地版”可同时安装、互不覆盖
- [ ] 日期下拉/◀▶可用
- [ ] 顶部 ⟳ 能强制刷新
- [ ] 总览收盘/竞价卡片数据正确
- [ ] 情绪分图在趋势区第一张，与下方图表共用窗口
- [ ] 涨跌比合并图 Y 轴按钮正常
- [ ] 竞价日 09:27 后能看到当日竞价行
- [ ] 收盘日 15:43 后能看到当日收盘行
- [ ] GitHub Actions `pages_deploy.yml` 最近一次成功
- [ ] 修改文档后三个仓库内容一致
