# -*- coding: utf-8 -*-
"""PC 研究台 · 个股档案（v2：日K + 当日快照 + 历史涨跌停原因 + 概念/原因基因）。"""
import html
import re
from collections import Counter

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from modules import stock_archive as sa
from modules.limit_research import market_of
from tools.data_loader import get_trade_dates
from ui.pc.common import (
    empty, esc, intval, is_na, kpi_card, kpi_grid, note, num, pct, section,
    signed_span, to_num, tone,
)


# ==================== 数据加载（统一走 modules.stock_archive） ====================

_norm_code = sa.norm_code
_load_reason_history = sa.load_reason_history
_load_concepts = sa.load_concepts
_load_stock_kline = sa.load_stock_kline
_market_with_code = sa.load_market_snapshot


# ==================== 统计辅助 ====================

def _stock_history(hist, code, date_str):
    if hist is None or hist.empty:
        return hist.copy() if isinstance(hist, pd.DataFrame) else pd.DataFrame()
    h = hist[(hist["code"] == code) & (hist["date"] <= date_str)].copy()
    return h.sort_values("date", ascending=False).reset_index(drop=True)


def _trade_window_start(date_str, n=60):
    try:
        ds = []
        for d in get_trade_dates(count=500):
            s = d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10]
            if s <= date_str:
                ds.append(s)
        if ds:
            return ds[-n], ds[-n:]
    except Exception:
        pass
    return "", []


def _limit_state(mrow, code, date_str, name=""):
    """当日涨跌停状态：优先收盘价对比涨跌停价，其次原因表/涨幅阈值兜底。"""
    info = {}
    try:
        reason_map = sa.load_today_limit_reasons(date_str) or {}
        info = reason_map.get(code) or {}
    except Exception:
        info = {}
    price = to_num(mrow.get("价格")) if mrow is not None else float("nan")
    up_price = to_num(mrow.get("涨停价")) if mrow is not None else float("nan")
    down_price = to_num(mrow.get("跌停价")) if mrow is not None else float("nan")
    chg = to_num(mrow.get("涨跌幅")) if mrow is not None else float("nan")
    status = ""
    if not is_na(price) and not is_na(up_price) and up_price > 0 and price >= up_price - 0.005:
        status = "涨停"
    elif not is_na(price) and not is_na(down_price) and down_price > 0 and price <= down_price + 0.005:
        status = "跌停"
    elif not is_na(chg):
        mk = market_of(code)
        threshold = 30.0 if mk == "北交所" else (20.0 if mk in ("创业板", "科创板") else (5.0 if "ST" in str(name).upper() else 10.0))
        if chg >= threshold - 0.35:
            status = "涨停"
        elif chg <= -threshold + 0.35:
            status = "跌停"
    map_status = str(info.get("status") or "").strip()
    if map_status in ("涨停", "跌停"):
        status = map_status
    reason = ""
    if status == "涨停":
        reason = str(info.get("reason") or "").strip()
    elif status == "跌停":
        reason = str(info.get("down_reason") or "").strip()
    seal = None
    if mrow is not None:
        try:
            if status == "涨停":
                v = to_num(mrow.get("买一价")) * to_num(mrow.get("买一量")) / 1e8
                seal = v if not is_na(v) and v > 0 else None
            elif status == "跌停":
                v = abs(to_num(mrow.get("卖一价")) * to_num(mrow.get("卖一量")) / 1e8)
                seal = v if not is_na(v) and v > 0 else None
        except Exception:
            seal = None
    return {"status": status, "reason": reason, "seal": seal}


def _fallback_streak(date_str, code, kind):
    try:
        payload, _ = sa.load_latest_reason_payload(kind, date_str)
        p = payload.get(code)
        if p and str(p.get("date") or "")[:10] == date_str:
            return max(1, intval(p.get("count"), 1)), str(p.get("reason") or "")
    except Exception:
        pass
    return 1, ""


def _ensure_today_row(hist, code, name, date_str, status, state, kind):
    """metadata 历史表尚未含当日时，用当日 raw 状态补一条，避免当日涨停缺失。"""
    if status != kind:
        return hist
    h = hist.copy()
    if not h.empty and ((h["code"] == code) & (h["date"] == date_str)).any():
        return h
    streak, fb_reason = _fallback_streak(date_str, code, kind)
    reason = str((state or {}).get("reason") or "").strip() or fb_reason
    row = pd.DataFrame([{
        "code": code, "name": name, "date": date_str, "reason": reason,
        "streak": max(1, streak), "first_time": "", "last_time": "",
        "is_st": "是" if "ST" in str(name).upper() else "否", "kind": kind,
    }])
    return pd.concat([h, row], ignore_index=True).sort_values("date", ascending=False).reset_index(drop=True)


