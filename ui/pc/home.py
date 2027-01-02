# -*- coding: utf-8 -*-
"""PC 研究台 · 复盘总览页。"""
from datetime import datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import ui.mobile_pages as mp
from ui.pc.common import (
    empty, esc, intval, is_na, kpi_card, kpi_grid, note, num, pct, pct_pill,
    section, signed_span, to_num, tone,
)


def _prev(row, key):
    if not row:
        return None
    return row.get(key)


def _fact_extract(row, prev, stage):
    bits = []
    total = to_num(row.get(f"{stage}_总额"))
    total_prev = to_num(prev.get(f"{stage}_总额")) if prev else np.nan
    diff = total - total_prev if not (np.isnan(total) or np.isnan(total_prev)) else None
    bits.append(f'<span class="tag">资金</span> 成交额 <b>{num(total, 0)}亿</b> {signed_span(diff, 0, "亿")}')
    ratio = to_num(row.get(f"{stage}_全场涨跌比"))
    ratio_prev = to_num(prev.get(f"{stage}_全场涨跌比")) if prev else np.nan
    rd = ratio - ratio_prev if not (np.isnan(ratio) or np.isnan(ratio_prev)) else None
    bits.append(
        f'涨跌比 <b>{num(ratio, 2)}</b> {signed_span(rd, 2)}'
        f'（涨 {num(row.get(f"{stage}_上涨"), 0)} / 跌 {num(row.get(f"{stage}_下跌"), 0)}）'
    )
    bits.append(
        f'涨停 <b class="up">{num(row.get(f"{stage}_涨停"), 0)}</b> / 跌停 '
        f'<b class="down">{num(row.get(f"{stage}_跌停"), 0)}</b>'
    )
    idx_bits = []
    for label, key in [("上证", "上证涨跌幅"), ("深证", "深证涨跌幅"),
                       ("创业", "创业涨跌幅"), ("科创50", "科创涨跌幅")]:
        val = row.get(f"{stage}_{key}")
        idx_bits.append(f'{label} <b class="{tone(val)}">{pct(val, 2, signed=True)}</b>')
    bits.append(f'<span class="tag">指数</span> ' + " · ".join(idx_bits))
    return '<div class="pc-factstrip">' + "".join(bits) + "</div>"


def _fund_cards(row, prev, stage):
    total = row.get(f"{stage}_总额")
    total_prev = _prev(prev, f"{stage}_总额")
    diff = to_num(total) - to_num(total_prev) if prev and not (is_na(total) or is_na(total_prev)) else None
    chg_pct = diff / to_num(total_prev) * 100 if (diff is not None and to_num(total_prev)) else None
    delta = f"环比 {signed_span(diff, 0, '亿')}"
    if chg_pct is not None:
        delta += f"（{signed_span(chg_pct, 1, '%')}）"
    sub_rows = []
    for label, col, diff_col in [
        ("沪", f"{stage}_上海额", f"{stage}_上海额_diff"),
        ("创", f"{stage}_创业额", f"{stage}_创业额_diff"),
        ("科", f"{stage}_科创额", f"{stage}_科创额_diff"),
    ]:
        v = row.get(col)
        if is_na(v):
            continue
        d = row.get(diff_col)
        if is_na(d) and prev and not is_na(_prev(prev, col)):
            d = to_num(v) - to_num(_prev(prev, col))
        d_html = signed_span(d, 0, "亿") if not is_na(d) else "—"
        sub_rows.append(
            f'<div class="pc-submrow"><span>{label} {num(v, 0, "亿")}</span>{d_html}</div>'
        )
    sub_html = '<div class="pc-subcap">分市场 · 较昨</div>' + "".join(sub_rows) if sub_rows else ""
    cards = [kpi_card(
        "成交额", f'{num(total, 0)}<span class="unit">亿</span>', delta,
        sub_html, pct_value=row.get(f"{stage}_成交额百分位"),
    )]

    top = row.get(f"{stage}_前15占比")
    top_prev = _prev(prev, f"{stage}_前15占比")
    top_diff = to_num(top) - to_num(top_prev) if prev and not (is_na(top) or is_na(top_prev)) else None
    cards.append(kpi_card(
        "前15成交占比", f'{pct(top, 1)}', f"较昨日 {signed_span(top_diff, 2, 'pp')}",
        "成交额 Top15 / 全市场", pct_value=row.get(f"{stage}_前15占比_pct"),
        extra_cls="hl",
    ))
    return cards


