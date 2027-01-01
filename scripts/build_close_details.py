#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
收盘个股明细（首版 v1，2027-01-01）。

只使用收盘行情快照 + 当日/前一交易日收盘涨跌停 + 竞价行情 + 元数据：
  - 连板晋级：今日连续涨停 >= 3 板（不做 1进2）
  - 二连板：今日连续涨停 == 2 板（今日连板的独立模块）
  - 断板：昨日连板 >= 2 板且今日未涨停；炸板/核按钮只作为“断板形态”描述，不单独设组
  - 大市值异动：总市值 >= 300 亿且 |收盘涨幅| >= 7%，按总市值降序
  - 大市值涨停 / 大市值跌停：总市值 >= 300 亿且收盘涨停/跌停
  - 换手Top10：换手率前 10
  - 成交额Top15：成交额前 15

“核按钮”按秒跌停口径：今日跌停且首次跌停时间落在 09:30:00~09:35:00；
首次跌停时间 = 09:25:00 记为“竞价跌停”。注意：收盘涨跌停文件里的
首次跌停时间目前仅 2026-12-22 起完整，更早日期无法判定秒跌停，只按跌停展示。

输入兼容：
  - CNB/国内仓布局：<root>/close、zhangdieting、auction、metadata
  - GitHub/HF 平铺布局：<root>/raw 或 <root>/data/raw
输出：
  <out-dir>/YYYY-MM-DD.csv
  <out-dir>/../close_detail_summary.csv（默认）