def _history_stats(hist, date_str):
    h = hist if isinstance(hist, pd.DataFrame) else pd.DataFrame()
    h = h[h["date"] <= date_str] if not h.empty else h
    if h.empty:
        return {"total": 0, "max_streak": 0, "max_date": "", "max_reason": "", "last_date": "",
                "last_reason": "", "last_streak": 0, "n60": 0}
    start, _ = _trade_window_start(date_str, 60)
    n60 = int((h["date"] >= start).sum()) if start else 0
    idx = h["streak"].astype(int).idxmax()
    top = h.loc[idx]
    last = h.sort_values("date", ascending=False).iloc[0]
    return {
        "total": int(len(h)),
        "max_streak": int(top.get("streak") or 0),
        "max_date": str(top.get("date") or ""),
        "max_reason": str(top.get("reason") or ""),
        "last_date": str(last.get("date") or ""),
        "last_reason": str(last.get("reason") or ""),
        "last_streak": int(last.get("streak") or 0),
        "n60": n60,
    }


def _split_tokens(text):
    out, seen = [], set()
    for tok in re.split(r"[+＋]", str(text or "")):
        tok = tok.strip()
        if tok and tok.lower() not in ("nan", "none", "null") and tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


def _reason_token_counts(hist, top_n=10):
    counter = Counter()
    if hist is None or hist.empty:
        return []
    for text in hist["reason"].fillna("").astype(str):
        counter.update(_split_tokens(text))
    return counter.most_common(top_n)


def _parse_concepts(text):
    out, seen = [], set()
    for tok in re.split(r"[;；]", str(text or "")):
        tok = tok.strip()
        if tok and tok.lower() not in ("nan", "none", "null") and tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


# ==================== K 线图 ====================

def _kline_figure(full, n_tail, up_dates, down_dates):
    d = full.sort_values("date").copy()
    if d.empty:
        return None
    for c in ("open", "high", "low", "close", "amount"):
        d[c] = pd.to_numeric(d.get(c), errors="coerce")
    d = d.dropna(subset=["open", "high", "low", "close"])
    if d.empty:
        return None
    for n in (5, 10, 20):
        d[f"ma{n}"] = d["close"].rolling(n).mean()
    w = d.tail(int(n_tail)) if n_tail else d
    if w.empty:
        return None
    x = w["date"].astype(str).tolist()
    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.025,
        row_heights=[0.72, 0.28],
    )
    fig.add_trace(go.Candlestick(
        x=x, open=w["open"], high=w["high"], low=w["low"], close=w["close"],
        name="日K", increasing_line_color="#dc2626", increasing_fillcolor="#dc2626",
        decreasing_line_color="#16a34a", decreasing_fillcolor="#16a34a",
        line=dict(width=1), whiskerwidth=0.35,
    ), row=1, col=1)
    vol_colors = [
        "rgba(220,38,38,0.55)" if c >= o else "rgba(22,163,74,0.55)"
        for c, o in zip(w["close"], w["open"])
    ]
    amount_yi = w["amount"] / 1e8 if "amount" in w.columns else pd.Series([], dtype=float)
    fig.add_trace(go.Bar(
        x=x, y=amount_yi, marker_color=vol_colors, name="成交额(亿)",
        hovertemplate="成交额：%{y:.2f}亿<extra></extra>",
    ), row=2, col=1)
    for n, color in [(5, "#f59e0b"), (10, "#2563eb"), (20, "#9333ea")]:
        fig.add_trace(go.Scatter(
            x=x, y=w[f"ma{n}"], mode="lines", name=f"MA{n}",
            line=dict(color=color, width=1.25),
            hovertemplate=f"MA{n}：%{{y:.2f}}<extra></extra>",
        ), row=1, col=1)
    if up_dates:
        mask = w["date"].astype(str).isin(up_dates)
        if mask.any():
            fig.add_trace(go.Scatter(
                x=w.loc[mask, "date"].astype(str), y=w.loc[mask, "low"] * 0.985,
                mode="markers", name="涨停",
                marker=dict(symbol="triangle-up", size=8, color="#dc2626",
                            line=dict(width=0.4, color="#ffffff")),
                hovertemplate="%{x} 涨停<extra></extra>",
            ), row=1, col=1)
    if down_dates:
        mask = w["date"].astype(str).isin(down_dates)
        if mask.any():
            fig.add_trace(go.Scatter(
                x=w.loc[mask, "date"].astype(str), y=w.loc[mask, "high"] * 1.015,
                mode="markers", name="跌停",
                marker=dict(symbol="triangle-down", size=8, color="#16a34a",
                            line=dict(width=0.4, color="#ffffff")),
                hovertemplate="%{x} 跌停<extra></extra>",
            ), row=1, col=1)
    fig.update_layout(
        height=545,
        margin=dict(l=6, r=8, t=28, b=6),
        paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
        hovermode="x unified", showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=1.015, x=0,
                    font=dict(size=11, color="#64748b"), bgcolor="rgba(255,255,255,0)"),
        font=dict(family='-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif',
                  size=11.5, color="#475569"),
        uirevision="pc-stock-kline",
    )
    fig.update_xaxes(type="category", showgrid=False, showticklabels=True, nticks=10,
                     tickfont=dict(size=10.5, color="#94a3b8"), rangeslider_visible=False,
                     showspikes=False, fixedrange=True)
    fig.update_yaxes(row=1, col=1, gridcolor="#eef2f7", zeroline=False, fixedrange=True,
                     side="right", tickfont=dict(size=10.5, color="#94a3b8"))
    fig.update_yaxes(row=2, col=1, gridcolor="#eef2f7", zeroline=False, fixedrange=True,
                     side="right", tickfont=dict(size=10.5, color="#94a3b8"),
                     title_text="成交额(亿)", title_font=dict(size=11, color="#94a3b8"))
    return fig