def _breadth_cards(row, prev, stage):
    ratio = row.get(f"{stage}_全场涨跌比")
    ratio_prev = _prev(prev, f"{stage}_全场涨跌比")
    ratio_diff = to_num(ratio) - to_num(ratio_prev) if prev and not (is_na(ratio) or is_na(ratio_prev)) else None
    ratio_cls = "up" if (not is_na(ratio) and float(ratio) >= 1) else "down"
    ratio_card = kpi_card(
        "全场涨跌比", num(ratio, 2), f"较昨日 {signed_span(ratio_diff, 2)}",
        f"上涨 {num(row.get(f'{stage}_上涨'), 0)} 家 / 下跌 {num(row.get(f'{stage}_下跌'), 0)} 家",
        ratio_cls, pct_value=row.get(f"{stage}_涨跌比_pct"), extra_cls="hl",
    )

    up_n, down_n = row.get(f"{stage}_涨停"), row.get(f"{stage}_跌停")
    up_d, down_d = row.get(f"{stage}_涨停_diff"), row.get(f"{stage}_跌停_diff")
    limit_val = (
        f'<span class="up">{num(up_n, 0)}</span><span class="slash">/</span>'
        f'<span class="down">{num(down_n, 0)}</span>'
    )
    limit_delta = (
        f'涨停 {signed_span(up_d, 0, "家")} &nbsp; 跌停 {signed_span(down_d, 0, "家", invert=True)}'
    )
    pcts = [pct_pill(row.get(f"{stage}_涨停数百分位"), "涨停"),
            pct_pill(row.get(f"{stage}_跌停数百分位"), "跌停")]
    limit_card = kpi_card(
        "涨停 / 跌停", limit_val, limit_delta, "涨停家数 / 跌停家数",
        extra_html='<div class="pc-kpi-pcts">' + "".join(pcts) + "</div>",
        extra_cls="hl",
    )

    strong, weak = row.get(f"{stage}_强力"), row.get(f"{stage}_极弱")
    strong_d, weak_d = row.get(f"{stage}_强力_diff"), row.get(f"{stage}_极弱_diff")
    strong_val = (
        f'<span class="up">{num(strong, 0)}</span><span class="slash">/</span>'
        f'<span class="down">{num(weak, 0)}</span>'
    )
    strong_delta = (
        f'强势 {signed_span(strong_d, 0, "家")}<br>弱势 {signed_span(weak_d, 0, "家", invert=True)}'
    )
    spcts = [pct_pill(row.get(f"{stage}_强力数百分位"), "强势"),
             pct_pill(row.get(f"{stage}_极弱数百分位"), "弱势")]
    strong_card = kpi_card(
        "强势 / 弱势", strong_val, strong_delta, "涨跌幅 ≥7% / ≤-7%",
        extra_html='<div class="pc-kpi-pcts">' + "".join(spcts) + "</div>",
    )

    core_val = row.get(f"{stage}_核心溢价")
    monster_val = row.get(f"{stage}_妖股溢价")
    core_d = to_num(core_val) - to_num(_prev(prev, f"{stage}_核心溢价")) if prev and not (is_na(core_val) or is_na(_prev(prev, f"{stage}_核心溢价"))) else None
    monster_d = to_num(monster_val) - to_num(_prev(prev, f"{stage}_妖股溢价")) if prev and not (is_na(monster_val) or is_na(_prev(prev, f"{stage}_妖股溢价"))) else None
    yj_val = (
        f'<span class="{tone(core_val)}">{pct(core_val, 2, signed=True)}</span>'
        f'<span class="slash">/</span><span class="{tone(monster_val)}">{pct(monster_val, 2, signed=True)}</span>'
    )
    yj_delta = f'核心 {signed_span(core_d, 2, "pp")}<br>妖股 {signed_span(monster_d, 2, "pp")}'
    yj_card = kpi_card(
        "核心 / 妖股溢价", yj_val, yj_delta, "Top15 / Top20 · 开盘/昨收",
        extra_cls="pc-kpi-dual",
    )

    split_rows = []
    for label, ratio_key, amount_key, diff_key in [
        ("上海", "上海涨跌比", "上海额", "上海额_diff"),
        ("创业", "创业涨跌比", "创业额", "创业额_diff"),
        ("科创", "科创涨跌比", "科创额", "科创额_diff"),
    ]:
        rv = row.get(f"{stage}_{ratio_key}")
        rvp = _prev(prev, f"{stage}_{ratio_key}")
        r_d = to_num(rv) - to_num(rvp) if prev and not (is_na(rv) or is_na(rvp)) else None
        r_cls = "up" if (not is_na(rv) and float(rv) >= 1) else "down"
        av = row.get(f"{stage}_{amount_key}")
        avp = _prev(prev, f"{stage}_{amount_key}")
        a_d = to_num(av) - to_num(avp) if prev and not (is_na(av) or is_na(avp)) else row.get(f"{stage}_{diff_key}")
        sub = f"额 {num(av, 0, '亿')}"
        if not is_na(a_d):
            sub += f" · 较昨 {float(to_num(a_d)):+.0f}亿"
        split_rows.append(
            '<div class="pc-mini-row"><div class="pc-mini-top">'
            f'<span>{esc(label)}</span><span><b class="{r_cls}">{num(rv, 2)}</b>'
            f'<i class="pc-mini-delta">{signed_span(r_d, 2)}</i></span></div>'
            f'<div class="pc-mini-sub">{esc(sub)}</div></div>'
        )
    split_html = (
        '<div class="pc-card"><div class="pc-card-title">分市场涨跌比 <small>较昨日为涨跌比差值</small></div>'
        '<div class="pc-mini-rows">' + "".join(split_rows) + "</div></div>"
    )
    return [ratio_card, limit_card, strong_card, yj_card, split_html]


