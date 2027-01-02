# -*- coding: utf-8 -*-
"""手机端涨停页研究模块：原因结构、原因扩散、分市场结构与涨停基因。

输入来自 HF `metadata/涨停原因历史.csv` 与当日 raw 收盘涨跌停/涨停明细。
所有统计只做客观口径（家数、占比、连板数、首板占比、阶段变化），不做情绪推断。
"""
import re
from collections import defaultdict

import pandas as pd


HIST_COLS = [
    "股票代码", "股票简称", "涨停日期", "涨停原因",
    "连续涨停天数", "首次涨停时间", "最终涨停时间", "是否ST",
]
MARKETS = ["主板", "创业板", "科创板", "北交所"]


def norm_code(value):
    m = re.search(r"\d{6}", str(value or ""))
    if m:
        return m.group(0)
    return re.sub(r"^(sh|sz|bj)", "", str(value or "").strip(), flags=re.I)


def split_reason_tags(value):
    text = str(value or "").strip()
    if not text or text.lower() in ("nan", "none", "null", "-", "—"):
        return []
    out, seen = [], set()
    for tok in re.split(r"[+＋]", text):
        tok = tok.strip()
        if tok and tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


def market_of(code):
    c = norm_code(code)
    if c.startswith(("4", "8", "9")):
        return "北交所"
    if c.startswith(("300", "301")):
        return "创业板"
    if c.startswith(("688", "689")):
        return "科创板"
    return "主板"


def clean_history(df):
    if df is None or df.empty:
        return pd.DataFrame(columns=HIST_COLS)
    h = df.copy()
    for c in HIST_COLS:
        if c not in h.columns:
            h[c] = ""
    h = h[HIST_COLS]
    h["股票代码"] = h["股票代码"].map(norm_code)
    h["股票简称"] = h["股票简称"].fillna("").astype(str).map(lambda v: re.sub(r"\s+", "", v))
    h["涨停日期"] = h["涨停日期"].fillna("").astype(str).str.strip().str[:10]
    h["涨停原因"] = h["涨停原因"].fillna("").astype(str).str.strip()
    h["涨停原因"] = h["涨停原因"].map(lambda v: "" if v.lower() in ("nan", "none", "null") else v)
    h["连续涨停天数"] = pd.to_numeric(h["连续涨停天数"], errors="coerce").fillna(1).astype(int)
    h["是否ST"] = h["是否ST"].fillna("否").astype(str).str.strip()
    h = h[h["涨停日期"].str.match(r"^\d{4}-\d{2}-\d{2}$", na=False)]
    h = h[h["股票代码"].str.len() == 6]
    return h.reset_index(drop=True)


def history_upto(history, date_str, close_df, exclude_st=False):
    """历史表截到所选日期，并用当日涨停明细覆盖当日行（避免 metadata 尚未更新）。"""
    if history is None or history.empty:
        h = pd.DataFrame(columns=HIST_COLS)
    else:
        h = history[history["涨停日期"] <= date_str].copy()
        if exclude_st and "是否ST" in h.columns:
            h = h[h["是否ST"].astype(str).str.strip() != "是"]
    prev_today = {}
    if not h.empty:
        td = h[h["涨停日期"] == date_str]
        prev_today = dict(zip(td["股票代码"], td["涨停原因"]))
    def _board_val(v):
        try:
            n = int(float(v))
            return max(n, 1)
        except Exception:
            return 1

    rows = []
    if close_df is not None and not close_df.empty:
        for _, r in close_df.iterrows():
            code = norm_code(r.get("股票代码"))
            if not code:
                continue
            name = re.sub(r"\s+", "", str(r.get("股票简称") or ""))
            reason = str(r.get("涨停原因类别") or "").strip()
            if reason.lower() in ("nan", "none", "null"):
                reason = ""
            if not reason:
                reason = prev_today.get(code, "")
            st_flag = "是" if "ST" in name.upper() else "否"
            rows.append({
                "股票代码": code,
                "股票简称": name,
                "涨停日期": date_str,
                "涨停原因": reason,
                "连续涨停天数": _board_val(r.get("连续涨停天数")),
                "首次涨停时间": str(r.get("首次涨停时间") or ""),
                "最终涨停时间": str(r.get("最终涨停时间") or ""),
                "是否ST": st_flag,
            })
    if rows:
        today = pd.DataFrame(rows)
        if exclude_st:
            today = today[today["是否ST"] != "是"]
        h = h[h["涨停日期"] != date_str]
        h = pd.concat([h, today], ignore_index=True)
    if not h.empty:
        h = h.drop_duplicates(["股票代码", "涨停日期"], keep="last")
        h = h.sort_values(["涨停日期", "股票代码"], ascending=[False, True]).reset_index(drop=True)
    return h


