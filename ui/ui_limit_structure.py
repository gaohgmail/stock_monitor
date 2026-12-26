# -*- coding: utf-8 -*-
# ui/ui_limit_structure.py
# 涨停结构页面（移植自 v3.8 涨跌停页结构部分：概览对比 / 连板梯队 / 涨停时间结构 / 封单结构 / 跌停结构）

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from modules.limit_structure import build_limit_data


def _esc(s):
    return html.escape(str(s if s is not None else ''))


@st.cache_data(ttl=300, show_spinner=False)
def _load_limit_data(date_str, exclude_st):
    return build_limit_data(date_str, exclude_st=exclude_st)


def _tier_style(board):
    if board >= 4:
        return {'accent': '#b91c1c', 'bg': '#fef2f2', 'border': '#fecaca', 'text': '#991b1b'}
    if board == 3:
        return {'accent': '#ea580c', 'bg': '#fff7ed', 'border': '#fed7aa', 'text': '#9a3412'}
    if board == 2:
        return {'accent': '#d97706', 'bg': '#fffbeb', 'border': '#fde68a', 'text': '#92400e'}
    return {'accent': '#2563eb', 'bg': '#eff6ff', 'border': '#bfdbfe', 'text': '#1d4ed8'}


def _ladder_html(ladder):
    tiers = [t for t in (ladder or []) if (t.get('board') or 1) >= 2]
    if not tiers:
        return '<p style="color:#999;padding:12px 0">当日无连板股（全部为首板）</p>'
    h = '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px;align-items:stretch">'
    for t in tiers:
        stl = _tier_style(t['board'])
        h += (f'<div style="display:flex;flex-direction:column;min-width:0;background:#fff;'
              f'border:1px solid {stl["border"]};border-top:4px solid {stl["accent"]};border-radius:8px">'
              f'<div style="padding:8px 12px;background:{stl["bg"]};color:{stl["text"]};font-weight:700;'
              f'font-size:14px;display:flex;justify-content:space-between;align-items:center">'
              f'<span>{_esc(t["label"])}'
              + (' <span style="font-size:10px;font-weight:600;background:' + stl['accent'] +
                 ';color:#fff;border-radius:4px;padding:1px 4px;vertical-align:middle">最高</span>' if t.get('is_max') else '')
              + f'</span><span>{t["count"]}只</span></div>'
              f'<div style="padding:6px;display:flex;flex-direction:column;gap:6px;overflow-y:auto;max-height:360px;flex:1">')
        for s in t['stocks']:
            badges = []
            if s.get('one_word'):
                badges.append('<span style="background:#fde68a;color:#92400e;border-radius:3px;padding:0 4px;font-size:10px">一字</span>')
            if s.get('late'):
                badges.append('<span style="background:#e0e7ff;color:#3730a3;border-radius:3px;padding:0 4px;font-size:10px">尾盘</span>')
            h += (f'<div style="border:1px solid #eef0f3;border-radius:6px;padding:7px 9px;background:#fafbfc" title="{_esc(s.get("reason",""))}">'
                  f'<div style="display:flex;justify-content:space-between;gap:6px;align-items:baseline">'
                  f'<b style="font-size:14px;color:#222">{_esc(s.get("name"))}</b>'
                  f'<span style="font-size:11px;color:#999">{_esc(s.get("code"))}</span></div>'
                  f'<div style="font-size:12px;color:#555;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px">{_esc(s.get("reason") or "—")}</div>'
                  f'<div style="font-size:11px;color:#888;display:flex;justify-content:space-between;gap:6px;margin-top:4px">'
                  f'<span>封单 {float(s.get("lock") or 0):.2f}亿</span>'
                  f'<span>{_esc(s.get("first_time"))} {" ".join(badges)}</span></div></div>')
        h += '</div></div>'
    h += '</div>'
    return h


