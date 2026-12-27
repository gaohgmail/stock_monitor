# -*- coding: utf-8 -*-
# ui/ui_limit_peaks.py
# 涨停峰谷页面（移植自 CNB 旧仓 v3.8「涨停峰谷」Tab：题材词频峰谷 / 阶段判定 / 每日最高板 / 峰值复盘）
# 数据：HF 公开仓 raw 每日收盘涨跌停 + 收盘指数，缺失文件自动并发拉取后本地缓存

import html
import inspect

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from modules import limit_peaks as lp


STAGE_STYLE = {
    '高潮': ('#c62828', '#ffebee', '#ef9a9a'),
    '加速': ('#ef6c00', '#fff3e0', '#ffcc80'),
    '启动': ('#1565c0', '#e3f2fd', '#90caf9'),
    '常态': ('#616161', '#f5f5f5', '#e0e0e0'),
    '退潮': ('#2e7d32', '#e8f5e9', '#a5d6a7'),
    '冰点': ('#5c6bc0', '#e8eaf6', '#9fa8da'),
}

RANGE_MAP = {'60日': 60, '90日': 90, '120日': 120, '全部': 0}


@st.cache_data(ttl=600, show_spinner=False)
def _load_peak(date_str):
    return lp.analyze(date_str, None)


@st.cache_data(ttl=600, show_spinner=False)
def _load_focus(date_str, term):
    return lp.focus_series(date_str, term)


def _esc(s):
    return html.escape(str(s if s is not None else ''))


def _stage_chips(stage_counts):
    h = '<div style="display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 8px">'
    for s in lp.STAGE_ORDER:
        fg, bg, bd = STAGE_STYLE.get(s, ('#444', '#f5f5f5', '#ddd'))
        h += (f'<span style="display:inline-flex;align-items:center;gap:4px;background:{bg};color:{fg};'
              f'border:1px solid {bd};border-radius:12px;padding:2px 9px;font-size:12px;font-weight:600">'
              f'{_esc(s)}<span style="font-size:11px;opacity:.85">{int(stage_counts.get(s, 0))}</span></span>')
    h += '</div>'
    return h


def _resonance_banner(meta):
    res = meta.get('resonance') or {}
    hots = res.get('hot_terms') or []
    hot_count = int(res.get('hot_count', 0) or 0)
    if hot_count >= 2:
        bg, bd, fg = 'linear-gradient(90deg,#fee2e2,#fff7ed)', '#fca5a5', '#b91c1c'
        title = f'🔥 多题材共振高潮（{hot_count} 个词条当日 ≥3 且达历史峰值 75%）'
    elif hot_count == 1:
        bg, bd, fg = '#fff7ed', '#fdba74', '#c2410c'
        title = '⚡ 1 个题材词频达到历史峰值 75%'
    else:
        bg, bd, fg = '#eff6ff', '#93c5fd', '#1d4ed8'
        title = '❄️ 当日无题材词条达到历史峰值 75%'
    h = (f'<div style="background:{bg};border:1px solid {bd};border-radius:10px;padding:10px 14px;margin:8px 0">'
         f'<div style="font-weight:700;font-size:15px;color:{fg}">{_esc(title)}</div>')
    if hots:
        chips = []
        for x in hots[:10]:
            chips.append(f'<span style="display:inline-block;background:#fff;border:1px solid {bd};border-radius:6px;'
                         f'padding:2px 8px;margin:4px 6px 0 0;font-size:12px;color:#333">'
                         f'{_esc(x["term"])} 当日 <b>{x["today"]}</b> / 峰值 {x["hist_peak"]}'
                         f'（{x["today_to_peak"]:.1f}%）</span>')
        h += '<div>' + ''.join(chips) + '</div>'
    else:
        h += ('<div style="font-size:12px;color:#64748b;margin-top:3px">多题材共振需至少 2 个词条处于「高潮」阶段（当日≥3 且达到历史峰值 75%）；当前无拥挤主线，多为主线退潮或试探期。</div>')
    h += '</div>'
    return h


def _board_hover_text(leaders):
    if not leaders:
        return '最高板：当日无涨停'
    names = '、'.join(
        f'{x.get("name", "")}({x.get("code", "")})' for x in leaders[:5]
    )
    reasons = '；'.join(
        f'{x.get("name", "")}：{x.get("reason") or "—"}' for x in leaders[:3]
    )
    txt = f'最高板：{names}'
    if reasons:
        txt += f'<br>{reasons}'
    return txt