def _kline_factstrip(w, up_h, down_h):
    if w is None or w.empty:
        return ""
    d0 = str(w.iloc[0].get("date") or "")
    d1 = str(w.iloc[-1].get("date") or "")
    first = w.iloc[0]
    last = w.iloc[-1]
    base = to_num(first.get("pre_close"))
    if is_na(base) or base <= 0:
        base = to_num(first.get("close"))
    close_last = to_num(last.get("close"))
    chg = (close_last / base - 1) * 100 if base and base > 0 and not is_na(close_last) else None
    high = to_num(pd.to_numeric(w.get("high"), errors="coerce").max())
    low = to_num(pd.to_numeric(w.get("low"), errors="coerce").min())
    dates = set(w["date"].astype(str))
    up_n = int(up_h["date"].isin(dates).sum()) if up_h is not None and not up_h.empty else 0
    dn_n = int(down_h["date"].isin(dates).sum()) if down_h is not None and not down_h.empty else 0
    avg_amt = to_num(pd.to_numeric(w.get("amount"), errors="coerce").mean() / 1e8)
    bits = [
        f'<span class="tag">区间</span>{esc(d0)} ~ {esc(d1)}',
        f'区间涨跌 <b class="{tone(chg)}">{pct(chg, 2, signed=True)}</b>',
        f'最高 <b>{num(high, 2)}</b> / 最低 <b>{num(low, 2)}</b>',
        f'涨停 <b class="up">{up_n}</b> / 跌停 <b class="down">{dn_n}</b>',
        f'日均成交 <b>{num(avg_amt, 2, "亿")}</b>',
    ]
    return '<div class="pc-factstrip">' + " · ".join(bits) + '</div>'


# ==================== HTML 区块 ====================

def _stock_header_html(code, name, industry, concepts_count, is_st, date_str, has_market):
    mk = market_of(code)
    badges = [f'<span class="pc-stock-badge">{esc(mk)}</span>']
    if is_st:
        badges.append('<span class="pc-stock-badge amber">ST</span>')
    if not has_market:
        badges.append('<span class="pc-stock-badge muted">当日无行情快照</span>')
    meta_bits = [f"{date_str} 收盘快照"]
    if industry:
        meta_bits.append(f"所属行业：{industry}")
    if concepts_count:
        meta_bits.append(f"概念标签 {concepts_count} 个")
    return (
        '<div class="pc-stock-head">'
        '<div class="pc-stock-head-main">'
        f'<div class="pc-stock-name-row"><span class="pc-stock-name">{esc(name or code)}</span>'
        f'<span class="pc-stock-code">{esc(code)}</span>{"".join(badges)}</div>'
        f'<div class="pc-stock-meta">{" · ".join(esc(x) for x in meta_bits)}</div>'
        '</div></div>'
    )