def build_tag_long(h):
    cols = ["涨停日期", "股票代码", "股票简称", "连续涨停天数", "标签", "涨停原因"]
    if h is None or h.empty:
        return pd.DataFrame(columns=cols)
    rows = []
    for r in h.itertuples(index=False):
        tags = split_reason_tags(getattr(r, "涨停原因", ""))
        if not tags:
            continue
        for tag in tags:
            rows.append({
                "涨停日期": getattr(r, "涨停日期", ""),
                "股票代码": getattr(r, "股票代码", ""),
                "股票简称": getattr(r, "股票简称", ""),
                "连续涨停天数": int(getattr(r, "连续涨停天数", 1) or 1),
                "标签": tag,
                "涨停原因": getattr(r, "涨停原因", ""),
            })
    return pd.DataFrame(rows, columns=cols)


def _tag_day_counts(tag_long, dates):
    dates_set = set(dates)
    sub = tag_long[tag_long["涨停日期"].isin(dates_set)]
    if sub.empty:
        return pd.DataFrame(columns=["标签", "涨停日期", "家数"])
    return (
        sub.groupby(["标签", "涨停日期"])["股票代码"].nunique()
        .reset_index(name="家数")
    )


def build_reason_structure(h, tag_long, date_str):
    """当日涨停原因结构：CR1/CR3、标签数、30日新标签、主线标签及状态。"""
    today = h[h["涨停日期"] == date_str] if h is not None and not h.empty else pd.DataFrame()
    if today.empty:
        return {}
    total = int(today["股票代码"].nunique())
    today_tags = tag_long[tag_long["涨停日期"] == date_str]
    counts = today_tags.groupby("标签")["股票代码"].nunique().sort_values(ascending=False)
    tag_set = today_tags.groupby("标签")["股票代码"].apply(set)
    dates = sorted(h["涨停日期"].unique().tolist())
    prior_dates = [d for d in dates if d < date_str][-30:]
    prior_day = _tag_day_counts(tag_long, prior_dates)
    prior_days = prior_day.groupby("标签").size().to_dict() if not prior_day.empty else {}
    recent5_dates = prior_dates[-5:]
    recent5 = _tag_day_counts(tag_long, recent5_dates)
    recent5_sum = recent5.groupby("标签")["家数"].sum().to_dict() if not recent5.empty else {}
    tags = []
    for tag, cnt in counts.items():
        cnt = int(cnt)
        prior_day_count = int(prior_days.get(tag, 0))
        avg_prev5 = (float(recent5_sum.get(tag, 0)) / len(recent5_dates)) if recent5_dates else 0.0
        if not prior_dates:
            status = "—"
        elif prior_day_count == 0:
            status = "新"
        elif prior_day_count >= 3 and avg_prev5 > 0 and cnt < avg_prev5 * 0.6:
            status = "收缩"
        elif prior_day_count >= 3:
            status = "持续"
        else:
            status = "间歇"
        tags.append({
            "tag": tag,
            "count": cnt,
            "share": cnt / total if total else 0.0,
            "status": status,
            "prior_days": prior_day_count,
            "prev5_avg": avg_prev5,
        })
    top_tags = counts.head(3).index.tolist()
    covered = set()
    for t in top_tags:
        covered |= set(tag_set.get(t, set()))
    main_tag = tags[0]["tag"] if tags else ""
    main_count = tags[0]["count"] if tags else 0
    return {
        "total": total,
        "n_tags": len(tags),
        "cr1": (max(counts) / total) if (len(counts) and total) else 0.0,
        "cr3": (len(covered) / total) if total else 0.0,
        "new_count": sum(1 for t in tags if t["status"] == "新"),
        "main_tag": main_tag,
        "main_count": main_count,
        "main_share": (main_count / total) if total else 0.0,
        "tags": tags,
        "prior_window": len(prior_dates),
    }