def _max_board_chart(mb, n_range):
    dates = mb.get('dates') or []
    boards = mb.get('boards') or []
    leaders = mb.get('leaders') or []
    if not dates:
        return None, None, None
    start_idx = len(dates) - n_range if (n_range and len(dates) > n_range) else 0
    show_d = dates[start_idx:]
    show_b = boards[start_idx:]
    show_l = leaders[start_idx:] if leaders else [[] for _ in dates]
    custom = [_board_hover_text(l if l is not None else []) for l in show_l]
    labels = [str(d)[5:] for d in show_d]
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=labels, y=show_b, mode='lines+markers', name='每日最高板',
        line=dict(color='#d62728', width=2), marker=dict(size=4, color='#d62728'),
        fill='tozeroy', fillcolor='rgba(214,39,40,0.12)',
        customdata=custom,
        hovertemplate='%{x}<br>每日最高板 %{y}板<br>%{customdata}<extra></extra>',
    ))
    fig.add_trace(go.Scatter(
        x=labels, y=[mb.get('hist_max', 0)] * len(show_d), mode='lines',
        name=f"历史最高（{mb.get('hist_max', 0)}板）",
        line=dict(color='#f5a623', width=1.5, dash='dash'), hoverinfo='skip',
    ))
    fig.update_layout(
        height=320, template='plotly_white', margin=dict(l=10, r=10, t=40, b=10),
        legend=dict(orientation='h', yanchor='bottom', y=1.02, x=0),
        yaxis=dict(title='连板高度（板）', dtick=1, rangemode='tozero'),
        xaxis=dict(nticks=15, tickangle=0, type='category'),
    )
    return fig, show_d, show_l


def _focus_chart(f, term, stage, n_range):
    dates = f.get('dates') or []
    counts = f.get('counts') or []
    if not dates:
        return None
    if n_range and len(dates) > n_range:
        dates = dates[-n_range:]
        counts = counts[-n_range:]
    labels = [str(d)[5:] for d in dates]
    colors = ['#a51c1c' if i == len(counts) - 1 else 'rgba(214,39,40,0.55)' for i in range(len(counts))]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=labels, y=counts, name='词频', marker_color=colors,
        hovertemplate='%{x}<br>词频 %{y}<extra></extra>',
    ))
    fig.add_trace(go.Scatter(
        x=labels, y=[f.get('threshold75', 0)] * len(labels), mode='lines',
        name=f"历史峰值75%（{f.get('threshold75', 0)}）",
        line=dict(color='#f5a623', width=1.5, dash='dash'), hoverinfo='skip',
    ))
    fig.update_layout(
        height=300, template='plotly_white', margin=dict(l=10, r=10, t=40, b=10),
        legend=dict(orientation='h', yanchor='bottom', y=1.02, x=0),
        yaxis=dict(title='命中次数', rangemode='tozero'),
        xaxis=dict(nticks=15, tickangle=0, type='category'),
        bargap=0.15,
    )
    return fig


def _fmt_pct(v):
    if v is None:
        return '—'
    try:
        fv = float(v)
    except (TypeError, ValueError):
        return '—'
    return f'{fv:+.2f}%' if fv != 0 else '0.00%'