def _down_big_html(big):
    if not big:
        return '<div style="color:#999;font-size:12px;padding:2px 0 8px">当日无 300 亿以上大票跌停</div>'
    h = ''
    for s in big:
        days_txt = f'{s["days"]}连跌' if s.get('days', 1) > 1 else '首跌停'
        h += (f'<div style="background:#f1f8e9;border:1px solid #dcedc8;border-radius:6px;padding:6px 8px;margin-bottom:5px">'
              f'<div style="display:flex;justify-content:space-between;gap:6px;align-items:baseline">'
              f'<span style="min-width:0"><b style="font-size:14px;color:#222">{_esc(s.get("name"))}</b> '
              f'<span style="font-size:11px;color:#888">{_esc(s.get("code"))}</span></span>'
              f'<span style="color:#2e7d32;font-weight:700;font-size:13px;white-space:nowrap">{float(s.get("mktcap") or 0):.0f}亿</span></div>'
              f'<div style="font-size:12px;color:#333;line-height:1.5;margin-top:3px;word-break:break-all">{_esc(s.get("reason") or "—")}</div>'
              f'<div style="font-size:11px;color:#666;margin-top:2px">{days_txt}'
              + (f' · 首跌 {_esc(s.get("first_time"))}' if s.get('first_time') else '') + '</div></div>')
    return h


def _down_lock_html(top_lock):
    if not top_lock:
        return '<div style="color:#999;font-size:12px;padding:2px 0 8px">无封单数据</div>'
    h = ''
    for i, s in enumerate(top_lock):
        days_txt = f'{s["days"]}连跌' if s.get('days', 1) > 1 else '首跌停'
        h += (f'<div style="background:#fff;border:1px solid #e8f5e9;border-radius:6px;padding:6px 8px;margin-bottom:5px">'
              f'<div style="display:flex;justify-content:space-between;gap:6px;align-items:baseline">'
              f'<span style="min-width:0"><span style="display:inline-block;width:16px;text-align:center;border-radius:3px;'
              f'background:#2ca02c;color:#fff;font-size:11px;margin-right:4px">{i + 1}</span>'
              f'<b style="font-size:14px;color:#222">{_esc(s.get("name"))}</b> '
              f'<span style="font-size:11px;color:#888">{_esc(s.get("code"))}</span></span>'
              f'<span style="color:#2ca02c;font-weight:700;font-size:13px;white-space:nowrap">封单 {abs(float(s.get("lock") or 0)):.2f}亿</span></div>'
              f'<div style="font-size:12px;color:#333;line-height:1.5;margin-top:3px;word-break:break-all">{_esc(s.get("reason") or "—")}</div>'
              f'<div style="font-size:11px;color:#666;margin-top:2px">{days_txt} · 市值 {float(s.get("mktcap") or 0):.0f}亿</div></div>')
    return h


def _delta_str(delta):
    if delta is None:
        return None
    if delta == 0:
        return '较昨日持平'
    return f'较昨日 {delta:+d}'