def build_diffusion(h, tag_long, date_str, window=5):
    """原因扩散榜：当日家数 vs 前 N 个交易日均值、首板占比、最高板、阶段。"""
    if h is None or h.empty or tag_long.empty:
        return []
    today = h[h["涨停日期"] == date_str]
    if today.empty:
        return []
    today_tags = tag_long[tag_long["涨停日期"] == date_str]
    if today_tags.empty:
        return []
    dates = sorted(h["涨停日期"].unique().tolist())
    prior_dates = [d for d in dates if d < date_str][-int(window):]
    prior_day = _tag_day_counts(tag_long, prior_dates)
    prior_map = {}
    if not prior_day.empty:
        for r in prior_day.itertuples(index=False):
            prior_map.setdefault(r.标签, {})[r.涨停日期] = int(r.家数)
    board_map = today.set_index("股票代码")["连续涨停天数"].to_dict()
    today_tag_codes = today_tags.groupby("标签")["股票代码"].apply(set)
    rows = []
    for tag, codes in today_tag_codes.items():
        codes = set(codes)
        cnt = len(codes)
        boards = [int(board_map.get(c, 1) or 1) for c in codes]
        first_ratio = sum(1 for b in boards if b <= 1) / cnt if cnt else 0.0
        max_board = max(boards) if boards else 0
        vals = [prior_map.get(tag, {}).get(d, 0) for d in prior_dates]
        avg = (sum(vals) / len(prior_dates)) if prior_dates else 0.0
        if avg > 0:
            delta = (cnt - avg) / avg * 100.0
        else:
            delta = None
        if avg == 0:
            stage = "扩散" if cnt >= 2 else "新"
        elif cnt >= max(2.0, avg * 1.5):
            stage = "扩散"
        elif cnt < avg * 0.6:
            stage = "收缩"
        else:
            stage = "平稳"
        rows.append({
            "tag": tag,
            "count": cnt,
            "avg": avg,
            "delta": delta,
            "first_ratio": first_ratio,
            "max_board": max_board,
            "stage": stage,
            "window": int(window),
        })
    rows.sort(key=lambda x: (-x["count"], -(x["delta"] if x["delta"] is not None else -999), x["tag"]))
    return rows


def build_reason_summary(h, tag_long, date_str):
    if tag_long is None or tag_long.empty:
        return pd.DataFrame(columns=["标签", "涨停次数", "股票数", "最近日期", "今日家数"])
    today_counts = (
        tag_long[tag_long["涨停日期"] == date_str]
        .groupby("标签")["股票代码"].nunique()
    )
    g = tag_long.groupby("标签").agg(
        涨停次数=("股票代码", "size"),
        股票数=("股票代码", "nunique"),
        最近日期=("涨停日期", "max"),
    ).reset_index()
    g["今日家数"] = g["标签"].map(today_counts).fillna(0).astype(int)
    return g.sort_values(["涨停次数", "最近日期", "标签"], ascending=[False, False, True]).reset_index(drop=True)