def _index_html(row, prev, stage):
    items = []
    for label, key in [
        ("上证", "上证涨跌幅"), ("深证", "深证涨跌幅"),
        ("创业板", "创业涨跌幅"), ("科创50", "科创涨跌幅"),
    ]:
        val = row.get(f"{stage}_{key}")
        prev_val = _prev(prev, f"{stage}_{key}")
        d = to_num(val) - to_num(prev_val) if prev and not (is_na(val) or is_na(prev_val)) else None
        items.append(
            '<div class="pc-index-item">'
            f'<span class="lab">{esc(label)}</span>'
            f'<b class="val {tone(val)}">{pct(val, 2, signed=True)}</b>'
            f'<span class="chg">较昨 {signed_span(d, 2, "pp")}</span></div>'
        )
    return (
        f'<div class="pc-card"><div class="pc-card-title">{esc(stage)}指数表现 <small>涨跌幅（%）· 较昨为差值</small></div>'
        '<div class="pc-index-grid">' + "".join(items) + "</div></div>"
    )


def _yangjia_html(row, prev, stage):
    def metric(label, key):
        val = row.get(key)
        d = None
        if prev and not is_na(val) and not is_na(prev.get(key)):
            d = to_num(val) - to_num(prev.get(key))
        sub = (f'<span class="pc-kv-delta {tone(d)}">{num(d, 2, "pp", signed=True)}</span>'
               if d is not None else "")
        return (
            f'<div class="pc-kv"><span>{esc(label)}</span><span><b class="{tone(val)}">'
            f'{pct(val, 2, signed=True)}</b>{sub}</span></div>'
        )

    cp = f"{stage}_核心"
    mp_ = f"{stage}_妖股"
    if stage == "收盘":
        core = metric("赚钱", f"{cp}赚钱") + metric("承接", f"{cp}承接") + metric("溢价", f"{cp}溢价")
        monster = metric("赚钱", f"{mp_}赚钱") + metric("承接", f"{mp_}承接") + metric("溢价", f"{mp_}溢价")
        sub = "赚钱=收盘/昨收 · 承接=收盘/开盘 · 溢价=开盘/昨收"
    else:
        core = metric("溢价", f"{cp}溢价")
        monster = metric("溢价", f"{mp_}溢价")
        sub = "竞价阶段展示核心/妖股溢价（开盘/昨收）"
    return (
        f'<div class="pc-card"><div class="pc-card-title">养家心法 <small>{esc(sub)}</small></div>'
        '<div class="pc-yj-grid">'
        f'<div class="pc-yj-box"><div class="pc-yj-head">核心 · 成交额Top15</div>{core}</div>'
        f'<div class="pc-yj-box"><div class="pc-yj-head">妖股 · 涨幅Top20</div>{monster}</div>'
        '</div></div>'
    )


