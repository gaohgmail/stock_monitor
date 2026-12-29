#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A股集合竞价虚拟撮合采集（竞价虚拟撮合 09:15–09:24 逐笔快照）

数据来源：通达信行情接口（tdx-python 的 get_call_auction）
存储位置：HuggingFace 数据集 GAOH17/stock-monitor-intraday
          auction_virtual/{YYYY-MM-DD}/sequence.csv.gz   逐条虚拟撮合序列
          auction_virtual/{YYYY-MM-DD}/summary.csv       每只股票汇总 + 入池原因
          auction_virtual/{YYYY-MM-DD}/candidates.csv    候选池清单

说明：
- get_call_auction 只返回“当前交易日”的 09:15–09:24 竞价虚拟撮合序列，一次只能查一只股票；
  09:25 之后的最终开盘撮合由主流程 09:25 全市场竞价快照（data/auction/{date}_竞价行情.csv）负责，
  两者按「日期 + 代码」关联使用，不拼接到同一张表里。
- 本脚本只拉候选池（普通日约 300–600 只），不拉全市场 5500 只。

用法：
  python scripts/collect_auction_virtual.py --data-root data --upload
  python scripts/collect_auction_virtual.py --data-root data --date 2026-12-29 --max-candidates 50 --no-upload
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover
    TZ = None

HF_REPO_DEFAULT = os.environ.get("INTRADAY_HF_REPO", "GAOH17/stock-monitor-intraday")
PATH_PREFIX_DEFAULT = "auction_virtual"
HF_TOKEN = os.environ.get("HF_TOKEN", "").strip()

# 候选池阈值（可按需调整）
TOP_AMOUNT_PREV_DAYS = 200     # 昨日成交额 Top200
TOP_AMOUNT_AUCTION = 100       # 今日竞价成交额 Top100
BIG_CAP_YI = 300               # 大市值门槛：流通市值 ≥300 亿
BIG_CAP_MOVE_PCT = 2.0         # 大市值竞价异动阈值：|涨跌幅| ≥2%
ABS_MOVE_PCT = 7.0             # 全市场竞价异动阈值：|涨跌幅| ≥7%
VOL_RATIO_MIN = 3.0            # 竞价量比 ≥3
RECENT_LIMIT_DAYS = 5          # 近5个交易日涨跌停
MAX_CANDIDATES_DEFAULT = 1000  # 极端日兜底上限

SEQUENCE_COLS = ["日期", "代码", "名称", "时间", "价格原始", "价格(元)", "匹配量", "未匹配量", "flag"]
SUMMARY_COLS = ["日期", "代码", "名称", "条数", "首时间", "首价格(元)", "末时间", "末价格(元)",
                "末匹配量", "末未匹配量", "最大未匹配量", "匹配价变化(元)", "入池原因"]
CANDIDATE_COLS = ["日期", "代码", "名称", "入池原因"]


def beijing_now():
    if TZ is not None:
        return datetime.now(TZ)
    return datetime.now()


def fnum(v):
    try:
        if v is None:
            return None
        s = str(v).strip().replace(",", "")
        if not s:
            return None
        return float(s)
    except Exception:
        return None


def is_excluded(name: str) -> bool:
    n = (name or "").upper()
    return ("ST" in n) or ("退" in n) or n.startswith(("N", "C"))


def resolve_dir(root: Path, kind: str) -> Path:
    """兼容多种目录布局：
    - HF 主数据仓 clone 到 data/ 后为 data/raw 平铺文件（*_收盘行情.csv / *_竞价行情.csv）
    - CNB data 分支 / 本地数据仓为 data/close、data/auction
    - 其他：root/close、root/auction 或 root/raw/{kind}
    """
    candidates = [
        root / "data" / kind,
        root / kind,
        root / "raw" / kind,
        root / "raw",
        root / "data" / "raw",
    ]
    keyword = "收盘" if kind == "close" else "竞价"
    for p in candidates:
        if p.is_dir() and any(p.glob(f"*_{keyword}行情.csv")):
            return p
    for p in candidates:
        if p.is_dir() and p.name == kind:
            return p
    for p in candidates:
        if p.is_dir():
            return p
    return candidates[0]


def list_dated_csv(folder: Path, suffix: str):
    out = []
    if not folder.is_dir():
        return out
    for p in folder.glob(f"*_{suffix}"):
        day = p.name.split("_", 1)[0]
        if len(day) == 10 and day[4] == "-" and day[7] == "-":
            out.append((day, p))
    out.sort(key=lambda x: x[0])
    return out