def _timeline_html(df, max_rows=15):
    if df is None or df.empty:
        return '<div class="pc-empty">暂无涨跌停记录</div>'
    rows = []
    for _, r in df.head(max_rows).iterrows():
        kind = str(r.get("kind") or "涨停")
        is_up = kind == "涨停"
        cls = "up" if is_up else "down"
        streak = max(1, intval(r.get("streak"), 1))
        if is_up:
            streak_txt = "首板" if streak <= 1 else f"{streak}板"
        else:
            streak_txt = "跌停" if streak <= 1 else f"{streak}连跌停"
        reason = str(r.get("reason") or "").strip() or "—"
        ft = str(r.get("first_time") or "").strip()
        lt = str(r.get("last_time") or "").strip()
        if ft or lt:
            time_txt = f"{ft or '—'} → {lt or '—'}"
        else:
            time_txt = "时间未记录"
        st_tag = '<span class="pc-tag amber">ST</span>' if str(r.get("is_st") or "") == "是" else ""
        rows.append(
            '<div class="pc-tl-row">'
            f'<span class="pc-tl-date">{esc(str(r.get("date") or ""))}</span>'
            f'<span class="pc-tl-kind {cls}">{esc(kind)}</span>'
            f'<span class="pc-tl-streak {cls}">{esc(streak_txt)}</span>'
            f'<span class="pc-tl-reason">{esc(reason)} {st_tag}</span>'
            f'<span class="pc-tl-time">{esc(time_txt)}</span>'
            '</div>'
        )
    return '<div class="pc-timeline">' + "".join(rows) + '</div>'


def _concepts_html(concepts, industry, hist_reason, library_ok=True):
    chips = "".join(f'<span class="pc-concept-chip">{esc(c)}</span>' for c in concepts[:18])
    more = f'<span class="pc-concept-more">另有 {len(concepts) - 18} 个</span>' if len(concepts) > 18 else ""
    if not library_ok:
        body = '<span class="pc-concept-more">概念库暂未加载（HF metadata/所属概念.csv 不可用）</span>'
    elif chips:
        body = chips + more
    else:
        body = '<span class="pc-concept-more">概念库未收录该股</span>'
    hist_txt = f'<div class="pc-concept-hist"><span>历史涨停原因类别</span><b>{esc(hist_reason or "—")}</b></div>' if hist_reason else ""
    ind_txt = f'<div class="pc-concept-hist"><span>所属行业</span><b>{esc(industry or "—")}</b></div>'
    return (
        '<div class="pc-card">'
        '<div class="pc-card-title">所属概念 <small>来源：HF metadata/所属概念.csv</small></div>'
        f'{ind_txt}{hist_txt}'
        f'<div class="pc-concept-chips">{body}</div>'
        '</div>'
    )


def _reason_dna_html(up_tokens, down_tokens):
    def _chips(items, cls):
        if not items:
            return '<div class="pc-concept-more">暂无记录</div>'
        return '<div class="pc-chips">' + "".join(
            f'<span class="pc-chip-tag {cls}"><b>{esc(term)}</b> {cnt} 次</span>'
            for term, cnt in items
        ) + '</div>'
    return (
        '<div class="pc-card">'
        '<div class="pc-card-title">涨停原因基因 <small>按历史记录原因词频统计</small></div>'
        '<div class="pc-dna-label">涨停高频原因词</div>'
        f'{_chips(up_tokens, "red")}'
        '<div class="pc-dna-label" style="margin-top:10px">跌停高频原因词</div>'
        f'{_chips(down_tokens, "green")}'
        '</div>'
    )


# ==================== 选择与搜索 ====================

def _pick_stock(code):
    st.session_state.pc_stock_code = _norm_code(code)
    st.session_state["pc_stock_q"] = ""


