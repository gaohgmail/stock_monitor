# -*- coding: utf-8 -*-
"""手机端复盘页面（初版）。

数据统一从 HuggingFace 数据仓按需拉取（复用现有 hf_sync / 数据层），
GitHub 仓库只放代码；页面按手机单列卡片布局，不依赖桌面端宽屏表格。
"""
import html
import io
import re
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.service_layer import market_service
from modules import subthemes
from modules.limit_structure import build_limit_data, load_market
from tools.config import SENTIMENT_TREND_PATH
from tools.data_loader import get_trade_dates
from tools.date_utils import ensure_datetime

DESKTOP_URL = "https://stockmonitor-888.streamlit.app"
PAGES_URL = "https://gaohgmail.github.io/stock_monitor/"
LOCAL_PAGES_URL = "https://gaohgmail.github.io/stock_monitor/local.html"


# ==================== 通用格式化 / HTML ====================

def _e(value):
    return html.escape(str(value if value is not None else ""))


def _is_na(value):
    try:
        return value is None or (isinstance(value, float) and np.isnan(value)) or pd.isna(value)
    except Exception:
        return value is None


def _num(value, digits=1, unit="", signed=False):
    if _is_na(value):
        return "—"
    try:
        v = float(value)
    except Exception:
        return "—"
    fmt = f"{{:{'+' if signed else ''}.{digits}f}}"
    return fmt.format(v) + unit


def _pct(value, digits=2, signed=False):
    if _is_na(value):
        return "—"
    return _num(value, digits=digits, unit="%", signed=signed)


def _intval(value, default=0):
    try:
        if _is_na(value):
            return default
        return int(float(value))
    except Exception:
        return default


def _tone(value):
    try:
        v = float(value)
    except Exception:
        return "flat"
    if v > 0:
        return "up"
    if v < 0:
        return "down"
    return "flat"


def _short_date(date_str):
    return str(date_str)[5:] if len(str(date_str)) >= 10 else str(date_str)


def _card(title, value_html, sub_html="", tone=""):
    return (
        '<div class="m-card">'
        f'<div class="m-card-title">{_e(title)}</div>'
        f'<div class="m-card-value {tone}">{value_html}</div>'
        f'<div class="m-card-sub">{sub_html}</div>'
        '</div>'
    )


def _grid(cards):
    st.markdown('<div class="m-grid">' + "".join(cards) + "</div>", unsafe_allow_html=True)


def _section(title, sub=""):
    s = f'<div class="m-section-sub">{sub}</div>' if sub else ""
    st.markdown(f'<div class="m-section"><div class="m-section-title">{_e(title)}</div>{s}</div>',
                unsafe_allow_html=True)


def _empty(text):
    st.markdown(f'<div class="m-empty">{_e(text)}</div>', unsafe_allow_html=True)


# ==================== 数据加载（缓存） ====================

def _read_github_sentiment_table():
    """读取 GitHub 仓库内的情绪总表快照（与桌面端同源）。"""
    try:
        if SENTIMENT_TREND_PATH.exists() and SENTIMENT_TREND_PATH.stat().st_size > 0:
            df = pd.read_csv(SENTIMENT_TREND_PATH, dtype={"日期": str})
            if df is not None and not df.empty:
                df = df.copy()
                df["日期"] = df["日期"].astype(str).str[:10]
                return df
    except Exception:
        pass
    return pd.DataFrame()


