#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
竞价个股明细（首版 v1.0，2026-12-31 首轮调整后，CSV 分日文件）。

只使用 09:25 竞价快照 + 前一交易日收盘/涨跌停 + 前一交易日所属概念：
  - 竞价涨停：放最前面，按封单额降序；09:25 价格 == 涨停价（含 ST）
  - 竞价额 Top15：当日竞价成交额前 15
  - 大市值异动：总市值 >= 300 亿且 |竞价涨跌幅| >= 2%，按总市值降序
  - 昨日连板梯队：前一交易日涨停且连板数 >= 2；若昨日连板总数 > 10，仅保留 >= 3 板
  - 昨日核心池：前一交易日收盘成交额 Top15（拼接昨日收盘/涨幅/成交额/换手率列）
  - 昨日妖股池：前一交易日收盘涨幅 Top20（拼接昨日收盘/涨幅/成交额/换手率列）
已移除：竞价跌停、竞价强势、竞价极弱、突发放量分组；不做昨日涨停今日竞价名单、竞价大幅高低开、一字涨停独立分组。
仅额外输出汇总表：昨日涨停今日竞价均值 vs 竞价妖股溢价。

输入兼容：
  - CNB data 分支布局：<root>/data/auction、close、zhangdieting、concepts
  - GitHub/HF 克隆布局：<root>/data/raw（平铺行情文件）
输出：
  <out-dir>/YYYY-MM-DD.csv
  <out-dir>/../auction_detail_summary.csv（默认）