def _universe(mkt, concepts, up_hist, down_hist):
    if mkt is not None and not mkt.empty:
        cols = ["_code", "股票简称", "金额"]
        u = mkt[[c for c in cols if c in mkt.columns]].copy()
        u = u.rename(columns={"_code": "code", "股票简称": "name"})
        if "name" not in u.columns:
            u["name"] = ""
    else:
        names = {}
        for h in (up_hist, down_hist):
            if h is not None and not h.empty:
                for _, r in h.sort_values("date", ascending=False).iterrows():
                    names.setdefault(r["code"], r["name"])
        u = pd.DataFrame([{"code": k, "name": v, "金额": 0} for k, v in names.items()])
    if concepts is not None and not concepts.empty:
        u = u.merge(concepts[["code", "name", "concepts", "industry"]].rename(columns={"name": "_cname"}),
                    on="code", how="left")
        u["name"] = u["name"].fillna("").astype(str)
        u["name"] = u["name"].where(u["name"].str.len() > 0, u["_cname"].fillna(""))
    else:
        u["concepts"] = ""
        u["industry"] = ""
    for col in ("name", "concepts", "industry"):
        if col not in u.columns:
            u[col] = ""
        u[col] = u[col].fillna("").astype(str)
    u["_blob"] = (u["code"] + " " + u["name"] + " " + u["industry"] + " " + u["concepts"]).str.lower()
    return u.reset_index(drop=True)


def _default_code(mkt, up_hist, concepts, date_str):
    if up_hist is not None and not up_hist.empty:
        today = up_hist[up_hist["date"] == date_str].sort_values("streak", ascending=False)
        if not today.empty:
            return str(today.iloc[0]["code"])
    if mkt is not None and not mkt.empty and "金额" in mkt.columns:
        d = mkt.copy()
        if "股票简称" in d.columns:
            d = d[~d["股票简称"].astype(str).str.contains("ST", case=False, na=False)]
        d["_amt"] = pd.to_numeric(d["金额"], errors="coerce")
        d = d.sort_values("_amt", ascending=False)
        if not d.empty:
            return str(d.iloc[0]["_code"])
    if concepts is not None and not concepts.empty:
        return str(concepts.iloc[0]["code"])
    return ""


def _quick_picks(mkt, up_hist, concepts, date_str, exclude_code=""):
    picks = []
    seen = {str(exclude_code or "")}
    if up_hist is not None and not up_hist.empty:
        today = up_hist[up_hist["date"] == date_str].sort_values("streak", ascending=False)
        for _, r in today.head(5).iterrows():
            code = str(r["code"])
            if code in seen:
                continue
            seen.add(code)
            picks.append((code, str(r.get("name") or code), f'{intval(r.get("streak"), 1)}板'))
    if mkt is not None and not mkt.empty and "金额" in mkt.columns:
        d = mkt.copy()
        if "股票简称" in d.columns:
            d = d[~d["股票简称"].astype(str).str.contains("ST", case=False, na=False)]
        d["_amt"] = pd.to_numeric(d["金额"], errors="coerce")
        for _, r in d.sort_values("_amt", ascending=False).head(8).iterrows():
            code = str(r["_code"])
            if code in seen:
                continue
            seen.add(code)
            picks.append((code, str(r.get("股票简称") or code), f'{num(to_num(r.get("金额")) / 1e8, 1, "亿")}'))
            if len(picks) >= 6:
                break
    if len(picks) < 4 and concepts is not None and not concepts.empty:
        for _, r in concepts.head(10).iterrows():
            code = str(r["code"])
            if code in seen:
                continue
            seen.add(code)
            picks.append((code, str(r.get("name") or code), "档案"))
            if len(picks) >= 6:
                break
    return picks[:6]


# ==================== 主入口 ====================

