# HF A股集合竞价数据查询与提取指南

> 数据源：Hugging Face `venvoo/china-a-share-l2-level2-limit-order-book-tick-data`
> 用途：查询/提取 **09:15–09:25 集合竞价虚拟撮合报价**（不是逐笔成交，也不是 09:25 单帧结果）
> 权限：gated，需要 huggingface 账号先 Like 仓库 + 关注作者 + Request access；下载/查询需 Read Token
> License：research-use-only（学术/非商业研究；原始数据权利归原权利人）

## 适用场景

- 查某只股票某天 09:15–09:25 的虚拟匹配价、虚拟匹配量、买卖未匹配量
- 批量提取某段日期、某个股票池的集合竞价时序
- 不想下载每天约 1.1GB 的整天 `行情.parquet`
- 需要 2017–2026 历史集合竞价数据（该仓覆盖 2017-01-03 至 2026-12-28，共 2,425 个交易日）

## 数据概况

仓库：https://huggingface.co/datasets/venvoo/china-a-share-l2-level2-limit-order-book-tick-data

每天一个目录 `YYYYMMDD/`，包含：

| 文件 | 内容 |
|---|---|
| `行情.parquet` | 十档行情快照，约 3 秒/条（集合竞价快照也在里面） |
| `逐笔委托.parquet` | 逐笔委托 |
| `逐笔成交.parquet` | 逐笔成交（含深市撤单记录） |

**只做竞价报价时只需要 `行情.parquet`**，不需要下载逐笔委托、逐笔成交。

以 `20261228/行情.parquet` 实测：

- 压缩体积约 1.10GB，2,896 万行，66 列，235 个 row group
- 09:25 前共 445,818 条行情，覆盖 7,781 个代码（含 ETF、债券等非股票品种）
- `行情` 文件按 `wind_code` 排序，单只股票的行集中在 1–2 个 row group，适合远程范围查询

## 集合竞价字段口径

`行情.parquet` 字段：

```text
wind_code, time, price, ask_px1..10, ask_vol1..10, bid_px1..10, bid_vol1..10, ...
```

竞价阶段（约 09:15–09:25）字段含义：

| 字段 | 含义 |
|---|---|
| `wind_code` | 带市场后缀的代码，如 `000001.SZ`、`600000.SH`、`688001.SH` |
| `time` | `HHMMSSmmm`，如 `91500000` = 09:15:00.000 |
| `ask_px1` / `bid_px1` | 虚拟匹配价（竞价期间两者相等） |
| `ask_vol1` / `bid_vol1` | 虚拟匹配量（竞价期间两者相等） |
| `ask_vol2` | 卖方虚拟未匹配量 |
| `bid_vol2` | 买方虚拟未匹配量 |
| `price` | 竞价期间通常为 0；09:25 开盘后才变成真实现价 |

注意：

- 09:12–09:15 之间可能有全零占位行，查询时用 `ask_px1 > 0` 过滤
- `09:25:00`（深市）或 `09:25:03`（沪市）已经是真实开盘快照，不是虚拟撮合；提取虚拟序列要用 `time < 92500000`
- 沪市样本快照间隔约 3 秒；深市样本多数约 9 秒；具体以实际数据为准
- 仓库包含 ETF、债券等品种；做个股研究要先用证券名录限定股票池
- 后缀不完全可靠（部分上交所 ETF/债券可能带 `.SZ`），严谨场景用证券名录核对交易所

## 远程查询单只股票（推荐）

不用下载整天文件。安装 DuckDB 后，通过 `hf://` 远程范围读取：

```bash
pip install duckdb
```

