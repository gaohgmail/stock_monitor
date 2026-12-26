#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""盘中每分钟行情采集（独立流水线，零依赖：只用 Python 标准库）

用途
  交易日 09:15–11:30、13:00–15:00 每 60 秒抓一次 A 股全市场快照（腾讯 qt.gtimg.cn 批量接口，字段位置已核对），
  存到独立的 HuggingFace 数据仓 GAOH17/stock-monitor-intraday：
      intraday/YYYY-MM-DD/HHMM.csv.gz     # 每 10 分钟一个块（HHMM 为块起始，如 0910、0920 …），整块覆盖上传
  每 5 分钟把当前块整份上传一次（HF REST commit API，NDJSON + base64，单文件，不 clone 不 git push），
  所以和主数据仓 GAOH17/stock-monitor-data、和其它 workflow 都没有任何读写交集。
  启动时先从 HF 读回当前块已有分钟 → 重跑会跳过已抓分钟（断点续跑）。
  单块 10 分钟 ≈ 1.6~1.8 MB（gz），远低于 10 MB 的普通文件上限，不会走 LFS。

列（15 列）
  分钟, 代码, 现价, 昨收, 涨跌幅, 成交量手, 成交额万, 买一价, 买一量, 卖一价, 卖一量, 量比, 涨停价, 跌停价, 行情时间

模式（--mode）
  auto   默认：按当前北京时间决定 等 09:15 / 跑上午段 / 等 13:00 / 跑下午段 / 不在窗口直接退出
  probe  09:14:50–09:16:10 每 10 秒打印一次有值股票数（验证 9:15 开盘集合竞价腾讯有没有数据），不写文件不传 HF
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
import json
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

BATCH = 400          # 腾讯批量接口每串代码数（实测 400 只 0.6 秒/批，全市场 5613 只约 8~9 秒）
UPLOAD_EVERY_SEC = 300
BJ = dt.timezone(dt.timedelta(hours=8))

HEADER = ["分钟", "代码", "现价", "昨收", "涨跌幅", "成交量手", "成交额万",
          "买一价", "买一量", "卖一价", "卖一量", "量比", "涨停价", "跌停价", "行情时间"]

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


def plan(now):
    """返回 (act, win_start, win_end)；act ∈ wait/run/exit"""
    day = now.date()
    hm = now.hour * 60 + now.minute
    if 8 * 60 + 50 <= hm < 9 * 60 + 15:
        return ("wait", at(day, 9, 15), at(day, 11, 30, 59))
    if 9 * 60 + 15 <= hm <= 11 * 60 + 30:
        return ("run", now, at(day, 11, 30, 59))
    if 12 * 60 + 45 <= hm < 13 * 60:
        return ("wait", at(day, 13, 0), at(day, 15, 0, 59))
    if 13 * 60 <= hm <= 15 * 60:
        return ("run", now, at(day, 15, 0, 59))
    return ("exit", None, None)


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


# ---------------- 行情抓取（腾讯接口，标准库） ----------------
def http_get_text(url, encoding="gbk", timeout=15, headers=None):
    h = {"User-Agent": "Mozilla/5.0 (intraday-collect)", "Referer": "https://gu.qq.com/"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode(encoding, "ignore")


def code_prefix(c6):
    """6 位代码 → 腾讯接口带市场前缀的代码"""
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


def fetch_batch(prefix_codes):
    url = "https://qt.gtimg.cn/q=" + ",".join(prefix_codes)
    last = None
    for attempt in range(3):
        try:
            return http_get_text(url, timeout=15)
        except Exception as e:  # noqa
            last = e
            time.sleep(0.4 + attempt * 0.6)
    print(f"  [warn] 批量抓取失败 {len(prefix_codes)} 只: {last}")
    return None


def parse_quote_lines(text):
    rows = []
    for seg in text.split(";"):
        if '="' not in seg:
            continue
        body = seg.split('"', 1)[1]
        p = body.split("~")
        if len(p) < 50 or not p[1]:
            continue
        t = p[30] if len(p) > 30 else ""
        tick = f"{t[8:10]}:{t[10:12]}:{t[12:14]}" if len(t) >= 14 else t
        rows.append([p[2], p[3], p[4], p[32], p[6], p[37], p[9], p[10], p[19], p[20],
                     p[49], p[47], p[48], tick])
    return rows


def snapshot(minute):
    """抓一帧全市场快照，返回 (csv_chunk_text, stats_dict)"""
    codes = load_codes()
    rows, fail_batches = [], 0
    t0 = time.time()
    # 并发 4 路抓 15 批（GitHub runner 到腾讯单请求约 1~2 秒，串行要 20 秒+，并发后 5~8 秒）
    batches = [codes[i:i + BATCH] for i in range(0, len(codes), BATCH)]
    with ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(fetch_batch, batches))
    for text in results:
        if text is None:
            fail_batches += 1
            continue
        rows.extend(parse_quote_lines(text))
    if not rows:
        return None, {"rows": 0, "fail_batches": fail_batches}

    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerows([[minute] + r for r in rows])
    chunk = buf.getvalue()

    moved = vol = 0
    amt = 0.0
    ticks = []
    for r in rows:
        try:
            if r[1] not in ("", "0", "0.00") and r[1] != r[2]:
                moved += 1
            if r[4] not in ("", "0", "0.00"):
                vol += 1
            amt += float(r[5] or 0)
        except (ValueError, IndexError):
            pass
        if r[13]:
            ticks.append(r[13])
    stats = {"rows": len(rows), "moved": moved, "vol": vol, "amt_yi": amt / 1e4,
             "fail_batches": fail_batches, "tick_min": min(ticks) if ticks else "?",
             "tick_max": max(ticks) if ticks else "?", "sec": time.time() - t0}
    return chunk, stats