def render(date_str):
    with st.spinner("正在加载个股行情与历史原因数据..."):
        mkt = _market_with_code(date_str)
        concepts = _load_concepts()
        up_hist, up_status = _load_reason_history("涨停")
        down_hist, down_status = _load_reason_history("跌停")

    # 搜索框 + 快速切换
    with st.container(key="pc_stock_tools"):
        q = st.text_input(
            "搜索股票", placeholder="输入股票代码 / 简称 / 题材关键词，例如 002912、中新赛克、网络安全",
            label_visibility="collapsed", key="pc_stock_q",
        )
    q = str(q or "").strip()
    if q:
        uni = _universe(mkt, concepts, up_hist, down_hist)
        hits = uni[uni["_blob"].str.contains(re.escape(q.lower()), na=False)].copy()
        if "金额" in hits.columns:
            hits["_amt"] = pd.to_numeric(hits["金额"], errors="coerce")
            hits = hits.sort_values("_amt", ascending=False)
        hits = hits.head(12)
        if hits.empty:
            note(f"没有找到匹配“{esc(q)}”的股票，请换代码或简称。")
        else:
            with st.container(key="pc_stock_hits"):
                st.markdown(f'<div class="pc-stock-hit-label">匹配到 {len(hits)} 只，点击进入档案</div>', unsafe_allow_html=True)
                for start in range(0, len(hits), 4):
                    cols = st.columns(4)
                    for j, (_, r) in enumerate(hits.iloc[start:start + 4].iterrows()):
                        with cols[j]:
                            label = f'{r["code"]} {r["name"]}'
                            st.button(label, key=f'pc_stock_hit_{r["code"]}', width="stretch",
                                      on_click=_pick_stock, args=(r["code"],))

    selected = _norm_code(st.session_state.get("pc_stock_code") or "")
    if not selected:
        selected = _default_code(mkt, up_hist, concepts, date_str)
        if selected:
            st.session_state.pc_stock_code = selected
    if not selected:
        empty("暂无可展示的个股数据")
        return

    # 快速切换条（搜索有内容时不展示，避免干扰）
    if not q:
        picks = _quick_picks(mkt, up_hist, concepts, date_str, exclude_code=selected)
        if picks:
            with st.container(key="pc_stock_quick"):
                st.markdown('<div class="pc-stock-quick-label">快速切换</div>', unsafe_allow_html=True)
                cols = st.columns(len(picks))
                for i, (code, name, tag) in enumerate(picks):
                    with cols[i]:
                        st.button(f"{name} · {tag}", key=f"pc_stock_quick_{code}",
                                  width="stretch", on_click=_pick_stock, args=(code,))

    # 当前股票行 / 名称 / 概念
    mrow = None
    if not mkt.empty:
        hit = mkt[mkt["_code"] == selected]
        if not hit.empty:
            mrow = hit.iloc[0]
    crow = None
    if concepts is not None and not concepts.empty:
        ch = concepts[concepts["code"] == selected]
        if not ch.empty:
            crow = ch.iloc[0]
    hist_name = ""
    for h in (up_hist, down_hist):
        if h is not None and not h.empty:
            hh = h[h["code"] == selected]
            if not hh.empty:
                hist_name = str(hh.sort_values("date", ascending=False).iloc[0].get("name") or "")
                if hist_name:
                    break
    name = ""
    if mrow is not None:
        name = re.sub(r"\s+", "", str(mrow.get("股票简称") or ""))
    if not name and crow is not None:
        name = str(crow.get("name") or "")
    if not name:
        name = hist_name or selected
    industry = str(crow.get("industry") or "") if crow is not None else ""
    concept_list = _parse_concepts(crow.get("concepts")) if crow is not None else []
    hist_reason = str(crow.get("hist_reason") or "") if crow is not None else ""

    state = _limit_state(mrow, selected, date_str, name)
    status = state.get("status") or ""
    up_h = _stock_history(up_hist, selected, date_str)
    down_h = _stock_history(down_hist, selected, date_str)
    up_h = _ensure_today_row(up_h, selected, name, date_str, status, state, "涨停")
    down_h = _ensure_today_row(down_h, selected, name, date_str, status, state, "跌停")

    st.markdown(_stock_header_html(selected, name, industry, len(concept_list),
                                   "ST" in name.upper(), date_str, mrow is not None),
                unsafe_allow_html=True)

    # 6 张 KPI
    if mrow is not None:
        price = to_num(mrow.get("价格"))
        chg = to_num(mrow.get("涨跌幅"))
        prev_close = to_num(mrow.get("昨收盘"))
        open_px = to_num(mrow.get("开盘价"))
        amount = to_num(mrow.get("金额")) / 1e8
        turnover = to_num(mrow.get("换手率"))
        vol_ratio = to_num(mrow.get("量比"))
        amplitude = to_num(mrow.get("振幅"))
        total_cap = to_num(mrow.get("总市值"))
        float_cap = to_num(mrow.get("流通市值"))
        price_card = kpi_card(
            "收盘价 / 涨跌幅", num(price, 2),
            f'<span class="{tone(chg)}">{pct(chg, 2, signed=True)}</span>',
            f"昨收 {num(prev_close, 2)} · 开盘 {num(open_px, 2)}", tone(chg), extra_cls="hl",
        )
        amount_card = kpi_card(
            "成交额", num(amount, 2, "亿"),
            f"换手率 {num(turnover, 2, '%')}",
            f"量比 {num(vol_ratio, 2)} · 振幅 {num(amplitude, 2, '%')}",
        )
        cap_card = kpi_card(
            "总市值", num(total_cap, 1, "亿"),
            f"流通市值 {num(float_cap, 1, '亿')}",
            f"当日成交额 / 总市值 {num(amount / total_cap * 100 if total_cap > 0 else None, 2, '%')}",
        )
    else:
        price_card = kpi_card("收盘价 / 涨跌幅", "—", "", "当日无行情快照（停牌/未上市/退市等）", extra_cls="hl")
        amount_card = kpi_card("成交额", "—", "", "当日无行情快照")
        cap_card = kpi_card("总市值", "—", "", "当日无行情快照")

    if status == "涨停":
        st_streak = 1
        if not up_h.empty:
            row_t = up_h[up_h["date"] == date_str]
            if not row_t.empty:
                st_streak = max(1, intval(row_t.iloc[0].get("streak"), 1))
        st_label = "首板" if st_streak <= 1 else f"{st_streak}板"
        sub_bits = [st_label]
        if state.get("seal") is not None:
            sub_bits.append(f'封单 {num(state.get("seal"), 2, "亿")}')
        reason_today = str(state.get("reason") or "").strip()
        if reason_today:
            sub_bits.append(esc(reason_today[:28] + ("…" if len(reason_today) > 28 else "")))
        status_card = kpi_card("当日状态", "涨停", "收盘封板", " · ".join(sub_bits), "up")
    elif status == "跌停":
        st_streak = 1
        if not down_h.empty:
            row_t = down_h[down_h["date"] == date_str]
            if not row_t.empty:
                st_streak = max(1, intval(row_t.iloc[0].get("streak"), 1))
        st_label = "跌停" if st_streak <= 1 else f"{st_streak}连跌停"
        sub_bits = [st_label]
        if state.get("seal") is not None:
            sub_bits.append(f'封单 {num(state.get("seal"), 2, "亿")}')
        reason_today = str(state.get("reason") or "").strip()
        if reason_today:
            sub_bits.append(esc(reason_today[:28] + ("…" if len(reason_today) > 28 else "")))
        status_card = kpi_card("当日状态", "跌停", "收盘封板", " · ".join(sub_bits), "down")
    else:
        status_card = kpi_card("当日状态", '<span style="font-size:19px">未涨跌停</span>',
                               "", "当日无涨跌停记录" if mrow is not None else "当日无行情快照")

    up_stat = _history_stats(up_h, date_str)
    down_stat = _history_stats(down_h, date_str)
    up_sub = f'最高 {up_stat["max_streak"]}板 · {esc(up_stat["max_date"] or "—")}'
    up_delta = f'近60交易日 {up_stat["n60"]} 次 · 最近 {esc(up_stat["last_date"] or "—")}'
    up_card = kpi_card("历史涨停", f'{up_stat["total"]}<span class="unit">次</span>', up_delta, up_sub, "up" if up_stat["total"] else "")
    down_sub = f'最近 {esc(down_stat["last_date"] or "—")}'
    down_delta = f'近60交易日 {down_stat["n60"]} 次 · 最高 {down_stat["max_streak"]}连跌停'
    down_card = kpi_card("历史跌停", f'{down_stat["total"]}<span class="unit">次</span>', down_delta, down_sub,
                         "down" if down_stat["total"] else "")

    kpi_grid([price_card, amount_card, cap_card, status_card, up_card, down_card])

    # 日 K 与成交额（v2）
    section("日 K 与成交额", "来源：HF metadata/stock_daily 分片 · 未复权收盘价 · MA5/10/20 · 涨跌停标记来自历史原因表")
    with st.spinner("正在加载历史日线..."):
        kline, kline_status = _load_stock_kline(selected, date_str)
    if kline is None or kline.empty:
        if kline_status == "missing":
            note("历史日线分片尚未同步（<b>metadata/stock_daily</b> 未生成或未上传到 HF），暂时只展示当日快照、历史原因与概念；"
                 "数据流水线生成分片后本页会自动显示日 K。")
        elif kline_status == "no_data":
            note("该股票在历史日线表中暂无行情记录（可能为区间内新上市或数据未覆盖）。")
        elif kline_status == "before":
            note(f"所选日期 {date_str} 早于历史日线覆盖起点，暂无 K 线可展示。")
        else:
            empty("暂无历史日线数据")
    else:
        with st.container(key="pc_stock_k_tools"):
            c1, c2 = st.columns([4, 1.2], vertical_alignment="center")
            with c1:
                st.caption("日 K · 红涨绿跌 · 下方为成交额（亿元） · 可切换展示区间")
            with c2:
                krange = st.segmented_control(
                    "K线区间", ["60日", "120日", "全部"], default="120日",
                    key="pc_stock_k_range", label_visibility="collapsed",
                ) or "120日"
        n_tail = None if krange == "全部" else int(krange.replace("日", ""))
        full = kline.copy()
        w = full.tail(n_tail) if n_tail else full
        st.markdown(_kline_factstrip(w, up_h, down_h), unsafe_allow_html=True)
        up_dates = set(up_h["date"].astype(str)) if not up_h.empty else set()
        down_dates = set(down_h["date"].astype(str)) if not down_h.empty else set()
        fig = _kline_figure(full, n_tail, up_dates, down_dates)
        if fig is not None:
            with st.container(key="pc_stock_chart_box"):
                st.plotly_chart(
                    fig, width="stretch",
                    config={"displayModeBar": False, "displaylogo": False, "responsive": True},
                )

    # 历史涨跌停时间线
    section("历史涨跌停原因时间线", f"截至 {date_str} · 涨停原因历史 {up_status} · 跌停原因历史 {down_status}")
    all_events = pd.concat([up_h, down_h], ignore_index=True) if (not up_h.empty or not down_h.empty) else pd.DataFrame()
    if not all_events.empty:
        all_events["date"] = all_events["date"].astype(str)
        all_events = all_events.sort_values("date", ascending=False).reset_index(drop=True)
    with st.container(key="pc_stock_tl_tools"):
        c1, c2, c3 = st.columns([1.7, 1.1, 1.3], vertical_alignment="center")
        with c1:
            kind_filter = st.segmented_control(
                "类型", ["全部", "涨停", "跌停"], default="全部",
                key="pc_stock_tl_kind", label_visibility="collapsed",
            ) or "全部"
        with c2:
            multi_only = st.toggle("仅看多板 / 连续", value=False, key="pc_stock_tl_multi")
        with c3:
            pass
    flt = all_events.copy()
    if not flt.empty:
        if kind_filter != "全部":
            flt = flt[flt["kind"] == kind_filter]
        if multi_only:
            flt = flt[pd.to_numeric(flt["streak"], errors="coerce").fillna(1) >= 2]
    if flt.empty:
        empty("该筛选下暂无涨跌停记录")
    else:
        st.markdown(_timeline_html(flt, max_rows=15), unsafe_allow_html=True)
        if len(flt) > 15:
            with st.expander(f"查看全部 {len(flt)} 条记录"):
                view = flt[["date", "kind", "name", "streak", "reason", "first_time", "last_time"]].copy()
                view = view.rename(columns={
                    "date": "日期", "kind": "类型", "name": "简称", "streak": "连板/连续",
                    "reason": "原因", "first_time": "首次时间", "last_time": "最终时间",
                })
                st.dataframe(view, width="stretch", hide_index=True,
                             height=min(520, 38 * (len(view) + 1) + 8))
        export = flt[["date", "kind", "name", "streak", "reason", "first_time", "last_time"]].copy()
        export = export.rename(columns={
            "date": "日期", "kind": "类型", "name": "简称", "streak": "连板/连续",
            "reason": "原因", "first_time": "首次时间", "last_time": "最终时间",
        })
        st.download_button(
            "下载该股涨跌停记录 CSV",
            data=export.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"{selected}_{name}_涨跌停记录_{date_str}.csv",
            mime="text/csv", key=f"pc_stock_dl_{selected}_{date_str}",
        )

    # 概念与原因基因
    section("所属概念与涨停原因基因", "概念标签来自 HF metadata/所属概念.csv · 原因词频来自历史涨跌停原因")
    up_tokens = _reason_token_counts(up_h, top_n=10)
    down_tokens = _reason_token_counts(down_h, top_n=8)
    c1, c2 = st.columns([1.15, 1], gap="medium")
    with c1:
        st.markdown(_concepts_html(concept_list, industry, hist_reason, library_ok=bool(concepts is not None and not concepts.empty)), unsafe_allow_html=True)
    with c2:
        st.markdown(_reason_dna_html(up_tokens, down_tokens), unsafe_allow_html=True)

    note(
        "<b>版本说明：</b>个股档案 v2 已接入历史日 K + 成交额（HF metadata/stock_daily 分片，未复权原始收盘价）、"
        "当日收盘快照、历史涨停/跌停原因时间线、连板/连续记录、所属概念与原因词频。"
        "历史统计截至所选交易日；涨跌停标记按历史原因表；若所选日期停牌或缺少快照，历史记录与概念仍会展示。"
    )