def build_market_summary(h, date_str):
    """分市场涨停结构 + 近20日市场占比趋势。"""
    empty = {"rows": [], "trend": [], "stage_note": ""}
    if h is None or h.empty:
        return empty
    h = h.copy()
    h["_market"] = h["股票代码"].map(market_of)
    today = h[h["涨停日期"] == date_str]
    if today.empty:
        return empty
    dates = sorted(h["涨停日期"].unique().tolist())
    prior_dates = [d for d in dates if d < date_str][-5:]
    prior = h[h["涨停日期"].isin(prior_dates)]
    today_total = len(today)
    prior_total = len(prior)
    today_shares = {
        m: (int((today["_market"] == m).sum()) / today_total * 100.0) if today_total else 0.0
        for m in MARKETS
    }
    prior_shares = {}
    for m in MARKETS:
        if prior_total:
            prior_shares[m] = int((prior["_market"] == m).sum()) / prior_total * 100.0
        else:
            prior_shares[m] = None
    rows = []
    for m in MARKETS:
        sub = today[today["_market"] == m]
        cnt = int(len(sub))
        boards = pd.to_numeric(sub["连续涨停天数"], errors="coerce").fillna(1)
        first_ratio = float((boards <= 1).mean()) if cnt else None
        max_board = int(boards.max()) if cnt else 0
        p_share = prior_shares[m]
        delta = (today_shares[m] - p_share) if p_share is not None else None
        rows.append({
            "market": m,
            "count": cnt,
            "max_board": max_board,
            "first_ratio": first_ratio,
            "today_share": today_shares[m],
            "prev5_share": p_share,
            "delta": delta,
        })
    trend = []
    trend_dates = dates[-20:]
    for d in trend_dates:
        sub = h[h["涨停日期"] == d]
        total = len(sub)
        if not total:
            shares = {m: 0.0 for m in MARKETS}
            counts = {m: 0 for m in MARKETS}
        else:
            shares = {m: round(int((sub["_market"] == m).sum()) / total * 100.0, 1) for m in MARKETS}
            counts = {m: int((sub["_market"] == m).sum()) for m in MARKETS}
        trend.append({"date": d, "total": total, "shares": shares, "counts": counts})
    deltas = [(r["market"], r["delta"]) for r in rows if r["delta"] is not None]
    stage_note = ""
    if deltas:
        deltas.sort(key=lambda x: x[1], reverse=True)
        stage_note = f"近5日占比变化：{deltas[0][0]} {deltas[0][1]:+.1f}pp 最高"
    return {"rows": rows, "trend": trend, "stage_note": stage_note}


def build_height_payload(h):
    """近60个交易日连板高度与当日梯队，供原生交互柱图使用。"""
    if h is None or h.empty:
        return []
    dates = sorted(h["涨停日期"].unique().tolist())[-60:]
    payload = []
    for d in dates:
        day = h[h["涨停日期"] == d]
        if day.empty:
            continue
        boards = pd.to_numeric(day["连续涨停天数"], errors="coerce").fillna(1).astype(int)
        max_board = int(boards.max())
        d2 = day.assign(_b=boards, _st=day["是否ST"].astype(str).eq("是"))
        tops = d2[d2["_b"] == max_board].sort_values(["_st", "股票代码"], ascending=[True, True])
        top = tops.iloc[0]
        top_reason = str(top.get("涨停原因") or "")
        top_list = []
        for _, tr in tops.iterrows():
            top_list.append({
                "name": re.sub(r"\s+", "", str(tr.get("股票简称") or "")),
                "code": str(tr.get("股票代码") or ""),
                "reason": str(tr.get("涨停原因") or ""),
                "st": bool(tr.get("_st")),
            })
        payload.append({
            "date": d,
            "max_board": max_board,
            "total": int(len(day)),
            "first": int((boards <= 1).sum()),
            "two": int((boards == 2).sum()),
            "three_plus": int((boards >= 3).sum()),
            "top_name": re.sub(r"\s+", "", str(top.get("股票简称") or "")),
            "top_code": str(top.get("股票代码") or ""),
            "top_reason": top_reason,
            "top_list": top_list,
        })
    return payload


