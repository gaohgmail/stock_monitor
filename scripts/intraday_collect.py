#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""盘中行情采集（独立流水线；2026-12-26 改版：远程触发，无定时启动时间）

触发方式：只靠远程触发（workflow_dispatch / repository_dispatch），workflow 里不设 schedule。
建议北京时间 09:10 左右触发（避开 09:18 的原竞价任务；两者数据仓/concurrency 组都不同，可同时跑）。

当天时间表（一次触发，从触发时刻起按下面时刻表跑到 15:00 收盘；已过的阶段自动跳过）
  09:14:00            抓第一帧（标签 "09:14"）
  09:15–09:24 每分钟   每分钟 :00.35 抓一帧（标签 "09:15" … "09:24"）
  09:25:10             抓一帧全市场集合竞价最终撮合结果（腾讯；09:25 后、09:30 前只抓这一次）
                      （2026-12-28 取消原 09:24:25–09:25:00 腾讯/新浪轮流秒级段：间隔 2~3 秒、
                       新浪帧现价/成交额多为 0，且漏掉 09:25 最终撮合结果）
  09:30–11:30 每分钟   每分钟 :00.35 抓一帧（腾讯）
  11:30–13:00         午休不抓
  13:00–15:00 每分钟   每分钟 :00.35 抓一帧（腾讯）
  15:00 收尾           上传最后一块后退出
（12:45 之后触发则跳过上午，只跑 13:00–15:00）

数据落独立 HuggingFace 数据仓 GAOH17/stock-monitor-intraday：
      intraday/YYYY-MM-DD/HHMM.csv.gz     # 每 10 分钟一个块（HHMM 为块起始，如 0910、0920 …），整块覆盖上传
  每 5 分钟把当前块整份上传一次；启动时先读回当前块已有标签 → 重跑跳过已有（断点续跑）。
  不 clone 主数据仓、不 git push、不触发其它 workflow。

列（11 列）
  分钟, 代码, 现价, 涨跌幅, 成交额万, 买一价, 买一量, 卖一价, 卖一量, 量比, 行情时间
  （2026-12-26 按用户要求去掉：昨收、成交量、涨停价、跌停价；新浪帧的 量比 留空）

模式（--mode）
  auto   默认：按上面时间表跑
  probe  09:14:50–09:16:10 每 10 秒打印一次有值股票数（验证 9:15 集合竞价数据），不写文件不传 HF
  once   立刻抓一帧打印统计（加 --upload 会传一份到 intraday_test/），本地自测用

环境变量
  HF_TOKEN               HuggingFace 写权限 token（GitHub secret 里的 HF_TOKEN 即可）
  INTRADAY_PATH_PREFIX   默认 "intraday"（测试时用 "intraday_test" 走另一个路径）
  INTRADAY_HF_REPO       默认 "GAOH17/stock-monitor-intraday"