# ---------------- HF 读写（REST + NDJSON，不 clone） ----------------
def block_of(minute):
    """'09:15' → '0910'（10 分钟块，按块起始命名）"""
    return minute[:4] + "0"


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
    """上传单个文件到 HF。
    注意：2026-12 HF 拒绝用 base64 commit 提交二进制文件（gz 报 400 binary files → 要用 Xet/LFS），
    所以上传走官方 huggingface_hub（pip install huggingface_hub 会自动带 hf-xet）。"""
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
    """读回 HF 上该块已有数据 → {minute: csv_chunk_text}（断点续跑用）"""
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
    print(f"  [resume] HF 已有 {block_path(day, block)}：{len(chunks)} 个分钟片段", flush=True)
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
    hf_upload(block_path(day, block), blob, f"intraday {day} {block[:2]}:{block[2:]}块 共{len(chunks)}分钟")


# ---------------- 采集主循环 ----------------
def capture_loop(win_start, win_end):
    day = win_start.date()
    blocks = {}            # block -> {minute: chunk}
    cur_block = None
    last_upload = 0.0
    frames = 0

    def upload_cur():
        nonlocal last_upload
        if cur_block is not None:
            flush_block(day, cur_block, blocks[cur_block])
            last_upload = time.time()

    while True:
        now = beijing_now()
        if now > win_end:
            break
        if now < win_start:
            time.sleep(min(2.0, (win_start - now).total_seconds()))
            continue

        minute = now.strftime("%H:%M")
        block = block_of(minute)
        if cur_block is None:
            cur_block = block
            blocks[block] = load_block(day, block)
        elif block != cur_block:
            # 跨块：先把上一块整份收尾上传，再切到新块
            upload_cur()
            cur_block = block
            blocks[block] = load_block(day, block)

        if minute not in blocks[block]:
            chunk, st = snapshot(minute)
            if chunk:
                blocks[block][minute] = chunk
                frames += 1
                print(f"[{beijing_now().strftime('%H:%M:%S')}] {minute} 行数={st['rows']} "
                      f"现价≠昨收={st['moved']} 成交量>0={st['vol']} 成交额={st['amt_yi']:.2f}亿 "
                      f"行情时间={st['tick_min']}~{st['tick_max']} 耗时={st['sec']:.1f}s "
                      f"失败批={st['fail_batches']}", flush=True)
            else:
                print(f"[{beijing_now().strftime('%H:%M:%S')}] {minute} 抓取失败（无数据），下分钟重试", flush=True)

        if time.time() - last_upload >= UPLOAD_EVERY_SEC:
            upload_cur()

        nxt = (beijing_now() + dt.timedelta(minutes=1)).replace(second=0, microsecond=0) + dt.timedelta(seconds=0.35)
        if nxt > win_end:
            sleep_until(win_end)      # 窗口最后一分钟已抓完，等到窗口结束即退出
            break
        sleep_until(nxt)

    upload_cur()   # 收尾：把最后一块上传
    print(f"[done] 本次共新抓 {frames} 帧；窗口 {win_start.strftime('%H:%M')}–{win_end.strftime('%H:%M')}，"
          f"上传目录 {PATH_PREFIX}/{day}/", flush=True)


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
    codes = codes + ["sh000001", "sz399001", "sz399006", "sh000688"]
    print(f"[probe] 抽样 {len(codes)} 只，每 10 秒一报（腾讯；另附新浪 2 只对照）", flush=True)
    while beijing_now() <= end:
        t0 = time.time()
        text = fetch_batch(codes)
        if text:
            rows = parse_quote_lines(text)
            nz = sum(1 for r in rows if r[1] not in ("", "0", "0.00"))
            unch = sum(1 for r in rows if r[1] == r[2] and r[1] not in ("", "0", "0.00"))
            vol = sum(1 for r in rows if r[4] not in ("", "0", "0.00"))
            ticks = sorted(set(r[13] for r in rows if r[13]))
            tx = (f"返回={len(rows)} 有价={nz} 其中≠昨收={nz - unch} 有量={vol} "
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
    minute = now.strftime("%H:%M")
    chunk, st = snapshot(minute)
    print(f"[once] {minute} 行数={st.get('rows')} 现价≠昨收={st.get('moved')} 成交量>0={st.get('vol')} "
          f"成交额={st.get('amt_yi', 0):.2f}亿 行情时间={st.get('tick_min')}~{st.get('tick_max')} 耗时={st.get('sec', 0):.1f}s")
    if chunk:
        ls = chunk.splitlines()
        print("  前 2 行示例: " + ls[0][:130])
        print("                " + ls[1][:130])
    if upload and chunk:
        blob = gzip.compress((",".join(HEADER) + "\n" + chunk).encode("utf-8"), compresslevel=6)
        path = f"{PATH_PREFIX}/once_{now.strftime('%Y%m%d_%H%M')}.csv.gz"
        ok = hf_upload(path, blob, f"once test {minute}")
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
    act, win_start, win_end = plan(now)
    if act == "exit":
        print(f"[exit] 当前 {now.strftime('%H:%M')} 不在采集窗口（早上 08:50–09:15 等开盘、12:45–13:00 等午盘），直接退出")
        return
    if act == "wait":
        print(f"[wait] 等待到 {win_start.strftime('%H:%M:%S')} 开抓", flush=True)
        sleep_until(win_start)
    capture_loop(win_start, win_end)


if __name__ == "__main__":
    main()