def build_gene_stocks(h):
    """涨停基因：个股涨停次数（全部/近60日）、最高板、最近涨停日与原因。"""
    cols = ["股票代码", "股票简称", "涨停日期", "涨停原因", "连续涨停天数",
            "全部次数", "近60日次数", "最高板"]
    if h is None or h.empty:
        return pd.DataFrame(columns=cols)
    dates = sorted(h["涨停日期"].unique().tolist())
    d60 = set(dates[-60:])
    h60 = h[h["涨停日期"].isin(d60)]
    latest = (
        h.sort_values(["股票代码", "涨停日期"], ascending=[True, False])
        .drop_duplicates("股票代码", keep="first")
    )
    counts_all = h.groupby("股票代码").size()
    counts_60 = h60.groupby("股票代码").size()
    maxb = h.groupby("股票代码")["连续涨停天数"].max()
    out = latest[["股票代码", "股票简称", "涨停日期", "涨停原因", "连续涨停天数"]].copy()
    out["全部次数"] = out["股票代码"].map(counts_all).fillna(0).astype(int)
    out["近60日次数"] = out["股票代码"].map(counts_60).fillna(0).astype(int)
    out["最高板"] = out["股票代码"].map(maxb).fillna(0).astype(int)
    return out.reset_index(drop=True)


def build_reason_stocks(tag_long, tag, h_dates=None, window60=60):
    """某个原因标签关联的股票：该原因出现次数、最近涨停与原因。"""
    cols = ["股票代码", "股票简称", "该原因次数", "近60日次数", "最近涨停日", "最近原因", "最近板数"]
    if tag_long is None or tag_long.empty:
        return pd.DataFrame(columns=cols)
    sub = tag_long[tag_long["标签"] == tag].copy()
    if sub.empty:
        return pd.DataFrame(columns=cols)
    dates = sorted(sub["涨停日期"].unique().tolist())
    d60 = set(dates[-window60:]) if h_dates is None else set(sorted(h_dates)[-window60:])
    sub60 = sub[sub["涨停日期"].isin(d60)]
    latest = (
        sub.sort_values(["股票代码", "涨停日期"], ascending=[True, False])
        .drop_duplicates("股票代码", keep="first")
    )
    cnt = sub.groupby("股票代码").size()
    cnt60 = sub60.groupby("股票代码").size()
    out = latest[["股票代码", "股票简称", "涨停日期", "涨停原因", "连续涨停天数"]].copy()
    out["该原因次数"] = out["股票代码"].map(cnt).fillna(0).astype(int)
    out["近60日次数"] = out["股票代码"].map(cnt60).fillna(0).astype(int)
    out = out.rename(columns={
        "涨停日期": "最近涨停日", "涨停原因": "最近原因", "连续涨停天数": "最近板数",
    })[cols]
    return out.reset_index(drop=True)


def build_research(history, close_df, date_str, exclude_st=False):
    history = clean_history(history) if history is not None and not history.empty else clean_history(None)
    h = history_upto(history, date_str, close_df, exclude_st=exclude_st)
    tag_long = build_tag_long(h)
    dates = sorted(h["涨停日期"].unique().tolist()) if not h.empty else []
    return {
        "hist": h,
        "tag_long": tag_long,
        "dates": dates,
        "reason_struct": build_reason_structure(h, tag_long, date_str),
        "diffusion": {str(w): build_diffusion(h, tag_long, date_str, w) for w in (5, 10, 20)},
        "reason_summary": build_reason_summary(h, tag_long, date_str),
        "market": build_market_summary(h, date_str),
        "height": build_height_payload(h),
        "gene_stocks": build_gene_stocks(h),
    }