"""
from __future__ import annotations

import argparse
import csv
import glob
import math
import os
import re
import sys
from collections import OrderedDict

EPS = 0.005
BIG_MV_MIN = 300.0
BIG_CHG_TH = 7.0
FAST_LIMIT_DOWN_END = "09:35:00"

GROUP_ORDER = [
    "连板晋级",
    "二连板",
    "断板",
    "大市值异动",
    "大市值涨停",
    "大市值跌停",
    "换手Top10",
    "成交额Top15",
]

DETAIL_COLUMNS = [
    "日期", "分组", "分组排名", "代码", "名称",
    "收盘涨幅%", "竞价涨幅%", "今日连板数", "昨日连板数",
    "走势", "断板形态", "振幅%", "放量倍数",
    "成交额亿", "换手率%", "总市值亿", "流通市值亿", "封单额亿",
    "涨停原因", "所属行业", "是否ST", "收盘涨停", "收盘跌停",
]

SUMMARY_COLUMNS = [
    "日期", "昨日连板数", "连板晋级数", "二连板数", "断板数",
    "断板炸板数", "断板核按钮数", "大市值异动数",
    "大市值上涨异动数", "大市值下跌异动数",
    "大市值涨停数", "大市值跌停数", "备注",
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


def short_terms(text, max_terms=6):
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


def resolve_layout(root):
    root = os.path.abspath(root)
    for base in (root, os.path.join(root, "data")):
        close_dir = os.path.join(base, "close")
        zhang_dir = os.path.join(base, "zhangdieting")
        if os.path.isdir(close_dir) and os.path.isdir(zhang_dir):
            auction_dir = os.path.join(base, "auction")
            return {
                "base": base,
                "close": close_dir,
                "zhang": zhang_dir,
                "auction": auction_dir if os.path.isdir(auction_dir) else None,
                "flat": False,
            }
        raw_dir = os.path.join(base, "raw")
        if os.path.isdir(raw_dir):
            return {
                "base": base,
                "close": raw_dir,
                "zhang": raw_dir,
                "auction": raw_dir,
                "flat": True,
            }
    raise SystemExit("找不到 data/close + zhangdieting、或 data/raw 目录: %s" % root)


def find_metadata(root, override=None):
    cands = []
    if override:
        cands.append(override)
    root_abs = os.path.abspath(root)
    cands += [
        os.path.join(root_abs, "metadata", "所属概念.csv"),
        os.path.join(root_abs, "data", "metadata", "所属概念.csv"),
    ]
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


def close_path(layout, date):
    return os.path.join(layout["close"], "%s_收盘行情.csv" % date)


def zhang_path(layout, date):
    return os.path.join(layout["zhang"], "%s_收盘涨跌停.csv" % date)


def auction_path(layout, date):
    if not layout.get("auction"):
        return None
    return os.path.join(layout["auction"], "%s_竞价行情.csv" % date)


def list_dates_in(directory, suffix):
    out = []
    for p in glob.glob(os.path.join(directory, "*" + suffix)):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", os.path.basename(p))
        if m:
            out.append(m.group(1))
    return sorted(set(out))


def load_metadata_map(path):
    mp = {}
    for r in read_csv(path):
        c = norm6(r.get("股票代码") or r.get("code"))
        if not c:
            continue
        mp[c] = {
            "name": str(r.get("股票简称") or "").strip(),
            "history_reason": str(r.get("历史涨停原因类别") or "").strip(),
            "industry": str(r.get("所属行业") or "").strip(),
        }
    return mp


def load_close_map(layout, date):
    """统一新旧两种收盘行情字段，输出单位：市值=亿元、成交额=元。"""
    mp = {}
    for r in read_csv(close_path(layout, date)):
        old = ("now" not in r) and ("价格" in r or "股票代码" in r)
        if old:
            c = norm6(r.get("股票代码") or r.get("code"))
            price = to_float(r.get("价格"))
            prev_close = to_float(r.get("昨收盘"))
            open_p = to_float(r.get("开盘价"))
            high = to_float(r.get("最高价"))
            low = to_float(r.get("最低价"))
            chg = to_float(r.get("涨跌幅"))
            amount = to_float(r.get("金额"))
            turnover = to_float(r.get("换手率"))
            total_mv = to_float(r.get("总市值"))
            float_mv = to_float(r.get("流通市值"))
            lu = to_float(r.get("涨停价"))
            ld = to_float(r.get("跌停价"))
            bid1 = to_float(r.get("买一价"))
            bid1_vol = to_float(r.get("买一量"))
            ask1 = to_float(r.get("卖一价"))
            ask1_vol = to_float(r.get("卖一量"))
            name = str(r.get("股票简称") or "").strip()
        else:
            c = norm6(r.get("code") or r.get("股票代码"))
            price = to_float(r.get("now"))
            prev_close = to_float(r.get("close"))
            open_p = to_float(r.get("open"))
            high = to_float(r.get("high"))
            low = to_float(r.get("low"))
            chg = to_float(r.get("涨跌(%)"))
            amount = to_float(r.get("成交额(万)"))  # 实际为元
            turnover = to_float(r.get("turnover"))
            total_mv = to_float(r.get("总市值"))
            float_mv = to_float(r.get("流通市值"))
            lu = to_float(r.get("涨停价"))
            ld = to_float(r.get("跌停价"))
            bid1 = to_float(r.get("bid1"))
            bid1_vol = to_float(r.get("bid1_volume"))
            ask1 = to_float(r.get("ask1"))
            ask1_vol = to_float(r.get("ask1_volume"))
            name = str(r.get("name") or "").strip()
        if not c:
            continue
        if chg is None and price and prev_close and prev_close > 0:
            chg = (price / prev_close - 1.0) * 100.0
        amp = to_float(r.get("振幅"))
        if high is not None and low is not None and prev_close and prev_close > 0:
            amp = (high - low) / prev_close * 100.0
        mp[c] = {
            "name": name, "price": price, "prev_close": prev_close,
            "open": open_p, "high": high, "low": low, "chg": chg,
            "amount": amount, "turnover": turnover, "amplitude": amp,
            "total_mv": total_mv, "float_mv": float_mv,
            "limit_up": lu, "limit_down": ld,
            "bid1": bid1, "bid1_vol": bid1_vol,
            "ask1": ask1, "ask1_vol": ask1_vol,
        }
    return mp


def load_zhang_map(layout, date):
    mp = {}
    for r in read_csv(zhang_path(layout, date)):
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
            "first_up_time": str(r.get("首次涨停时间") or "").strip(),
            "final_up_time": str(r.get("最终涨停时间") or "").strip(),
            "first_down_time": str(r.get("首次跌停时间") or "").strip(),
            "final_down_time": str(r.get("最终跌停时间") or "").strip(),
        }
    return mp


def load_auction_map(layout, date):
    p = auction_path(layout, date)
    mp = {}
    for r in read_csv(p):
        old = ("now" not in r) and ("价格" in r or "股票代码" in r)
        if old:
            c = norm6(r.get("股票代码") or r.get("code"))
            price = to_float(r.get("价格"))
        else:
            c = norm6(r.get("code") or r.get("股票代码"))
            price = to_float(r.get("now"))
        if c:
            mp[c] = {"price": price}
    return mp


def find_prev_date(dates, date):
    prev = None
    for d in dates:
        if d >= date:
            break
        prev = d
    return prev


def build_rows_for_date(layout, date, prev_date, metadata):
    today_close = load_close_map(layout, date)
    if not today_close:
        return [], {}, {}
    today_zhang = load_zhang_map(layout, date)
    prev_zhang = load_zhang_map(layout, prev_date) if prev_date else {}
    prev_close = load_close_map(layout, prev_date) if prev_date and os.path.exists(close_path(layout, prev_date)) else {}
    today_auction = load_auction_map(layout, date)

    rows = []
    for c, x in today_close.items():
        price = x.get("price")
        prev_close_p = x.get("prev_close")
        chg = x.get("chg")
        if price is None or (price <= 0):
            continue
        if chg is None:
            continue
        meta = metadata.get(c) or {}
        name = meta.get("name") or x.get("name") or (today_zhang.get(c) or {}).get("name") or (prev_zhang.get(c) or {}).get("name") or ""
        if not name:
            continue
        if meta.get("name"):
            name = meta["name"]
        lu, ld = x.get("limit_up"), x.get("limit_down")
        is_lu = bool(lu and lu > 0 and abs(price - lu) < EPS)
        is_ld = bool(ld and ld > 0 and abs(price - ld) < EPS)
        is_st = "ST" in name.upper()

        tz = today_zhang.get(c) or {}
        pz = prev_zhang.get(c) or {}
        prev_board = pz.get("board", 0) if pz.get("kind") == "涨停" else 0
        if tz.get("kind") == "涨停":
            today_board = tz.get("board") or (prev_board + 1 if prev_board > 0 else 1)
        elif is_lu:
            today_board = prev_board + 1 if prev_board > 0 else 1
        else:
            today_board = 0

        reason_today = tz.get("reason", "") if tz.get("kind") == "涨停" else ""
        reason_yest = pz.get("reason", "") if pz.get("kind") == "涨停" else ""
        history_reason = short_terms(meta.get("history_reason", ""), 6)
        # 合并原因：今日涨停用今日原因；断板用昨日原因；其余用历史涨停原因
        reason = reason_today or reason_yest or history_reason

        open_p = x.get("open")
        open_chg = (open_p / prev_close_p - 1.0) * 100.0 if (open_p and prev_close_p and prev_close_p > 0 and open_p > 0) else None
        au = today_auction.get(c) or {}
        au_price = au.get("price")
        auction_chg = (au_price / prev_close_p - 1.0) * 100.0 if (au_price and prev_close_p and prev_close_p > 0 and au_price > 0) else None

        amount = x.get("amount") or 0.0
        prev_amt = (prev_close.get(c) or {}).get("amount")
        ratio = amount / prev_amt if (prev_amt and prev_amt > 0 and amount >= 0) else None
        amount_yi = amount / 1e8 if amount is not None else None
        high, low = x.get("high"), x.get("low")
        peak_chg = (high / prev_close_p - 1.0) * 100.0 if (high and prev_close_p and prev_close_p > 0) else None
        amplitude = x.get("amplitude")
        if amplitude is None and high is not None and low is not None and prev_close_p and prev_close_p > 0:
            amplitude = (high - low) / prev_close_p * 100.0

        seal_yi = None
        if is_lu and lu and x.get("bid1") is not None and x.get("bid1_vol") and abs(x["bid1"] - lu) < 0.01:
            seal_yi = x["bid1_vol"] * lu / 1e8
        elif is_ld and ld and x.get("ask1") is not None and x.get("ask1_vol") and abs(x["ask1"] - ld) < 0.01:
            seal_yi = x["ask1_vol"] * ld / 1e8

        # 连板走势（首版规则，后续可按讨论调整；仅今日连板 >=2 记录）
        pattern = ""
        if is_lu and today_board >= 2:
            first_up = tz.get("first_up_time", "")
            if open_p and low is not None and lu and abs(open_p - lu) < EPS and abs(low - lu) < EPS:
                pattern = "一字"
            elif open_p and lu and abs(open_p - lu) < EPS:
                pattern = "竞价涨停"
            elif open_chg is not None and open_chg >= 3.0 and first_up and first_up <= "10:00:00":
                pattern = "加速"
            elif open_chg is not None and open_chg < 0:
                pattern = "分歧转一致"
            else:
                pattern = "普通涨停"

        # 断板形态：只给昨日连板且今日未涨停的股票打标
        duanban_pattern = ""
        if (not is_lu) and prev_board >= 2:
            first_down = tz.get("first_down_time", "")
            if high is not None and lu and high >= lu - EPS:
                duanban_pattern = "炸板"
            elif is_ld:
                if first_down:
                    if first_down <= FAST_LIMIT_DOWN_END:
                        duanban_pattern = "竞价跌停" if first_down <= "09:25:30" else "核按钮"
                    else:
                        duanban_pattern = "跌停"
                else:
                    duanban_pattern = "跌停"
            elif chg <= -7.0:
                duanban_pattern = "大面"
            elif peak_chg is not None and peak_chg >= 5.0 and chg < 0:
                duanban_pattern = "冲高回落"
            elif chg > 0:
                duanban_pattern = "红盘断板"
            else:
                duanban_pattern = "断板"

        ind = meta.get("industry", "")
        rows.append({
            "code": c, "name": name, "price": price, "prev_close": prev_close_p,
            "chg": chg, "auction_chg": auction_chg, "open_chg": open_chg,
            "amount": amount, "amount_yi": amount_yi, "ratio": ratio,
            "turnover": x.get("turnover"), "amplitude": amplitude,
            "total_mv": x.get("total_mv"), "float_mv": x.get("float_mv"),
            "seal_yi": seal_yi, "industry": ind,
            "today_board": today_board, "prev_board": prev_board,
            "is_lu": is_lu, "is_ld": is_ld, "is_st": is_st,
            "pattern": pattern, "duanban_pattern": duanban_pattern,
            "reason": reason, "reason_today": reason_today,
            "reason_yest": reason_yest, "history_reason": history_reason,
            "first_up_time": tz.get("first_up_time", ""),
            "first_down_time": tz.get("first_down_time", ""),
        })

    groups = OrderedDict((g, []) for g in GROUP_ORDER)
    lianban_high = [x for x in rows if x["is_lu"] and x["today_board"] >= 3]
    lianban_two = [x for x in rows if x["is_lu"] and x["today_board"] == 2]
    # 停牌股（无成交、开盘价为 0）不计入断板，避免把无法交易的昨日连板算成断板
    duanban = [x for x in rows if (not x["is_lu"]) and x["prev_board"] >= 2 and not ((x["amount"] or 0) <= 0 and (x.get("open") in (None, 0)))]
    bigcap = [x for x in rows if x["total_mv"] is not None and x["total_mv"] >= BIG_MV_MIN]
    big_abn = [x for x in bigcap if x["chg"] is not None and abs(x["chg"]) >= BIG_CHG_TH]
    big_lu = [x for x in bigcap if x["is_lu"]]
    big_ld = [x for x in bigcap if x["is_ld"]]

    groups["连板晋级"] = sorted(lianban_high, key=lambda x: (x["today_board"], x["seal_yi"] if x["seal_yi"] is not None else -1, x["chg"] or 0), reverse=True)
    groups["二连板"] = sorted(lianban_two, key=lambda x: (x["seal_yi"] if x["seal_yi"] is not None else -1, x["amount"] or 0, x["chg"] or 0), reverse=True)
    groups["断板"] = sorted(duanban, key=lambda x: (x["prev_board"], x["chg"] or 0), reverse=True)
    groups["大市值异动"] = sorted(big_abn, key=lambda x: ((x["total_mv"] or 0), (x["amount"] or 0)), reverse=True)
    groups["大市值涨停"] = sorted(big_lu, key=lambda x: ((x["total_mv"] or 0), (x["seal_yi"] if x["seal_yi"] is not None else -1)), reverse=True)
    groups["大市值跌停"] = sorted(big_ld, key=lambda x: ((x["total_mv"] or 0), (x["seal_yi"] if x["seal_yi"] is not None else -1)), reverse=True)
    groups["换手Top10"] = sorted([x for x in rows if x["turnover"] is not None and x["turnover"] > 0], key=lambda x: x["turnover"], reverse=True)[:10]
    groups["成交额Top15"] = sorted([x for x in rows if x["amount"] is not None], key=lambda x: x["amount"], reverse=True)[:15]

    out_rows = []
    for g in GROUP_ORDER:
        arr = groups.get(g, [])
        for idx, x in enumerate(arr, 1):
            out_rows.append({
                "日期": date, "分组": g, "分组排名": idx, "代码": x["code"], "名称": x["name"],
                "收盘涨幅%": r2(x["chg"]),
                "竞价涨幅%": r2(x["auction_chg"]) if x["auction_chg"] is not None else "",
                "今日连板数": x["today_board"] if x["today_board"] > 0 else "",
                "昨日连板数": x["prev_board"] if x["prev_board"] > 0 else "",
                "走势": x["pattern"], "断板形态": x["duanban_pattern"],
                "振幅%": r2(x["amplitude"]), "放量倍数": r2(x["ratio"]),
                "成交额亿": r2(x["amount_yi"]), "换手率%": r2(x["turnover"]),
                "总市值亿": r2(x["total_mv"]), "流通市值亿": r2(x["float_mv"]),
                "封单额亿": r2(x["seal_yi"]) if x["seal_yi"] is not None else "",
                "涨停原因": x["reason"], "所属行业": x["industry"],
                "是否ST": "是" if x["is_st"] else "",
                "收盘涨停": "是" if x["is_lu"] else "",
                "收盘跌停": "是" if x["is_ld"] else "",
            })

    prev_lianban_cnt = sum(1 for v in prev_zhang.values() if v.get("kind") == "涨停" and v.get("board", 0) >= 2)
    summary = {
        "日期": date,
        "昨日连板数": prev_lianban_cnt,
        "连板晋级数": len(lianban_high),
        "二连板数": len(lianban_two),
        "断板数": len(duanban),
        "断板炸板数": sum(1 for x in duanban if x["duanban_pattern"] == "炸板"),
        "断板核按钮数": sum(1 for x in duanban if x["duanban_pattern"] == "核按钮"),
        "大市值异动数": len(big_abn),
        "大市值上涨异动数": sum(1 for x in big_abn if x["chg"] >= BIG_CHG_TH),
        "大市值下跌异动数": sum(1 for x in big_abn if x["chg"] <= -BIG_CHG_TH),
        "大市值涨停数": len(big_lu),
        "大市值跌停数": len(big_ld),
        "备注": ("核按钮=首次跌停09:30–09:35；首次跌停时间2026-12-22前缺失" if date < "2026-12-22" else ""),
    }
    return out_rows, summary, groups


def write_detail(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=DETAIL_COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in DETAIL_COLUMNS})


def read_summary(path):
    mp = {}
    for r in read_csv(path):
        d = str(r.get("日期") or "").strip()
        if d:
            mp[d] = r
    return mp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", default=".", help="包含 close/zhangdieting 或 raw/ 的目录")
    ap.add_argument("--out-dir", default="docs/close_detail")
    ap.add_argument("--summary", default="", help="默认 <out-dir>/../close_detail_summary.csv")
    ap.add_argument("--dates", default="latest", help="latest | all | 逗号分隔日期")
    ap.add_argument("--last", type=int, default=0, help="与 --dates all 配合：只生成最近 N 个交易日")
    ap.add_argument("--metadata", default="", help="metadata/所属概念.csv 路径")
    ap.add_argument("--no-summary", action="store_true")
    args = ap.parse_args()

    layout = resolve_layout(args.data_root)
    close_dates = list_dates_in(layout["close"], "_收盘行情.csv")
    zhang_dates = list_dates_in(layout["zhang"], "_收盘涨跌停.csv")
    if not close_dates:
        raise SystemExit("没有找到 *_收盘行情.csv: %s" % layout["close"])
    if args.dates == "latest":
        dates = [close_dates[-1]]
    elif args.dates == "all":
        dates = close_dates
    else:
        dates = [x.strip() for x in args.dates.split(",") if x.strip()]
    if args.last and args.last > 0:
        dates = dates[-args.last:]

    metadata_path = find_metadata(args.data_root, args.metadata)
    metadata = load_metadata_map(metadata_path) if metadata_path else {}
    print("[close_detail] layout=%s metadata=%s" % (layout["base"], metadata_path or "--"))

    summary_path = args.summary or os.path.join(os.path.dirname(os.path.abspath(args.out_dir)), "close_detail_summary.csv")
    summary_map = read_summary(summary_path)
    done = 0
    for d in dates:
        if d not in close_dates:
            print("[close_detail] skip %s: no close file" % d)
            continue
        if not os.path.exists(zhang_path(layout, d)):
            print("[close_detail] skip %s: no zhangdieting file" % d)
            continue
        prev = find_prev_date(zhang_dates, d)
        if not prev:
            print("[close_detail] skip %s: no previous zhangdieting date" % d)
            continue
        rows, summary, groups = build_rows_for_date(layout, d, prev, metadata)
        if not rows:
            print("[close_detail] skip %s: empty rows" % d)
            continue
        out = os.path.join(args.out_dir, "%s.csv" % d)
        write_detail(out, rows)
        summary_map[d] = summary
        counts = " ".join("%s=%d" % (g, len(groups.get(g, []))) for g in GROUP_ORDER)
        print("[close_detail] %s rows=%d | %s" % (d, len(rows), counts))
        done += 1

    if not args.no_summary:
        os.makedirs(os.path.dirname(summary_path), exist_ok=True)
        with open(summary_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=SUMMARY_COLUMNS)
            w.writeheader()
            for d in sorted(summary_map):
                w.writerow({k: summary_map[d].get(k, "") for k in SUMMARY_COLUMNS})
        print("[close_detail] summary -> %s (%d dates)" % (summary_path, len(summary_map)))
    print("[close_detail] done %d date(s)" % done)


if __name__ == "__main__":
    main()