def read_rows(path: Path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def add_reason(pool, code, name, reason):
    if not code:
        return
    if is_excluded(name):
        return
    item = pool.setdefault(code, {"name": name or "", "reasons": []})
    if name and not item["name"]:
        item["name"] = name
    if reason not in item["reasons"]:
        item["reasons"].append(reason)


def build_candidates(data_root: Path, target_date: str, today_auction_path: Path | None, max_candidates: int = MAX_CANDIDATES_DEFAULT):
    close_dir = resolve_dir(data_root, "close")
    auction_dir = resolve_dir(data_root, "auction")
    close_files = list_dated_csv(close_dir, "收盘行情.csv")
    prev_files = [(d, p) for d, p in close_files if d < target_date]
    pool = defaultdict(lambda: {"name": "", "reasons": []})
    stats = Counter()

    if not prev_files:
        print(f"[warn] 未找到 {target_date} 之前的收盘行情文件（目录 {close_dir}）")
        prev_close_day, prev_close_path = None, None
    else:
        prev_close_day, prev_close_path = prev_files[-1]
        rows = read_rows(prev_close_path)
        # 计算昨日成交额排名
        ranked = []
        for r in rows:
            amt = fnum(r.get("成交额(万)"))
            if amt is not None:
                ranked.append((amt, r))
        ranked.sort(key=lambda x: x[0], reverse=True)
        top_codes = {r.get("code", "").strip() for _, r in ranked[:TOP_AMOUNT_PREV_DAYS]}

        for r in rows:
            code = (r.get("code") or "").strip().lower()
            name = (r.get("name") or "").strip()
            if not code or not name:
                continue
            if is_excluded(name):
                continue
            now = fnum(r.get("now"))
            high = fnum(r.get("high"))
            up = fnum(r.get("涨停价"))
            down = fnum(r.get("跌停价"))
            if now is None or now <= 0:
                continue
            if up is not None and now >= up - 0.005:
                add_reason(pool, code, name, f"昨日涨停({prev_close_day})")
                stats["昨日涨停"] += 1
            if down is not None and now <= down + 0.005:
                add_reason(pool, code, name, f"昨日跌停({prev_close_day})")
                stats["昨日跌停"] += 1
            if high is not None and up is not None and high >= up - 0.005 and now < up - 0.005:
                add_reason(pool, code, name, f"昨日炸板({prev_close_day})")
                stats["昨日炸板"] += 1
            if code in top_codes:
                add_reason(pool, code, name, f"昨日成交额Top{TOP_AMOUNT_PREV_DAYS}")
                stats["昨日成交额Top"] += 1

        # 近 N 个交易日涨跌停
        for day, path in prev_files[-RECENT_LIMIT_DAYS:]:
            try:
                recent_rows = read_rows(path)
            except Exception as e:
                print(f"[warn] 读取 {path.name} 失败: {e}")
                continue
            for r in recent_rows:
                code = (r.get("code") or "").strip().lower()
                name = (r.get("name") or "").strip()
                if not code or not name or is_excluded(name):
                    continue
                now = fnum(r.get("now"))
                up = fnum(r.get("涨停价"))
                down = fnum(r.get("跌停价"))
                if now is None:
                    continue
                hit = False
                if up is not None and now >= up - 0.005:
                    hit = True
                if down is not None and now <= down + 0.005:
                    hit = True
                if hit:
                    add_reason(pool, code, name, f"近{RECENT_LIMIT_DAYS}日涨跌停")
                    stats["近5日涨跌停"] += 1

    # 今日 09:25 竞价快照动态筛选
    if today_auction_path is None:
        p = auction_dir / f"{target_date}_竞价行情.csv"
        if p.is_file():
            today_auction_path = p
    if today_auction_path and Path(today_auction_path).is_file():
        rows = read_rows(Path(today_auction_path))
        ranked = []
        for r in rows:
            amt = fnum(r.get("成交额(万)"))
            if amt is not None:
                ranked.append((amt, r))
        ranked.sort(key=lambda x: x[0], reverse=True)
        top_codes = {r.get("code", "").strip().lower() for _, r in ranked[:TOP_AMOUNT_AUCTION]}

        for r in rows:
            code = (r.get("code") or "").strip().lower()
            name = (r.get("name") or "").strip()
            if not code or not name or is_excluded(name):
                continue
            pct = fnum(r.get("涨跌(%)"))
            vr = fnum(r.get("量比"))
            cap = fnum(r.get("流通市值"))
            now = fnum(r.get("now"))
            up = fnum(r.get("涨停价"))
            down = fnum(r.get("跌停价"))
            if pct is not None and abs(pct) >= ABS_MOVE_PCT:
                add_reason(pool, code, name, f"竞价|涨跌幅|≥{ABS_MOVE_PCT:g}%")
                stats["竞价涨跌幅≥7%"] += 1
            if vr is not None and vr >= VOL_RATIO_MIN:
                add_reason(pool, code, name, f"竞价量比≥{VOL_RATIO_MIN:g}")
                stats["竞价量比≥3"] += 1
            if code in top_codes:
                add_reason(pool, code, name, f"竞价成交额Top{TOP_AMOUNT_AUCTION}")
                stats["竞价成交额Top"] += 1
            if cap is not None and cap >= BIG_CAP_YI and pct is not None and abs(pct) >= BIG_CAP_MOVE_PCT:
                add_reason(pool, code, name, f"大市值≥{BIG_CAP_YI}亿且|涨跌幅|≥{BIG_CAP_MOVE_PCT:g}%")
                stats["大市值异动"] += 1
            if now is not None and up is not None and now >= up - 0.005:
                add_reason(pool, code, name, "竞价涨停")
                stats["竞价涨停"] += 1
            if now is not None and down is not None and now <= down + 0.005:
                add_reason(pool, code, name, "竞价跌停")
                stats["竞价跌停"] += 1
    else:
        print(f"[warn] 未找到今日竞价快照 {target_date}_竞价行情.csv，仅用昨日收盘静态池筛选")
        stats["缺少今日竞价快照"] += 1

    # 优先级排序：涨停/跌停/炸板 > 竞价异动/量比 > 大市值/成交额 > 近5日
    def priority(item):
        reasons = item["reasons"]
        score = 0
        for r in reasons:
            if "涨停" in r or "跌停" in r or "炸板" in r:
                score += 100
            if "≥7%" in r or "竞价涨停" in r or "竞价跌停" in r:
                score += 80
            if "量比" in r:
                score += 50
            if "大市值" in r:
                score += 30
            if "成交额Top" in r:
                score += 20
            if "近5日" in r:
                score += 10
        return (-score, item["name"])

    ordered = sorted(pool.items(), key=lambda kv: priority(kv[1]))
    total = len(ordered)
    cap = max(1, int(max_candidates))
    ordered = ordered[:cap]
    candidates = []
    for code, item in ordered:
        candidates.append({"日期": target_date, "代码": code, "名称": item["name"],
                           "入池原因": "；".join(item["reasons"])})
    print(f"[pool] 候选池共 {len(candidates)} 只（去重前筛选命中 {total} 只，已按优先级截断至 {cap}）")
    print("[pool] 分类命中统计（未去重）: " + "，".join(f"{k}={v}" for k, v in stats.items()))
    return candidates, prev_close_day


def connect_tdx():
    from tdx_py import api
    last = None
    for attempt in range(1, 4):
        try:
            print(f"[tdx] 连接行情服务器（第 {attempt} 次）...", flush=True)
            c = api.dial("", 6000, True)
            print("[tdx] 连接成功", flush=True)
            return c
        except Exception as e:
            last = e
            print(f"[warn] 连接失败: {type(e).__name__}: {e}", flush=True)
            time.sleep(2)
    raise RuntimeError(f"无法连接通达信行情服务器: {last}")


def fetch_one(client, code: str, retries=2):
    last = None
    for i in range(retries):
        try:
            res = client.get_call_auction(code)
            return list(res.list) if hasattr(res, "list") else list(res)
        except Exception as e:
            last = e
            time.sleep(0.2 * (i + 1))
    raise last


def fmt_time(t):
    """tdx 返回时间一般为 'HH:MM:SS' 字符串；也兼容整数格式。"""
    if t is None:
        return ""
    s = str(t).strip()
    if "T" in s:
        # 2026-12-29T09:15:00+08:00 -> 09:15:00
        part = s.split("T", 1)[1]
        return part[:8]
    if " " in s and ":" in s:
        return s.split(" ")[-1][:8]
    if ":" in s:
        return s
    if s.isdigit():
        s = s.zfill(6)
        return f"{s[0:2]}:{s[2:4]}:{s[4:6]}"
    return s


def row_field(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def collect(candidates, target_date, out_dir: Path, max_candidates: int, dry_run=False):
    seq_rows = []
    summary_rows = []
    failed = []
    client = None
    if not dry_run:
        client = connect_tdx()
    t0 = time.time()
    total = len(candidates)
    collected = 0
    for idx, cand in enumerate(candidates[:max_candidates], 1):
        code = cand["代码"]
        name = cand["名称"]
        reason = cand["入池原因"]
        if dry_run:
            print(f"[dry-run] {idx}/{min(total, max_candidates)} {code} {name} {reason}")
            continue
        try:
            records = fetch_one(client, code)
        except Exception as e:
            failed.append((code, name, f"{type(e).__name__}: {e}"))
            if idx <= 3 or idx % 50 == 0:
                print(f"[warn] {code} {name} 拉取失败: {type(e).__name__}: {e}", flush=True)
            continue
        records = records or []
        if not records:
            if idx <= 3 or idx % 50 == 0:
                print(f"[miss] {code} {name} 返回 0 条", flush=True)
            continue
        first = records[0]
        last = records[-1]
        times = [fmt_time(row_field(r, "time")) for r in records]
        prices = [fnum(row_field(r, "price")) or 0.0 for r in records]
        max_unmatched = 0
        for r in records:
            price_raw = fnum(row_field(r, "price")) or 0.0
            match = row_field(r, "match")
            unmatched = row_field(r, "unmatched")
            flag = row_field(r, "flag")
            u = fnum(unmatched)
            if u is not None:
                max_unmatched = max(max_unmatched, u)
            seq_rows.append({
                "日期": target_date,
                "代码": code,
                "名称": name,
                "时间": fmt_time(row_field(r, "time")),
                "价格原始": int(round(price_raw)),
                "价格(元)": f"{price_raw / 1000.0:.3f}".rstrip("0").rstrip(".") if price_raw % 10 else f"{price_raw / 1000.0:.2f}",
                "匹配量": "" if match is None else match,
                "未匹配量": "" if unmatched is None else unmatched,
                "flag": "" if flag is None else flag,
            })
        first_price = (fnum(row_field(first, "price")) or 0.0) / 1000.0
        last_price = (fnum(row_field(last, "price")) or 0.0) / 1000.0
        summary_rows.append({
            "日期": target_date,
            "代码": code,
            "名称": name,
            "条数": len(records),
            "首时间": times[0] if times else "",
            "首价格(元)": f"{first_price:.2f}",
            "末时间": times[-1] if times else "",
            "末价格(元)": f"{last_price:.2f}",
            "末匹配量": "" if row_field(last, "match") is None else row_field(last, "match"),
            "末未匹配量": "" if row_field(last, "unmatched") is None else row_field(last, "unmatched"),
            "最大未匹配量": max_unmatched,
            "匹配价变化(元)": f"{last_price - first_price:+.3f}",
            "入池原因": reason,
        })
        collected += 1
        if idx <= 3 or idx % 50 == 0 or idx == total:
            print(f"[fetch] {idx}/{min(total, max_candidates)} {code} {name} 条数={len(records)} "
                  f"末价={last_price:.2f} 用时={time.time() - t0:.1f}s", flush=True)

    if dry_run:
        return [], [], []

    out_dir.mkdir(parents=True, exist_ok=True)
    seq_path = out_dir / "sequence.csv.gz"
    summary_path = out_dir / "summary.csv"
    cand_path = out_dir / "candidates.csv"

    with gzip.open(seq_path, "wt", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SEQUENCE_COLS)
        w.writeheader()
        w.writerows(seq_rows)
    with open(summary_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SUMMARY_COLS)
        w.writeheader()
        w.writerows(summary_rows)
    with open(cand_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CANDIDATE_COLS)
        w.writeheader()
        w.writerows(candidates[:max_candidates])

    print(f"[done] 成功 {collected} 只，失败 {len(failed)} 只，序列 {len(seq_rows)} 行，"
          f"耗时 {time.time() - t0:.1f}s；输出目录 {out_dir}", flush=True)
    if failed:
        print("[fail-list] " + "；".join(f"{c}({n}):{e[:40]}" for c, n, e in failed[:10]))
    return seq_rows, summary_rows, failed


def upload_hf(date_dir: Path, target_date: str, prefix: str, repo_id: str):
    if not HF_TOKEN:
        print("[warn] 未设置 HF_TOKEN，跳过上传")
        return False
    try:
        from huggingface_hub import HfApi, CommitOperationAdd
    except Exception as e:
        print(f"[warn] 未安装 huggingface_hub（{e}），跳过上传")
        return False

    files = ["sequence.csv.gz", "summary.csv", "candidates.csv"]
    api = HfApi(token=HF_TOKEN)
    pairs = []
    for fn in files:
        p = date_dir / fn
        if p.is_file():
            pairs.append((p, f"{prefix}/{target_date}/{fn}"))
    # 把仓库里的说明文档也同步一份到 HF auction_virtual/README.md，方便只拿到 HF 数据集的人阅读
    doc = Path("docs/竞价虚拟撮合数据说明.md")
    if doc.is_file():
        pairs.append((doc, f"{prefix}/README.md"))
    if not pairs:
        print("[warn] 没有可上传文件")
        return False

    # 优先一次 commit 上传当天全部文件
    try:
        ops = [CommitOperationAdd(path_in_repo=repo_path, path_or_fileobj=str(local))
               for local, repo_path in pairs]
        api.create_commit(repo_id=repo_id, repo_type="dataset", operations=ops,
                          commit_message=f"auction_virtual {target_date} ({len(ops)} files)")
        for local, repo_path in pairs:
            print(f"[hf] 已上传 {repo_path}（{local.stat().st_size / 1024:.1f} KB）")
        return True
    except Exception as e:
        print(f"[warn] 批量上传失败，改用逐文件上传: {type(e).__name__}: {e}")
        ok = True
        for local, repo_path in pairs:
            try:
                api.upload_file(path_or_fileobj=str(local), path_in_repo=repo_path,
                                repo_id=repo_id, repo_type="dataset",
                                commit_message=f"auction_virtual {target_date} {local.name}")
                print(f"[hf] 已上传 {repo_path}（{local.stat().st_size / 1024:.1f} KB）")
            except Exception as e2:
                ok = False
                print(f"[warn] 上传 {repo_path} 失败: {type(e2).__name__}: {e2}")
        return ok


def main():
    ap = argparse.ArgumentParser(description="A股集合竞价虚拟撮合采集")
    ap.add_argument("--data-root", default="data", help="HF 数据仓 clone 后的根目录（默认 data）")
    ap.add_argument("--date", default="", help="采集日期 YYYY-MM-DD（默认北京时间今天）")
    ap.add_argument("--out-root", default="auction_virtual_out", help="本地输出根目录")
    ap.add_argument("--today-auction", default="", help="可选：今日 09:25 竞价快照 CSV 路径（测试用）")
    ap.add_argument("--max-candidates", type=int, default=MAX_CANDIDATES_DEFAULT)
    ap.add_argument("--dry-run", action="store_true", help="只打印候选池，不连行情、不采集")
    ap.add_argument("--no-upload", action="store_true", help="只写本地，不传 HF")
    ap.add_argument("--upload", action="store_true", help="采集成功后上传 HF")
    ap.add_argument("--hf-repo", default=HF_REPO_DEFAULT)
    ap.add_argument("--prefix", default=PATH_PREFIX_DEFAULT)
    args = ap.parse_args()

    now = beijing_now()
    target_date = args.date or now.strftime("%Y-%m-%d")
    data_root = Path(args.data_root)
    if not data_root.is_dir():
        print(f"[error] 数据目录不存在: {data_root}")
        sys.exit(2)

    print(f"[start] 北京时间 {now.strftime('%Y-%m-%d %H:%M:%S')} date={target_date} "
          f"data_root={data_root} max_candidates={args.max_candidates} "
          f"hf_repo={args.hf_repo} token={'有' if HF_TOKEN else '无'}", flush=True)

    today_auction_path = Path(args.today_auction) if args.today_auction else None
    candidates, prev_close_day = build_candidates(data_root, target_date, today_auction_path, args.max_candidates)
    print(f"[info] 昨日收盘基准日: {prev_close_day or '无'}")

    if args.dry_run:
        collect(candidates, target_date, Path(args.out_root) / target_date,
                args.max_candidates, dry_run=True)
        return

    if not candidates:
        print("[warn] 候选池为空，退出")
        return

    out_date_dir = Path(args.out_root) / target_date
    seq_rows, summary_rows, failed = collect(candidates, target_date, out_date_dir,
                                             args.max_candidates, dry_run=False)
    if not seq_rows:
        print("[error] 没有采集到任何虚拟撮合数据")
        sys.exit(1)

    if args.upload and not args.no_upload:
        upload_hf(out_date_dir, target_date, args.prefix, args.hf_repo)
    else:
        print("[info] 未指定 --upload，已跳过 HF 上传")


if __name__ == "__main__":
    main()