def _read_hf_sentiment_history():
    """HF 兜底一：读取 HF 数据仓「情绪总表历史版本」的最新快照。"""
    try:
        from tools.hf_sync import HF_DATASET, HF_ENDPOINT, remote_files
        files = [
            f for f in remote_files()
            if f.startswith("情绪总表历史版本/daily_sentiment_trend_") and f.endswith(".csv")
        ]
        if not files:
            return pd.DataFrame()
        rel = sorted(files)[-1]
        url = (f"{HF_ENDPOINT}/datasets/{HF_DATASET}/resolve/main/"
               f"{urllib.parse.quote(rel, safe='/')}")
        req = urllib.request.Request(url, headers={"User-Agent": "stock-monitor-mobile/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            df = pd.read_csv(io.BytesIO(resp.read()), dtype={"日期": str})
        if df is not None and not df.empty and "日期" in df.columns:
            df = df.copy()
            df["日期"] = df["日期"].astype(str).str[:10]
            return df
    except Exception:
        pass
    return pd.DataFrame()


def _compute_sentiment_from_hf(date_str, trend_days=15):
    """HF 兜底二：当 GitHub 快照与 HF 历史表都缺该日期时，用 HF raw 即时计算。"""
    try:
        from modules.analyzer_market_1 import calculate_derivatives, process_single_date
        all_dates = [d.strftime("%Y-%m-%d") for d in get_trade_dates(count=400)]
        window = [d for d in all_dates if d <= date_str][-trend_days:]
        if date_str not in window:
            window.append(date_str)
        window = sorted(set(window))[-trend_days:]
        rows = []
        for d in window:
            try:
                row = process_single_date(datetime.strptime(d, "%Y-%m-%d"))
            except Exception:
                row = None
            if row:
                rows.append(row)
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows).sort_values("日期", key=lambda x: pd.to_datetime(x))
        df = calculate_derivatives(df)
        if "_raw_date" in df.columns:
            df = df.drop(columns=["_raw_date"])
        df["日期"] = df["日期"].astype(str).str[:10]
        return df.sort_values("日期")
    except Exception:
        return pd.DataFrame()


def _slice_sentiment(df, date_str, trend_days=15):
    if df is None or df.empty or "日期" not in df.columns:
        return pd.DataFrame(), None
    all_dates = sorted(df["日期"].dropna().astype(str).str[:10].unique().tolist())
    window = [d for d in all_dates if d <= date_str][-trend_days:]
    if not window:
        return pd.DataFrame(), None
    part = df[df["日期"].astype(str).str[:10].isin(window)].copy().sort_values("日期")
    records = part.to_dict("records")
    selected = next((r for r in records if str(r.get("日期")) == date_str), None)
    return part, selected


@st.cache_data(ttl=900, show_spinner=False)
def load_overview(date_str, trend_days=15):
    """与桌面端同源：GitHub 情绪总表快照；失败/缺日期时用 HF 历史表与 HF raw 兜底。"""
    df = _read_github_sentiment_table()
    part, selected = _slice_sentiment(df, date_str, trend_days)
    if selected is not None:
        return {"row": selected, "rows": part.to_dict("records"), "source": "GitHub 情绪总表"}

    # GitHub 快照缺失该日期：先看 HF 情绪总表历史版本
    hf_df = _read_hf_sentiment_history()
    part, selected = _slice_sentiment(hf_df, date_str, trend_days)
    if selected is not None:
        return {"row": selected, "rows": part.to_dict("records"), "source": "HF 情绪总表历史版本"}

    # 仍缺：用 HF raw 即时计算所选日期及趋势窗口
    calc_df = _compute_sentiment_from_hf(date_str, trend_days)
    part, selected = _slice_sentiment(calc_df, date_str, trend_days)
    if selected is not None:
        return {"row": selected, "rows": part.to_dict("records"), "source": "HF raw 实时计算"}
    records = part.to_dict("records") if not part.empty else []
    return {"row": None, "rows": records, "source": "未取到数据"}

@st.cache_data(ttl=300, show_spinner=False)
def load_limit(date_str, exclude_st=False):
    return build_limit_data(date_str, exclude_st=exclude_st)


@st.cache_data(ttl=600, show_spinner=False)
def load_theme(date_str, window=10):
    resp = subthemes.analyze(date_str, window=window, mode="main")
    wf = subthemes.daily_wordfreq(date_str) if not resp.get("hint") else {}
    return resp, wf


@st.cache_data(ttl=600, show_spinner=False)
def load_theme_dates():
    return subthemes.available_dates(limit=250)


@st.cache_data(ttl=600, show_spinner=False)
def load_stock_market(date_str):
    m = load_market(date_str, stage="收盘")
    if m.empty:
        return m
    for c in ["价格", "昨收盘", "开盘价", "最高价", "最低价", "涨跌幅", "金额",
              "换手率", "振幅", "流通市值", "总市值", "量比"]:
        if c in m.columns:
            m[c] = pd.to_numeric(m[c], errors="coerce")
    return m


# ==================== 总览 ====================

def _row_value(row, key):
    if not row:
        return None
    return row.get(key)


def _overview_cards(row, prev, stage):
    cards = []
    total = row.get(f"{stage}_总额")
    total_prev = prev.get(f"{stage}_总额") if prev else None
    delta_amt = (total - total_prev) if (not _is_na(total) and not _is_na(total_prev)) else None
    sub_parts = []
    if stage == "收盘":
        sub_parts.append(f"沪 {_num(row.get('收盘_上海额'), 0)}亿 · 创 {_num(row.get('收盘_创业额'), 0)}亿")
    else:
        sub_parts.append(f"沪 {_num(row.get('竞价_上海额'), 0)}亿 · 创 {_num(row.get('竞价_创业额'), 0)}亿")
    if delta_amt is not None:
        pct = (delta_amt / total_prev * 100) if total_prev else None
        sub_parts.append(f"环比 {_num(delta_amt, 0, '亿', signed=True)}（{_pct(pct, 1, signed=True)}）")
    cards.append(_card(f"{stage}成交额", _num(total, 1, "亿"), "<br>".join(sub_parts)))

    ratio = row.get(f"{stage}_全场涨跌比")
    ratio_tone = "up" if (not _is_na(ratio) and float(ratio) >= 1) else "down"
    cards.append(_card(
        f"{stage}涨跌比",
        _num(ratio, 2),
        f"上涨 {_num(row.get(f'{stage}_上涨'), 0)} · 下跌 {_num(row.get(f'{stage}_下跌'), 0)}",
        ratio_tone,
    ))

    up_n = row.get(f"{stage}_涨停")
    down_n = row.get(f"{stage}_跌停")
    up_d = row.get(f"{stage}_涨停_diff")
    down_d = row.get(f"{stage}_跌停_diff")
    up_tone = "up" if (not _is_na(up_n)) else "flat"
    cards.append(_card(
        "涨停 / 跌停",
        f'<span class="up">{_num(up_n, 0)}</span><span class="m-slash">/</span>'
        f'<span class="down">{_num(down_n, 0)}</span>',
        f"较昨日 {_num(up_d, 0, signed=True)} / {_num(down_d, 0, signed=True)}",
    ))

    strong = row.get(f"{stage}_强力")
    weak = row.get(f"{stage}_极弱")
    cards.append(_card(
        "强势 / 弱势",
        f'<span class="up">{_num(strong, 0)}</span><span class="m-slash">/</span>'
        f'<span class="down">{_num(weak, 0)}</span>',
        "涨跌幅 ≥7% / ≤-7%",
    ))

    cards.append(_card(
        f"{stage}前15占比",
        _pct(row.get(f"{stage}_前15占比"), 1),
        "成交额 Top15 集中度",
    ))

    cards.append(_card(
        f"{stage}上证",
        _pct(row.get(f"{stage}_上证涨跌幅"), 2, signed=True),
        f"深证 {_pct(row.get(f'{stage}_深证涨跌幅'), 2, signed=True)} · "
        f"创业 {_pct(row.get(f'{stage}_创业涨跌幅'), 2, signed=True)}",
        _tone(row.get(f"{stage}_上证涨跌幅")),
    ))
    return cards


def _yangjia_html(row, prev, stage):
    def metric(label, key):
        val = row.get(key) if row else None
        d = None
        if prev and not _is_na(val) and not _is_na(prev.get(key)):
            try:
                d = float(val) - float(prev.get(key))
            except Exception:
                d = None
        sub = f'<span class="m-kv-delta">{_num(d, 2, "pp", signed=True)}</span>' if d is not None else ""
        return (
            f'<div class="m-kv"><span class="m-kv-label">{_e(label)}</span>'
            f'<span class="m-kv-right"><b class="{_tone(val)}">{_pct(val, 2, signed=True)}</b>{sub}</span></div>'
        )

    core_prefix = f"{stage}_核心"
    monster_prefix = f"{stage}_妖股"
    if stage == "收盘":
        core_inner = (
            metric("赚钱", f"{core_prefix}赚钱")
            + metric("承接", f"{core_prefix}承接")
            + metric("溢价", f"{core_prefix}溢价")
        )
        monster_inner = (
            metric("赚钱", f"{monster_prefix}赚钱")
            + metric("承接", f"{monster_prefix}承接")
            + metric("溢价", f"{monster_prefix}溢价")
        )
    else:
        core_inner = metric("溢价", f"{core_prefix}溢价")
        monster_inner = metric("溢价", f"{monster_prefix}溢价")
    return (
        '<div class="m-grid">'
        f'<div class="m-card"><div class="m-card-title">核心 · 成交额Top15</div>{core_inner}</div>'
        f'<div class="m-card"><div class="m-card-title">妖股 · 涨幅Top20</div>{monster_inner}</div>'
        '</div>'
    )


def render_overview(date_str):
    with st.spinner("正在加载情绪总表..."):
        data = load_overview(date_str)
    rows = data.get("rows") or []
    row = data.get("row")
    if not row:
        _empty(f"{date_str} 暂无行情数据（可能非交易日或行情尚未更新）")
        return

    idx = next((i for i, r in enumerate(rows) if str(r.get("日期")) == date_str), len(rows) - 1)
    prev = rows[idx - 1] if idx > 0 else None
    st.caption(f"数据源：{data.get('source', 'GitHub 情绪总表')}")

    stage = st.segmented_control(
        "阶段", ["收盘", "竞价"], default="收盘", key="mob_ov_stage",
        label_visibility="collapsed",
    ) or "收盘"

    _grid(_overview_cards(row, prev, stage))

    _section("养家心法", "赚钱=收盘/昨收 · 承接=收盘/开盘 · 溢价=开盘/昨收；环比为日度差值")
    st.markdown(_yangjia_html(row, prev, stage), unsafe_allow_html=True)

    _section(f"{stage}趋势", f"近 {len(rows)} 个交易日 · 与桌面版同源（GitHub 情绪总表）")
    metric = st.segmented_control(
        "趋势指标", ["涨跌比", "成交额"], default="涨跌比", key="mob_ov_trend",
        label_visibility="collapsed",
    ) or "涨跌比"
    col = f"{stage}_全场涨跌比" if metric == "涨跌比" else f"{stage}_总额"
    trend = pd.DataFrame([
        {"日期": str(r.get("日期")), "值": r.get(col)}
        for r in rows if not _is_na(r.get(col))
    ])
    if trend.empty:
        _empty(f"暂无{stage}{metric}趋势数据")
        return

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=[_short_date(d) for d in trend["日期"]],
        y=trend["值"].astype(float),
        mode="lines+markers",
        line=dict(color="#2563eb", width=2.4),
        marker=dict(size=5, color="#2563eb"),
        hovertemplate=("%{x}<br>" + metric + "：%{y:.2f}<extra></extra>"),
    ))
    if metric == "涨跌比":
        fig.add_hline(y=1, line_dash="dot", line_color="#94a3b8", line_width=1)
    fig.update_layout(
        height=220,
        margin=dict(l=4, r=8, t=8, b=4),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(showgrid=False, tickfont=dict(size=10), fixedrange=True),
        yaxis=dict(gridcolor="#eef2f7", tickfont=dict(size=10), zeroline=False),
        hovermode="x unified",
        showlegend=False,
    )
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