def _base_fig(fig, height=270, showlegend=False):
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=12, t=22, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        hovermode="x unified",
        showlegend=showlegend,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0,
                    font=dict(size=11.5, color="#64748b")),
        xaxis=dict(type="category", showgrid=False, tickfont=dict(size=11.5, color="#94a3b8"),
                   nticks=8, fixedrange=True),
        yaxis=dict(gridcolor="#eef2f7", tickfont=dict(size=11.5, color="#94a3b8"),
                   zeroline=False, fixedrange=True),
        font=dict(size=12.5, color="#475569"),
    )
    return fig


def _render_charts(rows, stage):
    df = pd.DataFrame(rows)
    if df.empty:
        empty("暂无趋势数据")
        return
    df["日期"] = df["日期"].astype(str).str[:10]
    x = [d[5:] for d in df["日期"]]

    def series(col):
        if col not in df.columns:
            return pd.Series([np.nan] * len(df), dtype="float64")
        return pd.to_numeric(df[col], errors="coerce")

    amount = series(f"{stage}_总额")
    ratio = series(f"{stage}_全场涨跌比")
    up_n = series(f"{stage}_涨停")
    down_n = series(f"{stage}_跌停")
    top15 = series(f"{stage}_前15占比")

    charts = []
    if amount.notna().any():
        fig = go.Figure(go.Bar(
            x=x, y=amount, marker_color="#60a5fa",
            hovertemplate="%{x}<br>成交额：%{y:.1f}亿<extra></extra>",
        ))
        _base_fig(fig)
        fig.update_yaxes(tickformat=",d")
        charts.append(("amount", f"{stage}成交额（亿元）", fig))

    if ratio.notna().any():
        colors = ["#ef4444" if (not is_na(v) and float(v) >= 1) else "#22c55e" for v in ratio]
        fig = go.Figure(go.Bar(
            x=x, y=ratio, marker_color=colors,
            hovertemplate="%{x}<br>涨跌比：%{y:.2f}<extra></extra>",
        ))
        fig.add_hline(y=1, line_dash="dot", line_color="#94a3b8", line_width=1)
        _base_fig(fig)
        charts.append(("ratio", f"{stage}全场涨跌比（红 ≥1 / 绿 <1）", fig))

    if up_n.notna().any() or down_n.notna().any():
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=x, y=up_n, name="涨停", mode="lines",
                                 line=dict(color="#ef4444", width=2.2),
                                 hovertemplate="涨停：%{y:.0f}家<extra></extra>"))
        fig.add_trace(go.Scatter(x=x, y=down_n, name="跌停", mode="lines",
                                 line=dict(color="#22c55e", width=2.2),
                                 hovertemplate="跌停：%{y:.0f}家<extra></extra>"))
        _base_fig(fig, showlegend=True)
        charts.append(("limit", f"{stage}涨停 / 跌停家数", fig))

    if top15.notna().any() and amount.notna().any():
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        fig.add_trace(go.Bar(
            x=x, y=amount, name="成交额", marker_color="#bfdbfe", opacity=0.55,
            hovertemplate="成交额：%{y:.1f}亿<extra></extra>",
        ), secondary_y=True)
        fig.add_trace(go.Scatter(
            x=x, y=top15, name="前15占比", mode="lines",
            line=dict(color="#7c3aed", width=2.2),
            hovertemplate="前15占比：%{y:.1f}%<extra></extra>",
        ), secondary_y=False)
        _base_fig(fig, showlegend=True)
        fig.update_yaxes(gridcolor="#eef2f7", tickfont=dict(size=11.5, color="#94a3b8"),
                         zeroline=False, fixedrange=True, secondary_y=False)
        fig.update_yaxes(gridcolor="rgba(0,0,0,0)", tickfont=dict(size=11.5, color="#94a3b8"),
                         zeroline=False, fixedrange=True, secondary_y=True, tickformat=",d")
        charts.append(("top15", f"{stage}前15成交占比（%）+ 成交额（亿元·副轴）", fig))

    if not charts:
        empty("暂无图表数据")
        return
    for i in range(0, len(charts), 2):
        cols = st.columns(2)
        for j, col in enumerate(cols):
            if i + j >= len(charts):
                continue
            key, title, fig = charts[i + j]
            with col:
                with st.container(key=f"pc_chart_box_{key}"):
                    st.markdown(f'<div class="pc-chart-title">{esc(title)}</div>', unsafe_allow_html=True)
                    st.plotly_chart(
                        fig, width="stretch",
                        config={"displayModeBar": False, "displaylogo": False, "responsive": True},
                    )