def render_limit_structure(target_dt):
    date_str = target_dt.strftime('%Y-%m-%d') if hasattr(target_dt, 'strftime') else str(target_dt)[:10]
    st.subheader(f"🧱 涨停结构 · {date_str}")
    st.caption("涨停/跌停概览对比 · 连板梯队 · 首次涨停时间结构 · 封单结构 · 跌停结构")

    c0, c1 = st.columns([1.2, 4])
    with c0:
        exclude_st = st.toggle("去除 ST / *ST", value=False, key="ls_exclude_st")
    with c1:
        st.caption("连板梯队：最高板 → 2 板（不含首板）；「一字」= 首封 ≤ 09:25:59，「尾盘」= 首封 ≥ 14:30")

    with st.spinner("读取涨跌停结构数据..."):
        data = _load_limit_data(date_str, exclude_st)

    if data.get('hint') and data['close'].empty and data['auction'].empty:
        st.info(data['hint'])
        return
    if data.get('stage_hint'):
        st.warning(data['stage_hint'])

    df_close = data['close']
    df_close_down = data['close_down']
    ov = data['overview']

    # ---------- 1. 概览 ----------
    st.markdown("#### 📊 涨跌停概览")
    multi_pct = round(ov['multi_board'] / ov['up_count'] * 100) if ov['up_count'] else 0
    r1 = st.columns(4)
    r1[0].metric("涨停家数", f"{ov['up_count']}", delta=ov.get('up_delta'), delta_color="inverse")
    if data.get('prev_date'):
        r1[0].caption(f"环比基准：{data['prev_date']}")
    r1[1].metric("跌停家数", f"{ov['down_count']}", delta=ov.get('down_delta'), delta_color="normal")
    if data.get('prev_date'):
        r1[1].caption(f"环比基准：{data['prev_date']}")
    ratio_txt = f"{ov['ratio']:.2f}" if ov.get('ratio') is not None else "-"
    r1[2].metric("涨停/跌停比", ratio_txt)
    r1[2].caption(f"涨停 {ov['up_count']} / 跌停 {ov['down_count']}")
    r1[3].metric("首板", f"{ov['first_board']}")
    r1[3].caption(f"连板 {ov['multi_board']} 只（{multi_pct}%）")
    r2 = st.columns(3)
    r2[0].metric("2板+", f"{ov['multi_board']}")
    r2[0].caption(f"占涨停 {multi_pct}%")
    r2[1].metric("最高板", f"{ov['max_board']}板" if ov['max_board'] else "-",
                 delta=ov.get('max_delta') if ov.get('max_board') else None,
                 delta_color="inverse")
    r2[1].caption("当日无涨停" if not ov.get('max_board') else f"较昨日 {ov.get('max_prev')} 板")
    r2[2].metric("一字板", f"{ov['one_word']}")
    r2[2].caption("首封 ≤ 09:25:59")
    if data.get('prev_date'):
        st.caption(f"较昨日对比基准：{data['prev_date']}（同为{'去除 ST 后' if exclude_st else '含 ST'}口径）")

    # ---------- 2. 连板梯队 ----------
    st.markdown("#### 🪜 连板梯队")
    if df_close.empty:
        st.info("当日无收盘涨停数据")
    else:
        st.markdown(_ladder_html(data.get('ladder')), unsafe_allow_html=True)

    # ---------- 3. 连板分布 ----------
    if data.get('board_stats'):
        st.markdown("#### 📈 连板高度分布")
        bs = pd.DataFrame(data['board_stats'])
        col_a, col_b = st.columns([1, 1.2])
        with col_a:
            colors = ['#90CAF9', '#FFB74D', '#FF8A65', '#E57373', '#B71C1C'][:len(bs)]
            fig = go.Figure(go.Bar(
                x=bs['board'], y=bs['count'],
                text=[f"{v}只 / {s:.0f}%" for v, s in zip(bs['count'], bs['share'])],
                textposition='outside', marker_color=colors,
                hovertemplate="%{x}<br>家数 %{y}<extra></extra>",
            ))
            fig.update_layout(height=300, template="plotly_white",
                              margin=dict(l=10, r=10, t=30, b=10), yaxis=dict(title="家数"))
            st.plotly_chart(fig, use_container_width=True)
        with col_b:
            show = bs[['board', 'count', 'share', 'one_word', 'late', 'avg_lock', 'avg_chg', 'names']].rename(columns={
                'board': '板组', 'count': '家数', 'share': '占比%', 'one_word': '一字', 'late': '尾盘',
                'avg_lock': '平均封单(亿)', 'avg_chg': '平均涨幅%', 'names': '代表股',
            })
            st.dataframe(show, hide_index=True, use_container_width=True, height=300,
                         column_config={
                             '占比%': st.column_config.NumberColumn(format="%.1f%%"),
                             '平均封单(亿)': st.column_config.NumberColumn(format="%.2f"),
                             '平均涨幅%': st.column_config.NumberColumn(format="%.2f%%"),
                             '代表股': st.column_config.TextColumn(width="large"),
                         })

    # ---------- 4. 涨停时间结构 + 封单结构 ----------
    if data.get('time_structure'):
        st.markdown("#### ⏱️ 首次涨停时间结构")
        ts = pd.DataFrame(data['time_structure'])
        col_a, col_b = st.columns([1, 1.2])
        with col_a:
            fig2 = go.Figure(go.Bar(
                x=ts['count'], y=ts['bucket'], orientation='h',
                text=[f"{c}只 / {s:.0f}%" for c, s in zip(ts['count'], ts['share'])],
                textposition='outside', marker_color='#EF5350',
                hovertemplate="%{y}<br>家数 %{x}<extra></extra>",
            ))
            fig2.update_layout(height=280, template="plotly_white",
                               margin=dict(l=10, r=30, t=20, b=10),
                               yaxis=dict(autorange='reversed', title=None), xaxis=dict(title="家数"))
            st.plotly_chart(fig2, use_container_width=True)
        with col_b:
            show2 = ts[['bucket', 'count', 'share', 'avg_board', 'names']].rename(columns={
                'bucket': '时间段', 'count': '家数', 'share': '占比%', 'avg_board': '平均连板', 'names': '代表股',
            })
            st.dataframe(show2, hide_index=True, use_container_width=True, height=280,
                         column_config={
                             '占比%': st.column_config.NumberColumn(format="%.1f%%"),
                             '平均连板': st.column_config.NumberColumn(format="%.2f"),
                         })

    lock_rows = data.get('lock_structure') or []
    if lock_rows and any(r['count'] > 0 for r in lock_rows):
        st.markdown("#### 💰 封单结构")
        lk = pd.DataFrame(lock_rows)
        col_a, col_b = st.columns([1, 1.2])
        with col_a:
            fig3 = go.Figure(go.Bar(
                x=lk['bucket'], y=lk['count'],
                text=[f"{c}只" for c in lk['count']], textposition='outside',
                marker_color='#FFB300', hovertemplate="%{x}<br>家数 %{y}<extra></extra>",
            ))
            fig3.update_layout(height=260, template="plotly_white",
                               margin=dict(l=10, r=10, t=20, b=10), yaxis=dict(title="家数"))
            st.plotly_chart(fig3, use_container_width=True)
        with col_b:
            neg = data.get('lock_negative_count', 0)
            st.caption("封单额（亿）= 买一价×买一量（无卖一挂单时）；若有卖一量则取负值。"
                       + (f" 负封单（卖一压单/炸板）{neg} 只。" if neg else " 负封单（卖一压单/炸板）0 只。"))
            top_lock = df_close.sort_values('封单额(亿)', ascending=False).head(10)
            if not top_lock.empty:
                st.dataframe(
                    top_lock[['股票简称', '连续涨停天数', '封单额(亿)', '首次涨停时间']].rename(
                        columns={'股票简称': '名称', '连续涨停天数': '连板', '首次涨停时间': '首封时间'}),
                    hide_index=True, use_container_width=True, height=260,
                    column_config={'封单额(亿)': st.column_config.NumberColumn(format="%.2f")},
                )

    # ---------- 5. 跌停结构 ----------
    st.markdown("#### 📉 跌停结构")
    if df_close_down.empty:
        st.info("当日无收盘跌停")
    else:
        st.caption(f"收盘跌停 {ov['down_count']} 只 · 竞价跌停 {len(data['auction_down'])} 只")
        col_a, col_b = st.columns(2)
        with col_a:
            big = data.get('down_big_caps') or []
            st.markdown(f'<div style="font-size:13px;font-weight:700;margin:2px 0 6px;color:#2e7d32">300亿+ 大票跌停 '
                        f'<span style="font-weight:400;color:#888">（{len(big)}只）</span></div>', unsafe_allow_html=True)
            st.markdown(_down_big_html(big), unsafe_allow_html=True)
        with col_b:
            st.markdown('<div style="font-size:13px;font-weight:700;margin:2px 0 6px;color:#2e7d32">跌停封单前三</div>',
                        unsafe_allow_html=True)
            st.markdown(_down_lock_html(data.get('down_top_lock') or []), unsafe_allow_html=True)

        # 连跌梯队
        tiers = [t for t in (data.get('down_tiers') or []) if t['days'] >= 2]
        if tiers:
            st.markdown("##### 连续跌停梯队")
            with st.expander(f"连续跌停 ≥2 天：{sum(t['count'] for t in tiers)} 只（{len(tiers)} 个梯队）", expanded=False):
                for t in tiers:
                    names = '、'.join(f"{s['name']}({s['days']}连跌)" for s in t['stocks'][:20])
                    st.markdown(f"- **{t['days']}连跌（{t['count']}只）**：{names}")

        # 全部跌停原因词频
        reasons = data.get('down_reasons') or []
        if reasons:
            st.markdown("##### 全部跌停原因词频")
            top_r = reasons[:15][::-1]
            fig4 = go.Figure(go.Bar(
                x=[r['count'] for r in top_r], y=[r['term'] for r in top_r], orientation='h',
                text=[r['count'] for r in top_r], textposition='outside',
                marker_color='#66BB6A', hovertemplate="%{y}<br>只数 %{x}<extra></extra>",
            ))
            fig4.update_layout(height=max(220, 24 * len(top_r) + 60), template="plotly_white",
                               margin=dict(l=10, r=30, t=10, b=10), xaxis=dict(title="只数"))
            st.plotly_chart(fig4, use_container_width=True)
            if len(reasons) > 15:
                with st.expander(f"查看全部跌停词频（{len(reasons)} 个词条）"):
                    st.dataframe(pd.DataFrame(reasons).rename(columns={'term': '词条', 'count': '只数'}),
                                 hide_index=True, use_container_width=True)