# ==================== 涨停 ====================

def _limit_overview_cards(ov):
    ov = ov or {}
    up, down = ov.get("up_count"), ov.get("down_count")
    cards = [
        _card(
            "收盘涨停", _num(up, 0, "只"),
            f"较昨日 {_num(ov.get('up_delta'), 0, signed=True)} 只",
            "up" if (not _is_na(up)) else "flat",
        ),
        _card(
            "收盘跌停", _num(down, 0, "只"),
            f"较昨日 {_num(ov.get('down_delta'), 0, signed=True)} 只",
            "down" if (not _is_na(down)) else "flat",
        ),
        _card(
            "最高板 / 连板", f'{_num(ov.get("max_board"), 0)}<span class="m-unit">板</span> / {_num(ov.get("multi_board"), 0)}',
            f"首板 {_num(ov.get('first_board'), 0)} 只 · 一字 {_num(ov.get('one_word'), 0)} 只",
        ),
        _card(
            "涨跌停比", _num(ov.get("ratio"), 2),
            f"昨日涨停 {_num(ov.get('up_prev'), 0)} · 跌停 {_num(ov.get('down_prev'), 0)}",
        ),
    ]
    return cards


def _ladder_html(ladder):
    if not ladder:
        return '<div class="m-empty">暂无连板梯队</div>'
    out = ['<div class="m-ladder">']
    for level in ladder:
        stocks = level.get("stocks") or []
        if not stocks:
            continue
        out.append(
            f'<div class="m-ladder-head"><span class="m-ladder-board">{_e(level.get("label"))}</span>'
            f'<span>{len(stocks)} 只</span></div>'
        )
        for s in stocks:
            tags = []
            if s.get("one_word"):
                tags.append('<span class="m-tag m-tag-red">一字</span>')
            if s.get("late"):
                tags.append('<span class="m-tag">尾盘</span>')
            reason = _e(s.get("reason") or "—")
            out.append(
                '<div class="m-ladder-stock">'
                f'<div class="m-ladder-top"><b>{_e(s.get("name"))}</b>'
                f'<span>{_e(s.get("code"))}</span></div>'
                f'<div class="m-stock-mid">'
                f'<span>封单 {_num(s.get("lock"), 2, "亿")}</span>'
                f'<span>成交 {_num(s.get("amount"), 2, "亿")}</span>'
                f'{"".join(tags)}</div>'
                f'<div class="m-reason">{reason}</div>'
                '</div>'
            )
    out.append("</div>")
    return "".join(out)