```python
import duckdb

token = "hf_xxx"  # 换成你的 HF Read Token，不要提交到仓库
con = duckdb.connect()
con.execute("INSTALL httpfs; LOAD httpfs;")
con.execute(f"CREATE SECRET hfsecret (TYPE HUGGINGFACE, TOKEN '{token}')")

path = (
    "hf://datasets/venvoo/china-a-share-l2-level2-limit-order-book-tick-data"
    "@main/20261228/行情.parquet"
)

sql = f"""
SELECT
    wind_code,
    time,
    ask_px1 AS virtual_price,
    ask_vol1 AS matched_volume,
    ask_vol2 AS ask_unmatched,
    bid_vol2 AS bid_unmatched
FROM read_parquet('{path}')
WHERE wind_code = '000001.SZ'
  AND time >= 91500000
  AND time < 92500000
  AND ask_px1 > 0
ORDER BY time
"""

rows = con.execute(sql).fetchall()
print(len(rows))
for r in rows[:5]:
    print(r)
```

实测：`000001.SZ` 在 `20261228` 上述条件返回 63 行，耗时约 5.8 秒，没有落盘 1.1GB 原始文件（若把 09:25:00 开盘行也算上是 64 行）。

只取虚拟撮合序列时可再加 `AND time < 92500000`：

- 000001.SZ：09:15:00–09:24:57，共 63 条虚拟竞价快照
- 600000.SH：09:15:02–09:24:59，共 183 条虚拟竞价快照（间隔多为 3 秒）
- 600519.SH：09:15:01 起；688001.SH：09:15:01 起

> 需要固定版本复现时，把 `@main` 换成具体 commit SHA；20261228 当前 SHA：`4fc89e591274e319dd051e3400c2fa5a042f0aae`。

## 查询多只股票

把 `WHERE wind_code = '000001.SZ'` 改成：

```sql
WHERE wind_code IN ('000001.SZ', '600000.SH', '688001.SH')
```

少量股票远程查询即可；如果是全市场/整天，直接下载当日 `行情.parquet` 更快。

## 下载整天文件

```python
import os
from huggingface_hub import hf_hub_download

os.environ["HF_TOKEN"] = "hf_xxx"  # 换成你的 Read Token

path = hf_hub_download(
    repo_id="venvoo/china-a-share-l2-level2-limit-order-book-tick-data",
    repo_type="dataset",
    filename="20261228/行情.parquet",
    local_dir="./hf_data",
)
print(path)
```

本地 DuckDB/PyArrow 过滤：

```python
import duckdb

con = duckdb.connect()
rows = con.execute("""
SELECT wind_code, time,
       ask_px1 AS virtual_price,
       ask_vol1 AS matched_volume,
       ask_vol2 AS ask_unmatched,
       bid_vol2 AS bid_unmatched
FROM read_parquet('./hf_data/20261228/行情.parquet')
WHERE time >= 91500000
  AND time < 92500000
  AND ask_px1 > 0
ORDER BY wind_code, time
""").fetchall()
```

全市场提取后可只保存小字段表（按日期/股票输出 Parquet 或 CSV），后续不必重复下载原始大文件。

## 常见问题

**必须全天全部下载吗？**
不用。单只/少量股票直接用 DuckDB `hf://` 远程查询；全市场再下载整天 `行情.parquet`。

**能直接下载某只股票的文件吗？**
HF 仓库没有按股票拆分的文件，只有每天一个 `行情.parquet`。但文件按 `wind_code` 排序，单只股票集中在 1–2 个 row group，远程查询会自动做范围读取；也可以查询后导出单股 CSV/Parquet。

**HF 网页能直接看吗？**
该仓库关闭了 Dataset Viewer，网页不能直接筛选；用 DuckDB 远程 SQL 或下载后本地过滤。

**和 `phields/a-share-l2-market-depth` 有什么区别？**
`phields` 那个公开无需申请，但只有 30 个交易日（2026-04 和 2026-07 的部分日期），沪市 60/68 从 09:18:24 才开始；本仓 `venvoo` 覆盖 2017–2026 且沪深都从约 09:15 开始，更完整。

## 合规提醒

- 仅用于学术/非商业研究，遵守仓库 LICENSE 及数据源授权条款
- 不要把 HF Token 写入代码、文档或提交历史
- 不要把原始数据重新分发到公开仓库；研究派生结果也注意脱敏和授权范围