"""
from __future__ import annotations

import argparse
import csv
import glob
import math
import os
import re
import statistics
import sys
from collections import OrderedDict

EPS = 1e-6

GROUP_ORDER = [
    "竞价涨停",
    "竞价额Top15",
    "大市值异动",
    "昨日连板梯队",
    "昨日核心池",
    "昨日妖股池",
]

DETAIL_COLUMNS = [
    "日期", "分组", "分组排名", "代码", "名称", "竞价涨幅%", "竞价额亿",
    "竞价额环比%", "放量倍数", "总市值亿", "流通市值亿", "换手率%",
    "昨日连板数", "昨日收盘价", "昨日涨跌幅%", "昨日成交额亿", "昨日换手率%",
    "昨日涨停原因", "历史涨停原因", "所属概念", "所属行业",
    "是否ST", "竞价涨停", "竞价跌停", "封单额亿",
]

SUMMARY_COLUMNS = [
    "日期", "昨日涨停数", "昨日涨停匹配数", "昨日涨停今日竞价均值%",
    "昨日涨停今日竞价中位数%", "竞价妖股溢价%", "差值pct", "备注",
]


def to_float(v):
    if v is None:
        return None
    s = str(v).strip().replace(",", "")
    if not s or s.lower() in ("nan", "none", "null", "--"):
        return None
    try:
        return float(s)
    except Exception:
        return None


def to_int(v):
    x = to_float(v)
    return int(x) if x is not None and not math.isnan(x) else 0


def norm6(v):
    return re.sub(r"\D", "", str(v or "")).zfill(6)[-6:]


def read_csv(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def r2(v):
    return "" if v is None or (isinstance(v, float) and math.isnan(v)) else round(v + 0.0, 2)


def r1(v):
    return "" if v is None or (isinstance(v, float) and math.isnan(v)) else round(v + 0.0, 1)


def short_terms(text, max_terms=6, sep="+"):
    """历史涨停原因精简：拆词去重，只保留前 max_terms 个；太多不需要。"""
    s = str(text or "").strip()
    if not s:
        return ""
    parts = re.split(r"[+＋;；]", s)
    out = []
    for p in parts:
        p = p.strip()
        if p and p not in out:
            out.append(p)
        if len(out) >= max_terms:
            break
    return "+".join(out)


def short_concepts(text, max_terms=8):
    s = str(text or "").strip()
    if not s:
        return ""
    parts = [p.strip() for p in re.split(r"[;；]", s) if p.strip()]
    out = []
    for p in parts:
        if p not in out:
            out.append(p)
        if len(out) >= max_terms:
            break
    return ";".join(out)


def resolve_layout(root):
    root = os.path.abspath(root)
    bases = [root, os.path.join(root, "data")]
    for base in bases:
        if os.path.isdir(os.path.join(base, "auction")):
            return {
                "base": base,
                "auction": os.path.join(base, "auction"),
                "close": os.path.join(base, "close"),
                "zhang": os.path.join(base, "zhangdieting"),
                "concepts": os.path.join(base, "concepts"),
                "raw": None,
            }
        if os.path.isdir(os.path.join(base, "raw")):
            raw = os.path.join(base, "raw")
            return {
                "base": base,
                "auction": raw,
                "close": raw,
                "zhang": raw,
                "concepts": os.path.join(base, "concepts"),
                "raw": raw,
            }
    raise SystemExit("找不到 data/auction、data/close、data/raw 等行情目录: %s" % root)


def find_metadata(layout, root, override=None):
    cands = []
    if override:
        cands.append(override)
    cands += [
        os.path.join(layout["base"], "metadata", "所属概念.csv"),
        os.path.join(os.path.abspath(root), "metadata", "所属概念.csv"),
        os.path.join(os.path.abspath(root), "data", "metadata", "所属概念.csv"),
    ]
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


def find_sentiment(layout, root, override=None):
    cands = []
    if override:
        cands.append(override)
    cands += [
        os.path.join(os.path.abspath(root), "analysis_results", "market_daily", "daily_sentiment_trend.csv"),
        os.path.join(layout["base"], "analysis_results", "market_daily", "daily_sentiment_trend.csv"),
        os.path.join(os.path.abspath(root), "data", "analysis_results", "market_daily", "daily_sentiment_trend.csv"),
    ]
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


def auction_path(layout, date):
    return os.path.join(layout["auction"], "%s_竞价行情.csv" % date)


def close_path(layout, date):
    return os.path.join(layout["close"], "%s_收盘行情.csv" % date)


def zhang_path(layout, date):
    return os.path.join(layout["zhang"], "%s_收盘涨跌停.csv" % date)


def list_auction_dates(layout):
    dates = []
    for p in glob.glob(os.path.join(layout["auction"], "*_竞价行情.csv")):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", os.path.basename(p))
        if m:
            dates.append(m.group(1))
    return sorted(set(dates))


def load_concepts_for(layout, date, cache):
    """取 date 之前最近一份每日概念快照（09:25 不能用 T 日收盘后概念）。"""
    if date in cache:
        return cache[date]
    if not os.path.isdir(layout["concepts"]):
        cache[date] = {}
        return cache[date]
    files = []
    for p in glob.glob(os.path.join(layout["concepts"], "*_所属概念.csv")):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", os.path.basename(p))
        if m and m.group(1) < date:
            files.append((m.group(1), p))
    if not files:
        cache[date] = {}
        return cache[date]
    files.sort()
    path = files[-1][1]
    mp = {}
    for r in read_csv(path):
        c = norm6(r.get("code") or r.get("股票代码"))
        if not c:
            continue
        mp[c] = {
            "concepts": str(r.get("所属概念") or "").strip(),
            "industry": str(r.get("所属同花顺行业") or r.get("所属行业") or "").strip(),
        }
    cache[date] = mp
    return mp


def load_metadata_map(metadata_path):
    mp = {}
    for r in read_csv(metadata_path):
        c = norm6(r.get("股票代码") or r.get("code"))
        if not c:
            continue
        mp[c] = {
            "name": str(r.get("股票简称") or "").strip(),
            "concepts": str(r.get("所属概念") or "").strip(),
            "history_reason": str(r.get("历史涨停原因类别") or "").strip(),
            "industry": str(r.get("所属行业") or "").strip(),
        }
    return mp


def load_sentiment_map(sentiment_path):
    mp = {}
    for r in read_csv(sentiment_path):
        d = str(r.get("日期") or "").strip()
        if d:
            mp[d] = r
    return mp


def load_prev_limit_map(layout, prev_date):
    mp = {}
    for r in read_csv(zhang_path(layout, prev_date)):
        c = norm6(r.get("code") or r.get("股票代码"))
        if not c:
            continue
        mp[c] = {
            "name": str(r.get("股票简称") or "").strip(),
            "kind": str(r.get("涨跌停") or "").strip(),
            "board": to_int(r.get("连续涨停天数")),
            "down_days": to_int(r.get("连续跌停天数")),
            "reason": str(r.get("涨停原因类别") or "").strip(),
            "down_reason": str(r.get("跌停原因类型") or "").strip(),
        }
    return mp


def load_close_map(layout, date):
    mp = {}
    for r in read_csv(close_path(layout, date)):
        c = norm6(r.get("code"))
        if not c:
            continue
        mp[c] = {
            "price": to_float(r.get("now")),
            "prev_close": to_float(r.get("close")),
            "open": to_float(r.get("open")),
            "high": to_float(r.get("high")),
            "low": to_float(r.get("low")),
            "chg": to_float(r.get("涨跌(%)")),
            "amount": to_float(r.get("成交额(万)")),
            "turnover": to_float(r.get("turnover")),
            "limit_up": to_float(r.get("涨停价")),
            "limit_down": to_float(r.get("跌停价")),
            "name": str(r.get("name") or "").strip(),
        }
    return mp


def load_auction_map(layout, date):
    mp = {}
    for r in read_csv(auction_path(layout, date)):
        c = norm6(r.get("code"))
        if not c:
            continue
        mp[c] = r
    return mp


def calc_ratio(today_amt, prev_amt):
    """与 analyzer_tags 一致：昨日竞价额不足 99 万按 99 万保底。"""
    if today_amt is None:
        return None
    base = prev_amt if (prev_amt is not None and prev_amt >= 1e6) else 9.9e5
    return today_amt / base if base > 0 else None


def auction_structure_tag(chg, days, prev_zt, prev_close_row, ratio, amt_now):
    """复刻 modules/analyzer_tags.py 的竞价标签优先级，仅用来判定突发放量。"""
    if chg is not None and chg >= 33:
        return "新股上市"
    if prev_zt and prev_zt.get("kind") == "跌停":
        return "昨日跌停"
    if days >= 2:
        return "连板"
    if days == 1:
        return "昨日首板"
    if prev_close_row:
        yh = prev_close_row.get("high")
        yl = prev_close_row.get("low")
        yp = prev_close_row.get("price")
        ylim = prev_close_row.get("limit_up")
        ypct = prev_close_row.get("chg")
        if yh is not None and yp is not None and ylim is not None and ylim > 0 and yh >= ylim - EPS and yp < ylim - EPS:
            return "炸板"
        if ypct is not None and ypct >= 5:
            return "昨日大涨"
        if ypct is not None and ypct <= -5:
            return "昨日大跌"
    if ratio is not None and ratio >= 3.0 and amt_now is not None and amt_now >= 1e6:
        return "突发放量"
    if ratio is not None and ratio >= 2.0 and amt_now is not None and amt_now >= 1e6:
        return "一般放量"
    return "--"


def build_rows_for_date(layout, date, prev_date, metadata, sentiment_map, concept_cache):
    today_raw = read_csv(auction_path(layout, date))
    if not today_raw:
        return [], {}, []
    prev_auction = load_auction_map(layout, prev_date)
    prev_close = load_close_map(layout, prev_date)
    prev_limit = load_prev_limit_map(layout, prev_date)
    concepts = load_concepts_for(layout, date, concept_cache)

    today = []
    for r in today_raw:
        c = norm6(r.get("code"))
        if not c:
            continue
        name = str(r.get("name") or "").strip()
        if not name:
            name = (metadata.get(c) or {}).get("name", "")
        meta = metadata.get(c) or {}
        if meta.get("name"):
            name = meta["name"]
        price = to_float(r.get("now"))
        prev_close_raw = to_float(r.get("close"))
        open_p = to_float(r.get("open"))
        if open_p is None or open_p <= 0:
            open_p = price
        chg = to_float(r.get("涨跌(%)"))
        if chg is None and price and prev_close_raw:
            chg = (price / prev_close_raw - 1.0) * 100.0
        amt_yuan = to_float(r.get("成交额(万)"))
        amt_yuan = amt_yuan if amt_yuan is not None else 0.0
        lu = to_float(r.get("涨停价"))
        ld = to_float(r.get("跌停价"))
        is_st = "ST" in name.upper()
        is_lu = bool(price and price > 0 and lu and lu > 0 and abs(price - lu) < 0.001)
        is_ld = bool(price and price > 0 and ld and ld > 0 and abs(price - ld) < 0.01)
        prev_amt = None
        pr = prev_auction.get(c)
        if pr:
            prev_amt = to_float(pr.get("成交额(万)"))
        ratio = calc_ratio(amt_yuan, prev_amt)
        amt_chg_pct = None
        if prev_amt is not None and prev_amt > 0:
            amt_chg_pct = (amt_yuan / prev_amt - 1.0) * 100.0
        pcr = prev_close.get(c) or {}
        pzt = prev_limit.get(c)
        days = pzt["board"] if pzt and pzt.get("kind") == "涨停" else 0
        tag = auction_structure_tag(chg, days, pzt, prev_close.get(c), ratio, amt_yuan)
        conc = (concepts.get(c) or {}).get("concepts") or meta.get("concepts", "")
        ind = (concepts.get(c) or {}).get("industry") or meta.get("industry", "")
        seal_yi = None
        bid1 = to_float(r.get("bid1"))
        bid1_vol = to_float(r.get("bid1_volume"))
        if is_lu and lu and bid1 is not None and bid1 >= lu - EPS and bid1_vol:
            seal_yi = bid1_vol * lu / 1e8
        row = {
            "code": c,
            "raw_code": str(r.get("code") or ""),
            "name": name,
            "price": price,
            "prev_close": prev_close_raw,
            "prev_price": pcr.get("price") if pcr.get("price") is not None else prev_close_raw,
            "prev_chg": pcr.get("chg"),
            "prev_amount_yi": (pcr.get("amount") / 1e8) if pcr.get("amount") is not None else None,
            "prev_turnover": pcr.get("turnover"),
            "open": open_p,
            "chg": chg if chg is not None else 0.0,
            "amt_yuan": amt_yuan,
            "amt_yi": amt_yuan / 1e8,
            "amt_chg_pct": amt_chg_pct,
            "ratio": ratio,
            "total_mv": to_float(r.get("总市值")),
            "float_mv": to_float(r.get("流通市值")),
            "turnover": to_float(r.get("turnover")),
            "is_st": is_st,
            "is_lu": is_lu,
            "is_ld": is_ld,
            "limit_up": lu,
            "limit_down": ld,
            "seal_yi": seal_yi,
            "days": days,
            "prev_zt_reason": (pzt or {}).get("reason", ""),
            "history_reason": short_terms(meta.get("history_reason", ""), 6),
            "concepts": short_concepts(conc, 8),
            "industry": ind,
            "tag": tag,
        }
        today.append(row)

    # 排序备用
    by_code = {x["code"]: x for x in today}
    groups = OrderedDict((g, []) for g in GROUP_ORDER)

    def add_group(name, rows, sort_key=None, reverse=True, limit=None):
        arr = list(rows)
        if sort_key:
            arr.sort(key=sort_key, reverse=reverse)
        if limit:
            arr = arr[:limit]
        groups[name] = arr

    # 1. 竞价涨停：放最前面，按封单额降序（无封单的排最后）
    add_group("竞价涨停", [x for x in today if x["is_lu"]],
              sort_key=lambda x: (x["seal_yi"] if x["seal_yi"] is not None else -1, x["amt_yuan"]), reverse=True)

    # 2. 竞价额 Top15（与总表前15占比同口径：全市场按竞价额排序）
    add_group("竞价额Top15", today, sort_key=lambda x: x["amt_yuan"], reverse=True, limit=15)

    # 3. 大市值异动：300亿以上，|竞价涨跌幅|>=2%，按总市值降序
    bigcap = [x for x in today if (x["total_mv"] is not None and x["total_mv"] >= 300) and abs(x["chg"]) >= 2.0]
    add_group("大市值异动", bigcap, sort_key=lambda x: (x["total_mv"] or 0, x["amt_yuan"]), reverse=True)

    # 4. 昨日连板梯队：昨日连板 >10 只则只显示 3 板及以上；否则 2 板及以上
    base_ladder = [x for x in today if x["days"] >= 2]
    ladder_rule = "2板及以上"
    if len(base_ladder) > 10:
        ladder_rule = "3板及以上"
        ladder = [x for x in base_ladder if x["days"] >= 3]
    else:
        ladder = base_ladder
    add_group("昨日连板梯队", ladder, sort_key=lambda x: (x["days"], x["chg"], x["amt_yuan"]), reverse=True)

    # 5/6. 昨日核心池 / 昨日妖股池（从前一交易日收盘行情取，页面拼接昨日列）
    prev_close_rows = []
    for c, cr in prev_close.items():
        if cr.get("price") is None:
            continue
        prev_close_rows.append({
            "code": c, "name": cr.get("name", ""), "price": cr.get("price"),
            "chg": cr.get("chg") if cr.get("chg") is not None else 0.0,
            "amount": cr.get("amount") or 0.0,
        })
    core_rows = []
    for pr in sorted(prev_close_rows, key=lambda x: x["amount"], reverse=True)[:15]:
        x = by_code.get(pr["code"])
        if x:
            core_rows.append(x)
    add_group("昨日核心池", core_rows)
    yaogu_rows = []
    for pr in sorted(prev_close_rows, key=lambda x: x["chg"], reverse=True)[:20]:
        x = by_code.get(pr["code"])
        if x:
            yaogu_rows.append(x)
    add_group("昨日妖股池", yaogu_rows)

    # ---- 明细输出行 ----
    out_rows = []
    for g in GROUP_ORDER:
        arr = groups.get(g, [])
        for idx, x in enumerate(arr, 1):
            out_rows.append({
                "日期": date,
                "分组": g,
                "分组排名": idx,
                "代码": x["code"],
                "名称": x["name"],
                "竞价涨幅%": r2(x["chg"]),
                "竞价额亿": r2(x["amt_yi"]),
                "竞价额环比%": r1(x["amt_chg_pct"]),
                "放量倍数": r2(x["ratio"]),
                "总市值亿": r2(x["total_mv"]),
                "流通市值亿": r2(x["float_mv"]),
                "换手率%": r2(x["turnover"]),
                "昨日连板数": x["days"] if x["days"] > 0 else "",
                "昨日收盘价": r2(x["prev_price"]),
                "昨日涨跌幅%": r2(x["prev_chg"]),
                "昨日成交额亿": r2(x["prev_amount_yi"]),
                "昨日换手率%": r2(x["prev_turnover"]),
                "昨日涨停原因": x["prev_zt_reason"],
                "历史涨停原因": x["history_reason"],
                "所属概念": x["concepts"],
                "所属行业": x["industry"],
                "是否ST": "是" if x["is_st"] else "",
                "竞价涨停": "是" if x["is_lu"] else "",
                "竞价跌停": "是" if x["is_ld"] else "",
                "封单额亿": r2(x["seal_yi"]) if x["seal_yi"] is not None else "",
            })

    # ---- 汇总：昨日涨停今日竞价均值 vs 竞价妖股溢价 ----
    prev_zt_list = [x for c, x in prev_limit.items() if x.get("kind") == "涨停"]
    prem = []
    for c, x in prev_limit.items():
        if x.get("kind") != "涨停":
            continue
        ar = next((t for t in today if t["code"] == c), None)
        if not ar:
            continue
        ref = (prev_close.get(c) or {}).get("price")
        op = ar.get("open")
        if ref is None or ref <= 0 or op is None or op <= 0 or ar.get("amt_yuan", 0) <= 0:
            continue
        prem.append((op / ref - 1.0) * 100.0)
    zt_cnt = len(prev_zt_list)
    zt_mean = statistics.mean(prem) if prem else None
    zt_med = statistics.median(prem) if prem else None
    sr = sentiment_map.get(date) or {}
    yaogu = to_float(sr.get("竞价_妖股溢价"))
    if yaogu is None:
        # 兜底自己按昨日涨幅 Top20 算
        vals = []
        for pr in sorted(prev_close_rows, key=lambda x: x["chg"], reverse=True)[:20]:
            ar = by_code.get(pr["code"])
            if not ar:
                continue
            ref = pr.get("price")
            op = ar.get("open")
            if ref and ref > 0 and op and op > 0 and ar.get("amt_yuan", 0) > 0:
                vals.append((op / ref - 1.0) * 100.0)
        yaogu = statistics.mean(vals) if vals else None
    diff = (zt_mean - yaogu) if (zt_mean is not None and yaogu is not None) else None
    summary = {
        "日期": date,
        "昨日涨停数": zt_cnt,
        "昨日涨停匹配数": len(prem),
        "昨日涨停今日竞价均值%": r2(zt_mean),
        "昨日涨停今日竞价中位数%": r2(zt_med),
        "竞价妖股溢价%": r2(yaogu),
        "差值pct": r2(diff),
        "备注": ("连板梯队：" + ladder_rule + "，昨日连板 %d 只，展示 %d 只" % (len(base_ladder), len(ladder))),
    }
    return out_rows, summary, groups


def write_detail(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=DETAIL_COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def read_summary(path):
    mp = {}
    for r in read_csv(path):
        d = str(r.get("日期") or "").strip()
        if d:
            mp[d] = r
    return mp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", default=".", help="包含 data/auction/... 或 data/raw/... 的目录")
    ap.add_argument("--out-dir", default="docs/auction_detail")
    ap.add_argument("--summary", default="", help="默认 <out-dir>/../auction_detail_summary.csv")
    ap.add_argument("--dates", default="latest", help="latest | all | 逗号分隔日期")
    ap.add_argument("--last", type=int, default=0, help="与 --dates all 配合：只生成最近 N 个交易日")
    ap.add_argument("--metadata", default="", help="metadata/所属概念.csv 路径")
    ap.add_argument("--sentiment", default="", help="daily_sentiment_trend.csv 路径")
    ap.add_argument("--no-summary", action="store_true")
    args = ap.parse_args()

    layout = resolve_layout(args.data_root)
    all_dates = list_auction_dates(layout)
    if not all_dates:
        raise SystemExit("没有找到 *_竞价行情.csv: %s" % layout["auction"])

    if args.dates == "latest":
        dates = [all_dates[-1]]
    elif args.dates == "all":
        dates = all_dates
    else:
        dates = [x.strip() for x in args.dates.split(",") if x.strip()]
    if args.last and args.last > 0:
        dates = dates[-args.last:]

    metadata_path = find_metadata(layout, args.data_root, args.metadata)
    metadata = load_metadata_map(metadata_path) if metadata_path else {}
    sentiment_path = find_sentiment(layout, args.data_root, args.sentiment)
    sentiment_map = load_sentiment_map(sentiment_path) if sentiment_path else {}
    print("[auction_detail] layout=%s metadata=%s sentiment=%s" % (layout["base"], metadata_path or "--", sentiment_path or "--"))

    summary_path = args.summary or os.path.join(os.path.dirname(os.path.abspath(args.out_dir)), "auction_detail_summary.csv")
    summary_map = read_summary(summary_path)
    concept_cache = {}
    done = 0
    for d in dates:
        if d not in all_dates:
            print("[auction_detail] skip %s: no auction file" % d)
            continue
        idx = all_dates.index(d)
        if idx == 0:
            print("[auction_detail] skip %s: no previous auction date" % d)
            continue
        prev = all_dates[idx - 1]
        if not os.path.exists(zhang_path(layout, prev)) or not os.path.exists(close_path(layout, prev)):
            print("[auction_detail] skip %s: missing prev close/zhangdieting %s" % (d, prev))
            continue
        rows, summary, groups = build_rows_for_date(layout, d, prev, metadata, sentiment_map, concept_cache)
        out = os.path.join(args.out_dir, "%s.csv" % d)
        write_detail(out, rows)
        summary_map[d] = summary
        counts = " ".join("%s=%d" % (g, len(groups.get(g, []))) for g in GROUP_ORDER)
        print("[auction_detail] %s rows=%d | %s | zt_prev_mean=%s yaogu=%s diff=%s" % (
            d, len(rows), counts,
            summary["昨日涨停今日竞价均值%"], summary["竞价妖股溢价%"], summary["差值pct"]))
        done += 1

    if not args.no_summary:
        os.makedirs(os.path.dirname(summary_path), exist_ok=True)
        with open(summary_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=SUMMARY_COLUMNS)
            w.writeheader()
            for d in sorted(summary_map):
                w.writerow({k: summary_map[d].get(k, "") for k in SUMMARY_COLUMNS})
        print("[auction_detail] summary -> %s (%d dates)" % (summary_path, len(summary_map)))
    print("[auction_detail] done %d date(s)" % done)


if __name__ == "__main__":
    main()