def _close_stock_cards(df):
    if df.empty:
        return '<div class="m-empty">没有符合条件的涨停股</div>'
    out = ['<div class="m-list">']
    for _, r in df.iterrows():
        name = re.sub(r"\s+", "", str(r.get("股票简称") or ""))
        code = str(r.get("股票代码") or "").replace("sh", "").replace("sz", "")
        board = _intval(r.get("连续涨停天数"))
        tag = "首板" if board <= 1 else f"{board}连板"
        if _is_na(r.get("连续涨停天数")):
            tag = "涨停"
        chg = pd.to_numeric(r.get("收盘涨幅"), errors="coerce")
        lock = pd.to_numeric(r.get("封单额(亿)"), errors="coerce")
        amount = pd.to_numeric(r.get("金额(亿)"), errors="coerce")
        first_t = str(r.get("首次涨停时间") or "—")[:5]
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{_e(name)}</span><span class="m-code">{_e(code)}</span>'
            f'<span class="m-tag m-tag-red">{_e(tag)}</span></div>'
            f'<div class="m-lock">封单 {_num(lock, 2)}亿</div>'
            '</div>'
            '<div class="m-stock-mid">'
            f'<span class="up">{_pct(chg, 2, signed=True)}</span>'
            f'<span>成交 {_num(amount, 2)}亿</span><span>首封 {_e(first_t)}</span>'
            '</div>'
            f'<div class="m-reason">{_e(r.get("涨停原因类别") or "—")}</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def _auction_cards(df):
    if df.empty:
        return '<div class="m-empty">暂无竞价涨停数据</div>'
    out = ['<div class="m-list">']
    for _, r in df.iterrows():
        name = re.sub(r"\s+", "", str(r.get("股票简称") or ""))
        code = str(r.get("股票代码") or "").replace("sh", "").replace("sz", "")
        board = pd.to_numeric(r.get("连续涨停天数"), errors="coerce")
        tag = "竞价涨停" if _is_na(board) or float(board) <= 1 else f"{_intval(board)}连板"
        chg = pd.to_numeric(r.get("竞价涨幅"), errors="coerce")
        lock = pd.to_numeric(r.get("封单额(亿)"), errors="coerce")
        amount = pd.to_numeric(r.get("金额(亿)"), errors="coerce")
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{_e(name)}</span><span class="m-code">{_e(code)}</span>'
            f'<span class="m-tag m-tag-red">{_e(tag)}</span></div>'
            f'<div class="m-lock">封单 {_num(lock, 2)}亿</div>'
            '</div>'
            '<div class="m-stock-mid">'
            f'<span class="up">{_pct(chg, 2, signed=True)}</span>'
            f'<span>成交 {_num(amount, 2)}亿</span>'
            '</div>'
            f'<div class="m-reason">{_e(r.get("涨停原因类别") or "—")}</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def _down_cards(df):
    if df.empty:
        return '<div class="m-empty">暂无跌停数据</div>'
    d = df.copy().sort_values("封单额(亿)", ascending=False, na_position="last") if "封单额(亿)" in df.columns else df
    out = ['<div class="m-list">']
    for _, r in d.head(20).iterrows():
        name = re.sub(r"\s+", "", str(r.get("股票简称") or ""))
        code = str(r.get("股票代码") or "").replace("sh", "").replace("sz", "")
        days = pd.to_numeric(r.get("连续跌停天数"), errors="coerce")
        tag = f"{_intval(days)}连跌停" if not _is_na(days) and float(days) >= 2 else "跌停"
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{_e(name)}</span><span class="m-code">{_e(code)}</span>'
            f'<span class="m-tag m-tag-green">{_e(tag)}</span></div>'
            f'<div class="m-lock">封单 {_num(pd.to_numeric(r.get("封单额(亿)"), errors="coerce"), 2)}亿</div>'
            '</div>'
            '<div class="m-stock-mid">'
            f'<span class="down">{_pct(pd.to_numeric(r.get("收盘跌幅"), errors="coerce"), 2, signed=True)}</span>'
            f'<span>市值 {_num(pd.to_numeric(r.get("市值(亿)"), errors="coerce"), 1)}亿</span>'
            '</div>'
            f'<div class="m-reason">{_e(r.get("跌停原因类型") or "—")}</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def render_limit(date_str):
    exclude_st = st.toggle("去除 ST / *ST", value=False, key="mob_zt_ex_st")
    with st.spinner("正在加载涨停数据（HF 按需拉取）..."):
        data = load_limit(date_str, exclude_st)
    if data.get("hint"):
        _empty(data["hint"])
        return
    if data.get("stage_hint"):
        st.info(data["stage_hint"])
    st.caption("数据源：HuggingFace raw · 收盘/竞价行情与涨跌停")

    _grid(_limit_overview_cards(data.get("overview")))

    ladder = data.get("ladder") or []
    _section("连板梯队", "按板数从高到低分组；仅展示 2 板及以上")
    st.markdown(_ladder_html(ladder), unsafe_allow_html=True)

    close_df = data.get("close")
    if close_df is None:
        close_df = pd.DataFrame()
    _section("涨停明细", f"共 {len(close_df)} 只 · 按封单额排序 · 点击下方「显示更多」逐步加载")
    flt = st.segmented_control(
        "涨停筛选", ["全部", "首板", "2板", "3板+"], default="全部",
        key="mob_zt_filter", label_visibility="collapsed",
    ) or "全部"
    query = st.text_input(
        "搜索涨停股", placeholder="搜索名称 / 代码", key="mob_zt_search",
        label_visibility="collapsed",
    )

    view = close_df.copy()
    if not view.empty and "连续涨停天数" in view.columns:
        boards = pd.to_numeric(view["连续涨停天数"], errors="coerce").fillna(0)
        if flt == "首板":
            view = view[boards <= 1]
        elif flt == "2板":
            view = view[boards == 2]
        elif flt == "3板+":
            view = view[boards >= 3]
    q = str(query or "").strip().lower()
    if q and not view.empty:
        name_s = view.get("股票简称", pd.Series("", index=view.index)).astype(str).str.lower()
        code_s = view.get("股票代码", pd.Series("", index=view.index)).astype(str).str.lower()
        view = view[name_s.str.contains(re.escape(q), na=False) | code_s.str.contains(re.escape(q), na=False)]
    if not view.empty and "封单额(亿)" in view.columns:
        view = view.assign(_lock=pd.to_numeric(view["封单额(亿)"], errors="coerce").fillna(-1))
        view = view.sort_values("_lock", ascending=False).drop(columns=["_lock"])

    sig = f"{date_str}|{flt}|{q}"
    if st.session_state.get("mob_zt_sig") != sig:
        st.session_state["mob_zt_sig"] = sig
        st.session_state["mob_zt_limit"] = 20
    limit_n = int(st.session_state.get("mob_zt_limit", 20))
    shown = view.head(limit_n)
    st.markdown(_close_stock_cards(shown), unsafe_allow_html=True)
    remain = max(len(view) - len(shown), 0)
    if remain > 0:
        if st.button(f"显示更多（剩余 {remain} 只）", key="mob_zt_more", width="stretch"):
            st.session_state["mob_zt_limit"] = limit_n + 20
            st.rerun()
    elif len(view) > 0:
        st.caption(f"已显示全部 {len(view)} 只")

    auction_df = data.get("auction")
    if auction_df is not None and not auction_df.empty:
        with st.expander(f"竞价涨停 · {len(auction_df)} 只"):
            if "封单额(亿)" in auction_df.columns:
                auction_df = auction_df.assign(
                    _lock=pd.to_numeric(auction_df["封单额(亿)"], errors="coerce").fillna(-1)
                ).sort_values("_lock", ascending=False).drop(columns=["_lock"])
            st.markdown(_auction_cards(auction_df.head(20)), unsafe_allow_html=True)

    down_df = data.get("close_down")
    if down_df is not None and not down_df.empty:
        with st.expander(f"跌停明细 · {len(down_df)} 只（展示前 20）"):
            st.markdown(_down_cards(down_df), unsafe_allow_html=True)