def render_limit_peaks(target_dt):
    date_str = target_dt.strftime('%Y-%m-%d') if hasattr(target_dt, 'strftime') else str(target_dt)[:10]

    st.markdown("### ⛰️ 涨停峰谷（题材词频峰谷）")
    st.caption("口径：每日涨停股「涨停原因类别」按 +＋;； 拆词计次（多标签、不做同义合并），看题材热度峰谷、拥挤度与生命周期阶段；"
               "与「🧬 题材结构」页的主因互斥涨停家数口径不同。")

    with st.spinner("加载涨停峰谷数据…首次会从公开数据仓拉取历史收盘涨跌停与指数文件（约 500 个小文件，自动并发，之后走缓存）"):
        avail = lp.latest_available_date(date_str)
        if not avail:
            st.error("无收盘涨跌停数据（HF 公开仓 raw 目录为空或无法访问）")
            return
        resp = _load_peak(avail)

    if not resp or resp.get('hint'):
        st.warning((resp or {}).get('hint') or f"{date_str} 无涨停峰谷数据")
        return
    if avail != date_str:
        st.info(f"{date_str} 无收盘涨跌停数据，已回退至最近有数据的交易日 {avail}")

    meta = resp['meta']
    terms = resp.get('terms') or []
    peak_review = resp.get('peak_review') or []
    max_board = resp.get('max_board') or {}

    # ---------- 概览 ----------
    st.caption(
        f"as_of：{meta['as_of']} · 统计 {meta['days']} 个交易日（{meta['date_range'][0]} ~ {meta['date_range'][1]}）· "
        f"当日涨停 {meta['today_total_limit']} 只 · 当日命中词条 {meta['today_term_count']} 个 · "
        f"纳入监测词条 {meta['included_terms']} 个（近5日出现 或 历史累计≥{lp.MIN_TOTAL}次）"
    )
    st.markdown(_resonance_banner(meta), unsafe_allow_html=True)
    st.markdown(_stage_chips(meta.get('stage_counts') or {}), unsafe_allow_html=True)

    range_label = st.radio("图表区间", list(RANGE_MAP.keys()), index=1, horizontal=True,
                           key="peak_range_radio", label_visibility="collapsed")
    n_range = RANGE_MAP[range_label]

    # ---------- 每日最高板 ----------
    st.markdown("#### 📈 每日最高板")
    fig_mb, show_d, show_l = _max_board_chart(max_board, n_range)
    if fig_mb is None:
        st.info("暂无每日最高板数据")
    else:
        st.plotly_chart(fig_mb, use_container_width=True, key=f"peak_mb_chart_{avail}_{n_range}")
        today_b = max_board.get('today', 0)
        today_leaders = (max_board.get('leaders') or [[]])[-1] or []
        lead_txt = '、'.join(f"{x['name']}({x['code']})" for x in today_leaders) if today_leaders else '—'
        reason_txt = '；'.join(f"{x['name']}：{x.get('reason') or '—'}" for x in today_leaders[:3]) if today_leaders else ''
        st.caption(
            f"当日最高板：**{today_b} 板**（{lead_txt}）"
            + (f"　{reason_txt}" if reason_txt else '')
            + f"　|　历史最高：{max_board.get('hist_max', 0)} 板（{max_board.get('peak_date', '—')}）"
        )

    # ---------- 涨停原因词频与阶段 ----------
    st.markdown("#### 🔥 涨停原因词频与阶段")
    n_today = sum(1 for x in terms if (x.get('today') or 0) > 0)
    n_last5 = sum(1 for x in terms if (x.get('last5') or 0) > 0)
    n_hist = sum(1 for x in terms if (x.get('total') or 0) >= lp.MIN_TOTAL)
    scopes = [f"当日涨停（{n_today}）", f"近5日活跃（{n_last5}）", f"历史热榜（{n_hist}）"]
    c_scope, c_stage = st.columns([2, 1])
    with c_scope:
        scope_pick = st.radio("词条范围", scopes, index=1, horizontal=True, key="peak_scope_radio")
    stage_counts = meta.get('stage_counts') or {}
    stage_opts = ['全部'] + lp.STAGE_ORDER
    with c_stage:
        stage_pick = st.selectbox(
            "阶段筛选", stage_opts, index=0, key="peak_stage_select",
            format_func=lambda s: s if s == '全部' else f"{s}（{int(stage_counts.get(s, 0))}）",
        )

    shown = list(terms)
    if scope_pick.startswith('当日涨停'):
        shown = [x for x in shown if (x.get('today') or 0) > 0]
        shown.sort(key=lambda x: (-x['today'], -x['today_to_peak'], -x['total'], x['term']))
    elif scope_pick.startswith('近5日活跃'):
        shown = [x for x in shown if (x.get('last5') or 0) > 0]
    else:
        shown = [x for x in shown if (x.get('total') or 0) >= lp.MIN_TOTAL]
        shown.sort(key=lambda x: (-x['total'], x['term']))
    if stage_pick != '全部':
        shown = [x for x in shown if x.get('stage') == stage_pick]

    if not shown:
        st.info("当前筛选条件下无词条")
        return

    # ---- 单题材词频趋势（选择器 + 点击表格行） ----
    all_terms_sorted = sorted(terms, key=lambda x: (-x['total'], x['term']))
    opts = ['' ] + [x['term'] for x in all_terms_sorted]
    term_meta = {x['term']: x for x in all_terms_sorted}
    default_term = shown[0]['term']
    cur = st.session_state.get('peak_focus') or default_term
    if cur not in term_meta:
        cur = default_term
    idx = opts.index(cur) if cur in opts else 0

    widget_key = f"peak_sel_widget_{abs(hash(str(cur))) % 10 ** 8}"

    def _on_pick():
        st.session_state['peak_focus'] = st.session_state.get(widget_key, '')

    st.selectbox(
        "单题材词频趋势（也可点击下方表格行切换）", opts, index=idx,
        key=widget_key, on_change=_on_pick,
        format_func=lambda x: "（不选）" if not x else x,
    )

    if cur:
        focus = _load_focus(avail, cur)
        if focus and focus.get('dates'):
            fm = term_meta.get(cur) or {}
            f_stage = fm.get('stage') or '—'
            peak_date = fm.get('peak_date') or '—'
            st.caption(
                f"**{cur}** · 阶段 {f_stage} · 当日 {focus.get('today', 0)} 次 · 历史峰值 {focus.get('hist_peak', 0)}（{peak_date}）"
                f" · 75%线 {focus.get('threshold75', 0)} · 历史累计 {focus.get('total', 0)} 次"
            )
            fig_f = _focus_chart(focus, cur, f_stage, n_range)
            if fig_f is not None:
                st.plotly_chart(fig_f, use_container_width=True, key=f"peak_focus_chart_{avail}_{n_range}")

    # ---- 词频峰谷表 ----
    rows = []
    for x in shown:
        rows.append({
            '阶段': x.get('stage'),
            '涨停原因': x.get('term'),
            '当日': int(x.get('today') or 0),
            '当日占比%': float(x.get('today_share') or 0),
            '近5日': int(x.get('last5') or 0),
            '前5日': int(x.get('prev5') or 0),
            '历史峰值': int(x.get('hist_peak') or 0),
            '峰日': x.get('peak_date'),
            '75%线': float(x.get('threshold75') or 0),
            '当日/峰值%': float(x.get('today_to_peak') or 0),
            '活跃日': int(x.get('active_days') or 0),
            '最近活跃': x.get('last_active'),
            '最长零出现': int(x.get('longest_zero') or 0),
        })
    df = pd.DataFrame(rows)
    MAX_ROWS = 200
    if len(df) > MAX_ROWS:
        st.caption(f"共 {len(df)} 个词条，表格显示前 {MAX_ROWS} 个；完整筛选请用上方「阶段筛选」或范围切换。")
        df = df.head(MAX_ROWS).reset_index(drop=True)
    else:
        st.caption(f"共 {len(df)} 个词条（阶段：{stage_pick}；范围：{scope_pick}）")

    col_cfg = {
        '当日占比%': st.column_config.NumberColumn(format="%.1f%%"),
        '75%线': st.column_config.NumberColumn(format="%.1f"),
        '当日/峰值%': st.column_config.NumberColumn(format="%.1f%%"),
        '涨停原因': st.column_config.TextColumn(width="medium"),
    }
    select_kwargs = inspect.signature(st.dataframe).parameters
    if 'on_select' in select_kwargs:
        event = st.dataframe(
            df, hide_index=True, use_container_width=True, height=420,
            column_config=col_cfg, key="peak_table",
            on_select="rerun", selection_mode="single-row",
        )
        try:
            sel_rows = event.selection.rows if event and hasattr(event, 'selection') else []
        except Exception:
            sel_rows = []
        if sel_rows:
            picked = df.iloc[int(sel_rows[0])]['涨停原因']
            if picked and picked != st.session_state.get('peak_focus'):
                st.session_state['peak_focus'] = picked
                st.rerun()
    else:
        st.dataframe(df, hide_index=True, use_container_width=True, height=420, column_config=col_cfg)

    # ---------- 峰值复盘 Top20 ----------
    st.markdown(f"#### 🏆 峰值复盘（历史总次数 Top{lp.TOP_REVIEW}）")
    st.caption("峰前5日 / 峰后1·3·5·10日：创业板指区间涨跌幅（%）；峰后窗口超出所选日期（未走完）显示 —。")
    if not peak_review:
        st.info("暂无峰值复盘数据")
    else:
        pr = []
        for x in peak_review:
            pr.append({
                '涨停原因': x.get('term'),
                '历史总次数': int(x.get('total') or 0),
                '活跃日': int(x.get('active_days') or 0),
                '单日峰值': int(x.get('hist_peak') or 0),
                '峰日': x.get('peak_date'),
                '峰日占当日涨停%': float(x.get('peak_share') or 0),
                '峰前5日%': _fmt_pct(x.get('peak_prev5')),
                '峰后1日%': _fmt_pct(x.get('peak_after1')),
                '峰后3日%': _fmt_pct(x.get('peak_after3')),
                '峰后5日%': _fmt_pct(x.get('peak_after5')),
                '峰后10日%': _fmt_pct(x.get('peak_after10')),
                '当日': int(x.get('today') or 0),
                '当日/峰值%': float(x.get('today_to_peak') or 0),
            })
        df_pr = pd.DataFrame(pr)
        st.dataframe(
            df_pr, hide_index=True, use_container_width=True, height=420,
            column_config={
                '峰日占当日涨停%': st.column_config.NumberColumn(format="%.1f%%"),
                '当日/峰值%': st.column_config.NumberColumn(format="%.1f%%"),
                '涨停原因': st.column_config.TextColumn(width="medium"),
            },
        )

    st.caption("口径说明：涨停原因为原始「涨停原因类别」按 +＋;； 拆词，多标签不做同义合并，语义是「题材词频/命中次数」而非涨停家数；"
               "历史峰值、75%线、峰日只统计到所选日期（as_of）为止，不使用未来数据；阶段判定为可操作化 v0.1 规则（高潮/加速/启动/常态/退潮/冰点），仅作研究参考。"
               "注：每日最高板取当日涨停股「连续涨停天数」最大值，若当日无涨停记为 0。")