def render(date_str):
    with st.spinner("正在加载情绪总表..."):
        data = mp.load_overview(date_str)
    rows = data.get("rows") or []
    row = data.get("row")
    if not row:
        empty(f"{date_str} 暂无行情数据（可能非交易日或行情尚未更新）")
        return

    with st.container(key="pc_stage_row"):
        c1, c2 = st.columns([7, 3], vertical_alignment="center")
        with c1:
            st.caption(f"数据源：{data.get('source', 'GitHub 情绪总表')} · 近 {len(rows)} 个交易日 · 与手机端/桌面端同源")
        with c2:
            stage = st.segmented_control(
                "阶段", ["收盘", "竞价"], default="收盘", key="pc_ov_stage",
                label_visibility="collapsed",
            ) or "收盘"

    idx = next((i for i, r in enumerate(rows) if str(r.get("日期")) == date_str), len(rows) - 1)
    prev = rows[idx - 1] if idx > 0 else None

    st.markdown(_fact_extract(row, prev, stage), unsafe_allow_html=True)

    section("资金与广度", f"{stage}口径 · 环比=较上一交易日 · 滚动水位：收盘60日 / 竞价20日")
    breadth = _breadth_cards(row, prev, stage)
    # breadth 最后一项是分市场 HTML，先渲染 4 张 KPI 卡再在下方布局分市场/指数/养家
    kpi_cards = _fund_cards(row, prev, stage) + breadth[:4]
    kpi_grid(kpi_cards)

    section("盘面结构", "分市场涨跌比、指数表现与核心/妖股赚钱效应")
    st.markdown(
        '<div class="pc-grid-3">'
        + breadth[4]
        + _index_html(row, prev, stage)
        + _yangjia_html(row, prev, stage)
        + "</div>",
        unsafe_allow_html=True,
    )

    section(f"{stage}趋势", f"近 {len(rows)} 个交易日 · 图表口径与原有桌面版一致（GitHub 情绪总表）")
    _render_charts(rows, stage)

    note(
        f"<b>口径说明：</b>当前为{stage}口径；成交额、涨跌比、涨跌停、强势/弱势均取情绪总表对应阶段字段；"
        "滚动水位为近窗口分位（收盘60日 / 竞价20日）；红=正向/增加，绿=负向/减少（跌停、弱势等负向指标已反向着色）。"
        "GitHub 快照缺失时按 HF 情绪总表历史版本、HF raw 实时计算依次兜底。"
    )