# ==================== 题材 ====================

def _resolve_theme_date(date_str):
    try:
        avail = load_theme_dates()
        has = {x["date"] for x in avail if x.get("has_limit")}
        if date_str in has:
            return date_str, False
        prior = [d for d in sorted(has) if d <= date_str]
        eff = prior[-1] if prior else (max(has) if has else date_str)
        return eff, eff != date_str
    except Exception:
        return date_str, False


def _mainline_banner(resp):
    meta = resp.get("meta") or {}
    mainline = meta.get("mainline") or []
    if mainline:
        names = "、".join(mainline)
        return (
            '<div class="m-banner m-banner-red"><b>主线判定：</b>'
            f'{_e(names)}<div class="m-banner-note">四条件同时成立：厚度居首 · 窗口全勤 · 梯队成立 · '
            f'当日占比 ≥ {_num(meta.get("share_threshold"), 0)}%</div></div>'
        )
    return (
        '<div class="m-banner m-banner-yellow"><b>当前无同时满足四条件的主线</b>'
        '<div class="m-banner-note">厚度居首 · 窗口全勤 · 梯队成立 · 当日占比 ≥ 20%</div></div>'
    )


def _big_bars_html(bigs):
    if not bigs:
        return '<div class="m-empty">暂无大类汇总</div>'
    mx = max([float(b.get("count") or 0) for b in bigs] or [1]) or 1
    out = ['<div class="m-bars">']
    for b in bigs:
        cnt = float(b.get("count") or 0)
        width = max(4.0, cnt / mx * 100)
        out.append(
            '<div class="m-bar-row">'
            f'<div class="m-bar-label"><span>{_e(b.get("big"))}</span>'
            f'<span class="m-bar-num">{int(cnt)} 例 · {_pct(b.get("share"), 1)}</span></div>'
            f'<div class="m-bar-track"><div class="m-bar-fill" style="width:{width:.1f}%"></div></div>'
            f'<div class="m-bar-sub">今日 {int(b.get("today") or 0)} 只 · 2板+ {int(b.get("two_plus") or 0)} · '
            f'最高 {int(b.get("max_board") or 0)} 板 · 活跃 {int(b.get("active_days") or 0)} 日</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def _chips_html(items, prefix="", suffix="", cls=""):
    if not items:
        return '<div class="m-empty">暂无数据</div>'
    out = ['<div class="m-chips">']
    for item in items:
        out.append(
            f'<span class="m-chip {cls}">{_e(item.get("term") or item.get("label") or "")}'
            f'{prefix}{_e(item.get("count", ""))}{suffix}</span>'
        )
    out.append("</div>")
    return "".join(out)


def _subs_cards_html(subs):
    if not subs:
        return '<div class="m-empty">暂无小类数据</div>'
    out = ['<div class="m-list">']
    for s in subs:
        cond = s.get("conditions") or {}
        checks = "".join(
            f'<span class="m-cond {"ok" if cond.get(k) else "no"}">'
            f'{"✓" if cond.get(k) else "✗"} {lbl}</span>'
            for k, lbl in [("thickness", "厚度"), ("activity", "活跃"), ("height", "高度"), ("share", "占比")]
        )
        today_stocks = s.get("today_stocks") or []
        today_txt = "、".join(
            f'{x.get("name")}{"(" + str(_intval(x.get("lbc"))) + "板)" if _intval(x.get("lbc")) >= 2 else ""}'
            for x in today_stocks[:10]
        ) or "—"
        leaders = s.get("leaders") or []
        leader_txt = "、".join(
            f'{x.get("name")}({_intval(x.get("lbc"))}板,{str(x.get("date"))[5:]})' for x in leaders[:4]
        ) or "—"
        main_tag = '<span class="m-tag m-tag-red">主线</span>' if s.get("mainline") else ""
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{_e(s.get("sub"))}</span>{main_tag}</div>'
            f'<div class="m-lock">{int(s.get("total") or 0)} 例</div>'
            '</div>'
            '<div class="m-stock-mid">'
            f'<span>大类 {_e(s.get("big"))}</span>'
            f'<span>今日 {int(s.get("today") or 0)} 只（{_pct(s.get("today_share"), 1)}）</span>'
            f'<span>2板+ {int(s.get("two_plus") or 0)}</span>'
            f'<span>最高 {int(s.get("max_board") or 0)} 板</span>'
            '</div>'
            f'<div class="m-cond-row">{checks}</div>'
            f'<div class="m-reason">今日：{_e(today_txt)}</div>'
            f'<div class="m-reason m-reason-muted">连板代表：{_e(leader_txt)}</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def render_theme(date_str):
    eff, fallback = _resolve_theme_date(date_str)
    if fallback:
        st.warning(f"{date_str} 无收盘涨跌停数据，已自动使用最近有数据交易日 {eff}")

    window_label = st.segmented_control(
        "回看窗口", ["5日", "10日", "15日", "20日"], default="10日",
        key="mob_theme_window", label_visibility="collapsed",
    ) or "10日"
    try:
        window = int(window_label.replace("日", ""))
    except Exception:
        window = 10

    with st.spinner("正在计算题材结构（HF 按需拉取）..."):
        resp, wf = load_theme(eff, window)
    if not resp or resp.get("hint"):
        _empty((resp or {}).get("hint") or "暂无题材结构数据")
        return

    meta = resp.get("meta") or {}
    st.markdown(_mainline_banner(resp), unsafe_allow_html=True)
    st.caption(
        f"数据源：HuggingFace raw · 窗口内收盘涨跌停 ｜ 统计日期 {meta.get('as_of')} · "
        f"窗口 {window} 个交易日 · 涨停例次 {meta.get('total_limit_rows')} · "
        f"去重个股 {meta.get('dedup_stocks')} · 归类覆盖率 {meta.get('coverage')}%"
    )

    _section("大类汇总", f"窗口 {window} 日 · 主大类按涨停例次排序")
    st.markdown(_big_bars_html(resp.get("bigs") or []), unsafe_allow_html=True)
    cross = resp.get("cross_bigs") or []
    if cross:
        st.caption("横切标签（仅作温度读数，不参与主线判定）")
        st.markdown(_chips_html(cross, prefix=" ", suffix=" 例", cls="m-chip-muted"), unsafe_allow_html=True)

    _section("当日涨跌停词频", f"{meta.get('as_of')} · 原始词条拆分、同票同词去重")
    up_terms = (wf or {}).get("up_terms") or []
    down_terms = (wf or {}).get("down_terms") or []
    st.markdown(
        '<div class="m-sub-label">涨停原因 Top12</div>'
        + _chips_html([{"term": t.get("term"), "count": t.get("count")} for t in up_terms[:12]],
                      prefix=" ", suffix=" 只", cls="m-chip-red"),
        unsafe_allow_html=True,
    )
    with st.expander(f"跌停原因 Top8 · 当日跌停 {(wf or {}).get('down_total', 0)} 只"):
        st.markdown(
            _chips_html([{"term": t.get("term"), "count": t.get("count")} for t in down_terms[:8]],
                        prefix=" ", suffix=" 只", cls="m-chip-green"),
            unsafe_allow_html=True,
        )

    subs = resp.get("subs") or []
    _section("主线四条件判定 · 小类", "展示窗口例次前 8 的小类；按厚度/活跃/高度/占比四项判定")
    st.markdown(_subs_cards_html(subs[:8]), unsafe_allow_html=True)

    thermos = resp.get("thermometers") or []
    if thermos:
        with st.expander("横切温度计"):
            rows = "".join(
                f'<div class="m-kv"><span class="m-kv-label">{_e(t.get("label"))}</span>'
                f'<span class="m-kv-right"><b>今日 {int(t.get("today") or 0)}</b>'
                f'<span class="m-kv-delta">窗口 {int(t.get("total") or 0)} 例</span></span></div>'
                for t in thermos
            )
            st.markdown(f'<div class="m-card">{rows}</div>', unsafe_allow_html=True)


# ==================== 个股 ====================

def _stock_summary_cards(df):
    total = float(df["金额"].sum(skipna=True) / 1e8) if "金额" in df.columns else 0.0
    chg = pd.to_numeric(df["涨跌幅"], errors="coerce") if "涨跌幅" in df.columns else pd.Series(dtype=float)
    up = int((chg > 0).sum())
    down = int((chg < 0).sum())
    ratio = (up / down) if down > 0 else None
    med = float(chg.median()) if not chg.dropna().empty else None
    cards = [
        _card("全市场成交额", _num(total, 0, "亿"), f"样本 {len(df)} 只"),
        _card("上涨 / 下跌", f'<span class="up">{up}</span><span class="m-slash">/</span>'
                             f'<span class="down">{down}</span>',
              f"涨跌比 {_num(ratio, 2)}"),
        _card("涨跌幅中位数", _pct(med, 2, signed=True), "全部个股（含 ST）", _tone(med)),
    ]
    return cards


def _stock_detail_html(r):
    def item(label, val, tone=""):
        return (
            f'<div class="m-detail-item"><span>{_e(label)}</span>'
            f'<b class="{tone}">{val}</b></div>'
        )
    chg = pd.to_numeric(pd.Series([r.get("涨跌幅")]), errors="coerce").iloc[0]
    items = [
        item("收盘价", _num(pd.to_numeric(r.get("价格"), errors="coerce"), 2)),
        item("涨跌幅", _pct(chg, 2, signed=True), _tone(chg)),
        item("成交额", _num(pd.to_numeric(r.get("金额"), errors="coerce") / 1e8, 2, "亿")),
        item("换手率", _num(pd.to_numeric(r.get("换手率"), errors="coerce"), 2, "%")),
        item("量比", _num(pd.to_numeric(r.get("量比"), errors="coerce"), 2)),
        item("振幅", _num(pd.to_numeric(r.get("振幅"), errors="coerce"), 2, "%")),
        item("总市值", _num(pd.to_numeric(r.get("总市值"), errors="coerce"), 1, "亿")),
        item("流通市值", _num(pd.to_numeric(r.get("流通市值"), errors="coerce"), 1, "亿")),
        item("最高 / 最低", f'{_num(pd.to_numeric(r.get("最高价"), errors="coerce"), 2)} / '
                            f'{_num(pd.to_numeric(r.get("最低价"), errors="coerce"), 2)}'),
        item("开盘 / 昨收", f'{_num(pd.to_numeric(r.get("开盘价"), errors="coerce"), 2)} / '
                            f'{_num(pd.to_numeric(r.get("昨收盘"), errors="coerce"), 2)}'),
    ]
    code = str(r.get("股票代码") or "")
    return (
        f'<div class="m-code-line">代码：{_e(code)}</div>'
        f'<div class="m-detail-grid">{"".join(items)}</div>'
    )


def render_stock(date_str):
    with st.spinner("正在加载个股榜单（HF 按需拉取）..."):
        m = load_stock_market(date_str)
    if m.empty:
        _empty(f"{date_str} 暂无收盘行情数据")
        return

    _grid(_stock_summary_cards(m))
    st.caption(f"数据源：HuggingFace raw · {date_str} 收盘行情")

    board = st.segmented_control(
        "榜单", ["成交额", "换手率", "涨幅", "跌幅"], default="成交额",
        key="mob_stock_board", label_visibility="collapsed",
    ) or "成交额"
    exclude_st = st.toggle("排除 ST", value=True, key="mob_stock_ex_st")
    q = st.text_input(
        "搜索个股", placeholder="搜索名称 / 代码", key="mob_stock_search",
        label_visibility="collapsed",
    )

    df = m.copy()
    if exclude_st and "股票简称" in df.columns:
        df = df[~df["股票简称"].astype(str).str.contains("ST", case=False, na=False)]
    if q and str(q).strip():
        qq = str(q).strip().lower()
        name_s = df.get("股票简称", pd.Series("", index=df.index)).astype(str).str.lower()
        code_s = df.get("股票代码", pd.Series("", index=df.index)).astype(str).str.lower()
        df = df[name_s.str.contains(re.escape(qq), na=False) | code_s.str.contains(re.escape(qq), na=False)]

    if board == "成交额":
        view = df[df["金额"].fillna(0) > 0].nlargest(15, "金额")
        title = "成交额 Top15"
    elif board == "换手率":
        view = df[df["换手率"].fillna(0) > 0].nlargest(10, "换手率")
        title = "换手率 Top10"
    elif board == "涨幅":
        view = df[df["涨跌幅"].notna()].nlargest(15, "涨跌幅")
        title = "涨幅 Top15"
    else:
        view = df[df["涨跌幅"].notna()].nsmallest(15, "涨跌幅")
        title = "跌幅 Top15"

    _section(title, f"{date_str} 收盘 · 共 {len(view)} 只 · 点击个股展开详情")
    if view.empty:
        _empty("没有符合条件的个股")
        return

    for i, (_, r) in enumerate(view.iterrows(), start=1):
        name = re.sub(r"\s+", "", str(r.get("股票简称") or ""))
        code = str(r.get("股票代码") or "")
        chg = pd.to_numeric(pd.Series([r.get("涨跌幅")]), errors="coerce").iloc[0]
        amt = pd.to_numeric(pd.Series([r.get("金额")]), errors="coerce").iloc[0] / 1e8
        label = f"{i}. {name}　{_pct(chg, 2, signed=True)}　{_num(amt, 2)}亿"
        with st.expander(label, expanded=False):
            st.markdown(_stock_detail_html(r), unsafe_allow_html=True)


# ==================== 更多 ====================

def render_more(date_str):
    _section("数据与说明", "手机版初版 · 4+1 页面结构")
    st.markdown(
        '<div class="m-info-card">'
        '<div class="m-info-row"><span>总览数据</span><b>GitHub 情绪总表（与桌面版一致）</b></div>'
        '<div class="m-info-row"><span>涨停/题材/个股</span><b>HuggingFace 数据仓</b></div>'
        '<div class="m-info-row"><span>数据仓</span><b>GAOH17/stock-monitor-data</b></div>'
        '<div class="m-info-row"><span>代码仓库</span><b>GitHub（仅代码）</b></div>'
        '<div class="m-info-row"><span>当前日期</span><b>' + _e(date_str) + '</b></div>'
        '<div class="m-info-note">总览读取 GitHub 情绪总表，缺失时用 HF 历史表/HF raw 兜底；涨停/题材/个股按需从 HF raw 行情拉取并在本机缓存；'
        '桌面深度页、涨停峰谷、题材深度分析等低频页面暂通过桌面版进入。</div>'
        '</div>',
        unsafe_allow_html=True,
    )

    _section("深度分析入口", "需要宽屏表格与下钻时打开桌面版")
    st.link_button("打开桌面深度版（Streamlit）", DESKTOP_URL, width="stretch")
    st.link_button("GitHub Pages 看板（旧页）", PAGES_URL, width="stretch")
    st.link_button("GitHub Pages 看板（新页）", LOCAL_PAGES_URL, width="stretch")

    _section("维护", "清除手机端 Streamlit 缓存后重新从 HF 拉取")
    if st.button("清除缓存并刷新", key="mob_clear_cache", width="stretch"):
        st.cache_data.clear()
        st.success("缓存已清除，正在刷新...")
        st.rerun()

    st.caption("手机版只做少页签、单列卡片与触控友好交互；数据口径与桌面端保持一致。")