"""
import argparse
import csv
import datetime as dt
import gzip
import io
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODES_CSV = os.path.join(ROOT, "代码.csv")
CALENDAR_CSV = os.path.join(ROOT, "metadata", "交易日历.csv")

HF_REPO = os.environ.get("INTRADAY_HF_REPO", "GAOH17/stock-monitor-intraday")
HF_TOKEN = os.environ.get("HF_TOKEN", "").strip()
HF_BASE = "https://huggingface.co"
PATH_PREFIX = os.environ.get("INTRADAY_PATH_PREFIX", "intraday").strip("/")

TENCENT_BATCH = 400      # 腾讯批量接口每串代码数
TENCENT_THREADS = 8
SINA_BATCH = 500         # 新浪批量接口每串代码数（实测 500 只 0.6 秒/批）
SINA_THREADS = 6
UPLOAD_EVERY_SEC = 300
BJ = dt.timezone(dt.timedelta(hours=8))

HEADER = ["分钟", "代码", "现价", "涨跌幅", "成交额万",
          "买一价", "买一量", "卖一价", "卖一量", "量比", "行情时间"]

_CODES_CACHE = None


# ---------------- 时间 ----------------
def beijing_now():
    return dt.datetime.now(BJ)


def at(day, h, m, s=0, us=0):
    return dt.datetime(day.year, day.month, day.day, h, m, s, us, tzinfo=BJ)


def sleep_until(target):
    while True:
        left = (target - beijing_now()).total_seconds()
        if left <= 0:
            break
        time.sleep(min(left, 2.0))


def is_trading_day(day):
    """读 metadata/交易日历.csv：True/False；读不到或日历没覆盖到今天 → None（保守放行）"""
    try:
        with io.open(CALENDAR_CSV, "r", encoding="utf-8-sig", newline="") as f:
            dates = [r[0].strip() for r in csv.reader(f) if r and r[0].strip() and not r[0].startswith("trade_date")]
    except Exception as e:
        print(f"[warn] 交易日历读不到（{e}），不拦截")
        return None
    if not dates:
        return None
    s = str(day)
    if dates[0] <= s <= dates[-1]:
        return s in set(dates)
    return None


# ---------------- 行情抓取（腾讯 / 新浪，标准库） ----------------
def http_get_text(url, encoding="gbk", timeout=15, headers=None):
    h = {"User-Agent": "Mozilla/5.0 (intraday-collect)"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode(encoding, "ignore")


def code_prefix(c6):
    """6 位代码 → 带市场前缀的代码（腾讯、新浪都用 sz000001 / sh600000 / bj920158 这种写法）"""
    if c6.startswith("92") or c6[:1] in ("4", "8"):
        return "bj" + c6
    if c6[:1] in ("6", "9"):
        return "sh" + c6
    return "sz" + c6


def load_codes():
    global _CODES_CACHE
    if _CODES_CACHE is not None:
        return _CODES_CACHE
    out, seen = [], set()
    with io.open(CODES_CSV, "r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            c6 = "".join(ch for ch in str(r.get("code", "")) if ch.isdigit()).zfill(6)
            if len(c6) == 6 and c6 not in seen:
                seen.add(c6)
                out.append(code_prefix(c6))
    _CODES_CACHE = out
    return out


def fetch_tencent_batch(prefix_codes):
    url = "https://qt.gtimg.cn/q=" + ",".join(prefix_codes)
    last = None
    for attempt in range(3):
        try:
            return http_get_text(url, timeout=15, headers={"Referer": "https://gu.qq.com/"})
        except Exception as e:  # noqa
            last = e
            time.sleep(0.4 + attempt * 0.6)
    print(f"  [warn] 腾讯批量抓取失败 {len(prefix_codes)} 只: {last}")
    return None


def parse_tencent_lines(text):
    """腾讯 qt.gtimg.cn 返回 → [代码, 现价, 涨跌幅, 成交额万, 买一价, 买一量, 卖一价, 卖一量, 量比, 行情时间]"""
    rows = []
    for seg in text.split(";"):
        if '="' not in seg:
            continue
        p = seg.split('"', 1)[1].split("~")
        if len(p) < 50 or not p[1]:
            continue
        t = p[30] if len(p) > 30 else ""
        tick = f"{t[8:10]}:{t[10:12]}:{t[12:14]}" if len(t) >= 14 else t
        rows.append([p[2], p[3], p[32], p[37], p[9], p[10], p[19], p[20], p[49], tick])
    return rows


def fetch_sina_batch(prefix_codes):
    url = "https://hq.sinajs.cn/list=" + ",".join(prefix_codes)
    last = None
    for attempt in range(3):
        try:
            return http_get_text(url, timeout=15, headers={"Referer": "https://finance.sina.com.cn"})
        except Exception as e:  # noqa
            last = e
            time.sleep(0.4 + attempt * 0.6)
    print(f"  [warn] 新浪批量抓取失败 {len(prefix_codes)} 只: {last}")
    return None


def _strip0(s):
    s = (s or "").strip()
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def parse_sina_lines(text):
    """新浪 hq.sinajs.cn 返回 → 同一套 10 列（量比留空；买一量/卖一量 新浪单位是股，÷100 换成手）
    新浪字段：0名称 2昨收 3现价 9成交额(元) 10买一量(股) 11买一价 20卖一量(股) 21卖一价 31时间"""
    rows = []
    for seg in text.split(";"):
        if '="' not in seg:
            continue
        head, rest = seg.split('="', 1)
        sym = head.strip().split("_")[-1]      # 如 sz000001 / bj920158
        if len(sym) < 8:
            continue
        code = sym[-6:]
        if not code.isdigit():
            continue
        p = rest.strip().strip('"').split(",")
        if len(p) < 32:
            continue
        try:
            now_v = float(p[3] or 0)
            prev_v = float(p[2] or 0)
            amt_wan = float(p[9] or 0) / 10000.0
            b1_lot = float(p[10] or 0) / 100.0
            a1_lot = float(p[20] or 0) / 100.0
        except ValueError:
            continue
        pct = (now_v / prev_v - 1.0) * 100.0 if prev_v > 0 else 0.0
        rows.append([code, _strip0(p[3]), f"{pct:.2f}", f"{amt_wan:.2f}",
                     _strip0(p[11]), _strip0(f"{b1_lot:.2f}"), _strip0(p[21]), _strip0(f"{a1_lot:.2f}"),
                     "", p[31].strip()])
    return rows


def _finalize(label, rows, fail_batches, t0, source):
    if not rows:
        return None, {"rows": 0, "fail_batches": fail_batches, "sec": time.time() - t0}
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerows([[label] + r for r in rows])
    chunk = buf.getvalue()
    moved = 0
    amt = 0.0
    ticks = []
    for r in rows:
        try:
            if r[2] not in ("", "0", "0.00"):
                moved += 1
            amt += float(r[3] or 0)
        except (ValueError, IndexError):
            pass
        if r[9]:
            ticks.append(r[9])
    stats = {"rows": len(rows), "moved": moved, "amt_yi": amt / 1e4, "fail_batches": fail_batches,
             "tick_min": min(ticks) if ticks else "?", "tick_max": max(ticks) if ticks else "?",
             "sec": time.time() - t0, "source": source}
    return chunk, stats


def snapshot(label, source="tencent"):
    """抓一帧全市场快照（source: tencent / sina），返回 (csv_chunk_text, stats_dict)"""
    codes = load_codes()
    t0 = time.time()
    if source == "sina":
        batches = [codes[i:i + SINA_BATCH] for i in range(0, len(codes), SINA_BATCH)]
        with ThreadPoolExecutor(max_workers=SINA_THREADS) as ex:
            results = list(ex.map(fetch_sina_batch, batches))
        rows, fails = [], 0
        for text in results:
            if text is None:
                fails += 1
                continue
            rows.extend(parse_sina_lines(text))
        return _finalize(label, rows, fails, t0, "sina")
    batches = [codes[i:i + TENCENT_BATCH] for i in range(0, len(codes), TENCENT_BATCH)]
    with ThreadPoolExecutor(max_workers=TENCENT_THREADS) as ex:
        results = list(ex.map(fetch_tencent_batch, batches))
    rows, fails = [], 0
    for text in results:
        if text is None:
            fails += 1
            continue
        rows.extend(parse_tencent_lines(text))
    return _finalize(label, rows, fails, t0, "tencent")


# ---------------- HF 读写（官方 huggingface_hub；不 clone、不 git push） ----------------
def block_of(label):
    """'09:15' 或 '09:24:25' → '0910' / '0920'（10 分钟块，按块起始命名）"""
    return label[:4] + "0"


def block_path(day, block):
    return f"{PATH_PREFIX}/{day}/{block}.csv.gz"


def hf_download(path, timeout=60):
    """从 HF 读回文件（官方 huggingface_hub，自动缓存）；文件不存在 → None"""
    try:
        from huggingface_hub import hf_hub_download
    except Exception as e:  # noqa
        print(f"  [warn] 未安装 huggingface_hub（{e}），无法读回已有数据")
        return None
    try:
        local = hf_hub_download(repo_id=HF_REPO, filename=path, repo_type="dataset",
                                token=HF_TOKEN or None)
        with open(local, "rb") as f:
            return f.read()
    except Exception as e:  # noqa
        name = type(e).__name__
        msg = str(e)
        if "EntryNotFound" in name or "NotFound" in name or "404" in msg:
            return None
        print(f"  [warn] 读 HF {path} 失败: {name}: {msg[:140]}")
        return None


def hf_upload(path, blob, summary, retries=3):
    """上传单个文件到 HF（gz 是二进制，HF 现在要求走 Xet/LFS，所以用官方 huggingface_hub）"""
    if not HF_TOKEN:
        print("  [warn] 没有 HF_TOKEN，跳过上传")
        return False
    if len(blob) > 9 * 1024 * 1024:
        print(f"  [warn] {path} 体积 {len(blob) / 1048576:.1f}MB，偏大")
    try:
        from huggingface_hub import HfApi
    except Exception as e:  # noqa
        print(f"  [warn] 未安装 huggingface_hub（{e}），跳过上传")
        return False
    api = HfApi(token=HF_TOKEN)
    for i in range(retries):
        try:
            api.upload_file(path_or_fileobj=io.BytesIO(blob), path_in_repo=path,
                            repo_id=HF_REPO, repo_type="dataset", commit_message=summary)
            print(f"  [hf] 已上传 {path}（{len(blob) / 1024:.0f} KB）", flush=True)
            return True
        except Exception as e:  # noqa
            print(f"  [warn] 上传失败（{i + 1}/{retries}）: {type(e).__name__}: {str(e)[:160]}")
            time.sleep(2 * (i + 1))
    return False


def load_block(day, block):
    """读回 HF 上该块已有数据 → {label: csv_chunk_text}（断点续跑用；label 可以是 '09:24' 或 '09:24:25'）"""
    blob = hf_download(block_path(day, block))
    chunks = {}
    if not blob:
        return chunks
    try:
        text = gzip.decompress(blob).decode("utf-8")
    except Exception as e:  # noqa
        print(f"  [warn] 解析已有 {block_path(day, block)} 失败: {e}")
        return chunks
    lines = text.splitlines()
    if lines and lines[0].startswith("分钟"):
        lines = lines[1:]
    cur, buf = None, []
    for ln in lines:
        if not ln:
            continue
        m = ln.split(",", 1)[0]
        if m != cur:
            if cur is not None:
                chunks[cur] = "\n".join(buf) + "\n"
            cur, buf = m, [ln]
        else:
            buf.append(ln)
    if cur is not None:
        chunks[cur] = "\n".join(buf) + "\n"
    print(f"  [resume] HF 已有 {block_path(day, block)}：{len(chunks)} 个时间片段", flush=True)
    return chunks


def serialize_block(chunks):
    buf = io.StringIO()
    buf.write(",".join(HEADER) + "\n")
    for m in sorted(chunks.keys()):
        buf.write(chunks[m])
    return gzip.compress(buf.getvalue().encode("utf-8"), compresslevel=6)


def flush_block(day, block, chunks):
    if not chunks:
        return
    blob = serialize_block(chunks)
    hf_upload(block_path(day, block), blob, f"intraday {day} {block[:2]}:{block[2:]}块 共{len(chunks)}帧")


# ---------------- 采集（Recorder + 时刻表） ----------------
class Recorder:
    def __init__(self, day):
        self.day = day
        self.blocks = {}        # block -> {label: chunk}
        self.cur_block = None
        self.last_upload = 0.0
        self.frames = 0

    def _ensure(self, block):
        if self.cur_block is None:
            self.cur_block = block
            self.blocks[block] = load_block(self.day, block)
        elif block != self.cur_block:
            self.upload()      # 跨块：先把上一块整份收尾上传
            self.cur_block = block
            self.blocks[block] = load_block(self.day, block)

    def has(self, label):
        b = block_of(label)
        return b in self.blocks and label in self.blocks[b]

    def record(self, label, source="tencent", allow_upload=True):
        b = block_of(label)
        self._ensure(b)
        if label in self.blocks[b]:
            return True
        chunk, st = snapshot(label, source)
        if not chunk:
            print(f"[{beijing_now().strftime('%H:%M:%S')}] {label} {source} 抓取失败（无数据）", flush=True)
            return False
        self.blocks[b][label] = chunk
        self.frames += 1
        print(f"[{beijing_now().strftime('%H:%M:%S')}] {label} {source} 行数={st['rows']} "
              f"涨跌幅≠0={st['moved']} 成交额={st['amt_yi']:.2f}亿 "
              f"行情时间={st['tick_min']}~{st['tick_max']} 耗时={st['sec']:.1f}s "
              f"失败批={st['fail_batches']}", flush=True)
        if allow_upload and time.time() - self.last_upload >= UPLOAD_EVERY_SEC:
            self.upload()
        return True

    def upload(self):
        if self.cur_block is not None and self.blocks.get(self.cur_block):
            flush_block(self.day, self.cur_block, self.blocks[self.cur_block])
            self.last_upload = time.time()


def minute_phase(rec, day, h1, m1, h2, m2):
    """从 h1:m1 到 h2:m2（含）每分钟 :00.35 抓一帧（腾讯）；已过去的分钟自动跳过"""
    t = at(day, h1, m1, 0)
    end = at(day, h2, m2, 0)
    while t <= end:
        target = t + dt.timedelta(seconds=0.35)
        now = beijing_now()
        if now <= target + dt.timedelta(seconds=55):
            if now < target:
                sleep_until(target)
            rec.record(t.strftime("%H:%M"), "tencent")
        t += dt.timedelta(minutes=1)
    rec.upload()


def _chunk_auction_stats(chunk):
    """统计 09:25 帧行数与成交额>0 的股票数（用于判断数据源是否已刷新）。"""
    rows = 0
    amt_nz = 0
    for ln in (chunk or "").splitlines():
        parts = ln.split(",")
        if len(parts) < 5:
            continue
        rows += 1
        try:
            if float(parts[4] or 0) > 0:
                amt_nz += 1
        except ValueError:
            pass
    return rows, amt_nz


def auction_result_phase(rec, day):
    """09:25:10 抓一帧全市场集合竞价最终撮合结果（腾讯）；异常时 10 秒后重试，09:29:40 前停止。"""
    if beijing_now() >= at(day, 9, 30, 0):
        print("[auction] 已过 09:30，跳过 09:25 竞价结果采集", flush=True)
        return
    target = at(day, 9, 25, 10)
    if beijing_now() < target:
        print("[wait] 等到 09:25:10 抓集合竞价最终撮合结果…", flush=True)
        sleep_until(target)
    block = block_of("09:25")
    for attempt in range(4):
        if beijing_now() >= at(day, 9, 29, 40):
            print("[auction] 已接近 09:30，停止重试", flush=True)
            break
        if rec.has("09:25"):
            chunk = rec.blocks.get(block, {}).get("09:25", "")
        else:
            ok = rec.record("09:25", "tencent", allow_upload=False)
            chunk = rec.blocks.get(block, {}).get("09:25", "") if ok else ""
        rows, amt_nz = _chunk_auction_stats(chunk)
        if rows >= 4000 and amt_nz >= 1000:
            print(f"[auction] 09:25 竞价结果校验通过：行数={rows} 成交额>0={amt_nz}", flush=True)
            break
        print(f"[auction] 09:25 数据可能未刷新（行数={rows} 成交额>0={amt_nz}），10s 后重试", flush=True)
        if block in rec.blocks:
            rec.blocks[block].pop("09:25", None)
        if attempt == 3:
            break
        sleep_until(min(beijing_now() + dt.timedelta(seconds=10), at(day, 9, 29, 50)))
    rec.upload()


def burst_phase(rec, day):
    """09:24:25–09:25:00：腾讯 / 新浪 轮流连续抓（秒级标签）；09:25:00 停。
    2026-12-28 起停用（调用处已注释），保留函数备查。"""
    start = at(day, 9, 24, 25)
    end = at(day, 9, 25, 0)
    now = beijing_now()
    if now >= end:
        print("[burst] 已过 09:25:00，跳过秒级段", flush=True)
        return
    if now < start:
        print("[wait] 等到 09:24:25:00 开始 腾讯/新浪 轮流秒级抓…", flush=True)
        sleep_until(start)
    turn = 0
    n = 0
    while beijing_now() < end:
        label = beijing_now().strftime("%H:%M:%S")
        if rec.has(label):
            time.sleep(0.15)
            continue
        src = "tencent" if turn % 2 == 0 else "sina"
        ok = rec.record(label, src, allow_upload=False)
        turn += 1
        if ok:
            n += 1
    print(f"[burst] 09:24:25–09:25:00 共 {n} 帧（腾讯/新浪轮流，%d 次尝试）" % turn, flush=True)
    rec.upload()


def run_session(day):
    rec = Recorder(day)
    # 1) 09:14:00 第一帧
    t0914 = at(day, 9, 14, 0)
    now = beijing_now()
    if now <= at(day, 9, 14, 30):
        if now < t0914:
            print("[wait] 等到 09:14:00 抓第一帧…", flush=True)
            sleep_until(t0914)
        rec.record("09:14", "tencent")
    # 2) 09:15–09:24 每分钟
    minute_phase(rec, day, 9, 15, 9, 24)
    # 3) 2026-12-28 停用 09:24:25–09:25:00 腾讯/新浪轮流秒级段（新浪现价/成交额多为0，且缺09:25最终撮合）
    # burst_phase(rec, day)
    # 3.5) 09:25:10 抓集合竞价最终撮合结果一次（09:25 后、09:30 前）
    auction_result_phase(rec, day)
    # 4) 09:30–11:30 每分钟
    if beijing_now() < at(day, 13, 0, 0):
        print("[phase] 09:30–11:30 每分钟…", flush=True)
    minute_phase(rec, day, 9, 30, 11, 30)
    rec.upload()
    # 5) 午休 → 13:00–15:00 每分钟
    if beijing_now() < at(day, 13, 0, 0):
        print("[lunch] 午休，等到 13:00:00 继续…", flush=True)
    minute_phase(rec, day, 13, 0, 15, 0)
    # 6) 收尾
    t_end = at(day, 15, 0, 59, 500000)
    if beijing_now() < t_end:
        sleep_until(t_end)
    rec.upload()
    print(f"[done] 本次共新抓 {rec.frames} 帧；上传目录 {PATH_PREFIX}/{day}/", flush=True)


# ---------------- probe / once ----------------
def probe(seconds=60):
    now = beijing_now()
    day = now.date()
    start = at(day, 9, 14, 50)
    end = at(day, 9, 16, 10)
    if now > end:
        print(f"[probe] 当前不在 09:14:50–09:16:10，立即探测 {seconds} 秒")
        start, end = now, now + dt.timedelta(seconds=seconds)
    if now < start:
        print(f"[probe] 等待到 {start.strftime('%H:%M:%S')} …")
        sleep_until(start)

    codes = load_codes()[::20][:280]        # 抽样约 280 只
    print(f"[probe] 抽样 {len(codes)} 只，每 10 秒一报（腾讯；另附新浪 2 只对照）", flush=True)
    while beijing_now() <= end:
        t0 = time.time()
        text = fetch_tencent_batch(codes)
        if text:
            rows = parse_tencent_lines(text)
            nz = sum(1 for r in rows if r[1] not in ("", "0", "0.00"))
            chg = sum(1 for r in rows if r[2] not in ("", "0", "0.00"))
            amt = sum(1 for r in rows if r[3] not in ("", "0", "0.00"))
            ticks = sorted(set(r[9] for r in rows if r[9]))
            tx = (f"返回={len(rows)} 有价={nz} 涨跌幅≠0={chg} 有成交额={amt} "
                  f"行情时间={ticks[0] if ticks else '?'}~{ticks[-1] if ticks else '?'}")
        else:
            tx = "腾讯抓取失败"
        try:
            sina_txt = http_get_text("https://hq.sinajs.cn/list=sz000001,sh600000", encoding="gbk",
                                     headers={"Referer": "https://finance.sina.com.cn"})
            parts = sina_txt.split('"')
            s_sz = parts[1].split(",") if len(parts) > 1 else []
            s_sh = parts[3].split(",") if len(parts) > 3 else []
            sina_str = (f"新浪 平安银行: 现价={s_sz[3] if len(s_sz) > 3 else '?'} "
                        f"成交量股={s_sz[8] if len(s_sz) > 8 else '?'} 时间={s_sz[31] if len(s_sz) > 31 else '?'}"
                        f" | 浦发: 现价={s_sh[3] if len(s_sh) > 3 else '?'} 时间={s_sh[31] if len(s_sh) > 31 else '?'}")
        except Exception as e:  # noqa
            sina_str = f"新浪抓取失败: {e}"
        print(f"[probe {beijing_now().strftime('%H:%M:%S')}] 腾讯 {tx} 耗时={time.time() - t0:.1f}s | {sina_str}",
              flush=True)
        sleep_until(beijing_now() + dt.timedelta(seconds=10))
    print("[probe] 结束")


def once(upload=False):
    now = beijing_now()
    label = now.strftime("%H:%M")
    chunk, st = snapshot(label, "tencent")
    print(f"[once] {label} 行数={st.get('rows')} 涨跌幅≠0={st.get('moved')} 成交额={st.get('amt_yi', 0):.2f}亿 "
          f"行情时间={st.get('tick_min')}~{st.get('tick_max')} 耗时={st.get('sec', 0):.1f}s")
    if chunk:
        ls = chunk.splitlines()
        print("  前 2 行示例: " + ls[0][:130])
        print("                " + ls[1][:130])
    # 顺便测一帧新浪，确认两路口径一致
    chunk_s, st_s = snapshot(label, "sina")
    print(f"[once-sina] 行数={st_s.get('rows')} 涨跌幅≠0={st_s.get('moved')} 成交额={st_s.get('amt_yi', 0):.2f}亿 "
          f"行情时间={st_s.get('tick_min')}~{st_s.get('tick_max')} 耗时={st_s.get('sec', 0):.1f}s")
    if chunk_s:
        print("  sina 前 1 行: " + chunk_s.splitlines()[0][:130])
    if upload and chunk:
        blob = gzip.compress((",".join(HEADER) + "\n" + chunk).encode("utf-8"), compresslevel=6)
        path = f"{PATH_PREFIX}/once_{now.strftime('%Y%m%d_%H%M')}.csv.gz"
        ok = hf_upload(path, blob, f"once test {label}")
        print("  upload ok" if ok else "  upload FAILED")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["auto", "probe", "once"], default="auto")
    ap.add_argument("--upload", action="store_true", help="仅 once 模式：顺便传一份测试文件到 HF")
    ap.add_argument("--probe-seconds", type=int, default=60)
    args = ap.parse_args()

    print(f"[start] 北京时间 {beijing_now().strftime('%Y-%m-%d %H:%M:%S')} mode={args.mode} "
          f"repo={HF_REPO} prefix={PATH_PREFIX} token={'有' if HF_TOKEN else '无'}", flush=True)

    if args.mode == "once":
        once(upload=args.upload)
        return
    if args.mode == "probe":
        probe(args.probe_seconds)
        return

    now = beijing_now()
    td = is_trading_day(now.date())
    if td is False:
        print(f"[exit] {now.date()} 不在交易日历里（非交易日），不采集")
        return
    hm = now.hour * 60 + now.minute
    if 11 * 60 + 31 <= hm < 12 * 60 + 45:
        print("[exit] 午休时间（11:31–12:44）：上午段请在 09:10 左右触发；下午段请 12:45 之后触发")
        return
    if not (8 * 60 + 50 <= hm <= 15 * 60):
        print(f"[exit] 当前 {now.strftime('%H:%M')} 不在触发时段（08:50–15:00），不采集")
        return
    day = now.date()
    if now < at(day, 9, 14, 0):
        print("[wait] 等到 09:14:00 抓第一帧…", flush=True)
        sleep_until(at(day, 9, 14, 0))
    run_session(day)


if __name__ == "__main__":
    main()