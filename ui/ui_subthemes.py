# -*- coding: utf-8 -*-
# ui/ui_subthemes.py
# 题材结构页面（移植自 CNB 旧仓 v3.8 题材结构 Tab：大类汇总 / 主线四条件 / 小类按日矩阵 / 梯队厚度 / 横切温度计 / 当日涨跌停词频）

import html

import pandas as pd
import streamlit as st

from modules import subthemes


def _esc(s):
    return html.escape(str(s if s is not None else ''))


@st.cache_data(ttl=600, show_spinner=False)
def _limit_dates():
    return subthemes.available_dates(250)


@st.cache_data(ttl=600, show_spinner=False)
def _analyze(date_str, window, mode):
    return subthemes.analyze(date_str, window=window, mode=mode)


@st.cache_data(ttl=600, show_spinner=False)
def _wordfreq(date_str):
    return subthemes.daily_wordfreq(date_str)


def _heat_style(n, row_max):
    if not n:
        return 'color:#ccc'
    r = (n / row_max) if row_max else 0
    if r >= 0.66:
        return 'background:#f8d7da;color:#a51c1c;font-weight:700'
    if r >= 0.33:
        return 'background:#fff3cd;color:#856404;font-weight:600'
    return 'color:#333'


def _matrix_html(subs, dates, as_of):
    if not subs or not dates:
        return ''
    last_date = dates[-1]
    h = ('<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse;font-size:12px">'
         '<thead><tr style="background:#f0f4ff">'
         '<th style="text-align:left;padding:6px 8px;white-space:nowrap">小类</th>'
         '<th style="text-align:left;padding:6px 8px;white-space:nowrap">大类</th>'
         '<th style="text-align:right;padding:6px 8px">合计</th>')
    for d in dates:
        style = 'background:#f8d7da;color:#a51c1c' if d == last_date else ''
        h += f'<th style="text-align:right;padding:6px 6px;white-space:nowrap;{style}">{d[5:]}</th>'
    h += '</tr></thead><tbody>'
    for s in subs:
        row_max = max(s['days'] + [1])
        h += (f'<tr style="border-bottom:1px solid #eef0f3">'
              f'<td style="padding:5px 8px;white-space:nowrap"><b>{_esc(s["sub"])}</b></td>'
              f'<td style="padding:5px 8px;color:#888;white-space:nowrap">{_esc(s["big"])}</td>'
              f'<td style="text-align:right;padding:5px 8px"><b>{s["total"]}</b></td>')
        for i, n in enumerate(s['days']):
            stl = _heat_style(n, row_max)
            border = 'border-left:1px solid #f5c2c7;' if dates[i] == last_date else ''
            h += f'<td style="text-align:right;padding:5px 6px;{stl};{border}">{n}</td>'
        h += '</tr>'
    h += '</tbody></table></div>'
    return h


def _thermo_html(thermos, dates):
    if not thermos or not dates:
        return ''
    h = ('<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse;font-size:12px">'
         '<thead><tr style="background:#f7f0ff">'
         '<th style="text-align:left;padding:6px 8px;white-space:nowrap">横切标签</th>'
         '<th style="text-align:right;padding:6px 8px">窗口例次</th>'
         '<th style="text-align:right;padding:6px 8px">当日</th>')
    for d in dates:
        h += f'<th style="text-align:right;padding:6px 6px;white-space:nowrap">{d[5:]}</th>'
    h += '</tr></thead><tbody>'
    for t in thermos:
        row_max = max(t['days'] + [1])
        tcol = '#d62728' if t['today'] else '#999'
        h += (f'<tr style="border-bottom:1px solid #eef0f3">'
              f'<td style="padding:5px 8px;white-space:nowrap"><b>{_esc(t["label"])}</b></td>'
              f'<td style="text-align:right;padding:5px 8px"><b>{t["total"]}</b></td>'
              f'<td style="text-align:right;padding:5px 8px;color:{tcol};font-weight:600">{t["today"]}</td>')
        for n in t['days']:
            h += f'<td style="text-align:right;padding:5px 6px;{_heat_style(n, row_max)}">{n}</td>'
        h += '</tr>'
    h += '</tbody></table></div>'
    return h


def _big_table_df(bigs, as_of):
    if not bigs:
        return pd.DataFrame()
    today_lbl = as_of[5:]
    rows = [{
        '大类': b['big'],
        '窗口例次': b['count'],
        '占比%': b['share'],
        '2板+': b['two_plus'],
        '最高板': b['max_board'],
        '活跃日': b['active_days'],
        f'当日({today_lbl})': b['today'],
    } for b in bigs]
    return pd.DataFrame(rows)


def _wordfreq_table(terms, total, color, empty_text):
    if not terms:
        return None, empty_text
    rows = [{
        '词条': x['term'],
        '次数': x['count'],
        '占比%': x['share'],
    } for x in terms]
    return pd.DataFrame(rows), None


def render_subthemes(target_dt):
    """题材结构页：9 大类 / 22 小类归类、主线四条件判定、按日矩阵、梯队厚度、横切温度计。"""
    date_str = target_dt.strftime('%Y-%m-%d') if hasattr(target_dt, 'strftime') else str(target_dt)[:10]
    st.subheader(f"🧬 题材结构 · {date_str}")
    st.caption("全市场涨停按涨停原因归类（9 大类 / 22 小类）· 主线四条件：厚度居首 + 窗口全勤 + 梯队成立 + 当日占比≥20%")

    # ---------- 控件 ----------
    c1, c2, c3 = st.columns([1, 1.6, 3])
    with c1:
        window = st.selectbox("回看窗口（交易日）", [5, 10, 15, 20, 30], index=1, key="sub_window")
    with c2:
        mode_labels = {
            subthemes._MODES['main']: 'main',
            subthemes._MODES['top2_dedup']: 'top2_dedup',
            subthemes._MODES['full_terms']: 'full_terms',
        }
        mode_lbl = st.selectbox("归类口径", list(mode_labels.keys()), index=0, key="sub_mode")
        mode = mode_labels[mode_lbl]

    # 所选日期若没有收盘涨跌停数据，自动回退到最近有数据的交易日
    eff_date = date_str
    try:
        dates_avail = _limit_dates()
        has_set = {x['date'] for x in dates_avail if x.get('has_limit')}
        if date_str not in has_set and has_set:
            prior = [d for d in sorted(has_set) if d <= date_str]
            eff_date = prior[-1] if prior else max(has_set)
    except Exception:
        pass

    with c3:
        if eff_date != date_str:
            st.warning(f"{date_str} 无收盘涨跌停数据，已自动使用最近有数据交易日 **{eff_date}**")
        else:
            st.caption(f"统计日期：{eff_date} · 口径：{mode_lbl}")

    with st.spinner("计算题材结构..."):
        resp = _analyze(eff_date, window, mode)
        wf = _wordfreq(eff_date)

    if not resp or resp.get('hint'):
        st.info(resp.get('hint') if resp else '暂无题材结构数据')
        return

    m = resp['meta']
    dates = m.get('window_dates') or []
    as_of = m.get('as_of') or eff_date
    today_lbl = as_of[5:]
    st.caption(
        f"{mode_lbl} ｜ 窗口 {dates[0]} ~ {as_of}（{m['window']} 个交易日）｜ 涨停例次 {m['total_limit_rows']} ｜ "
        f"归类行 {m['classified_rows']}（覆盖率 {m['coverage']}%）｜ 去重个股 {m['dedup_stocks']}"
    )

    # ---------- 主线判定 ----------
    if mode == 'main':
        if m.get('mainline'):
            names = '、'.join(m['mainline'])
            st.markdown(
                f'<div style="background:#f8d7da;border:1px solid #f5c2c7;color:#842029;padding:10px 14px;'
                f'border-radius:8px;margin-bottom:12px;font-weight:700">主线判定：{_esc(names)}'
                f'<span style="font-weight:400;font-size:12px;margin-left:8px;color:#a51c1c">'
                f'四条件同时成立：厚度居首 + 窗口全勤 + 梯队成立 + 当日占比≥{m["share_threshold"]:.0f}%</span></div>',
                unsafe_allow_html=True)
        else:
            st.markdown(
                f'<div style="background:#fff3cd;border:1px solid #ffecb5;color:#664d03;padding:10px 14px;'
                f'border-radius:8px;margin-bottom:12px;font-weight:700">当前无同时满足四条件的主线'
                f'<span style="font-weight:400;font-size:12px;margin-left:8px">（厚度居首 / 窗口全勤 / 梯队成立 / '
                f'当日占比≥{m["share_threshold"]:.0f}%）</span></div>',
                unsafe_allow_html=True)

    # ---------- 大类汇总 + 当日词频 ----------
    col_l, col_r = st.columns([1.35, 1])
    with col_l:
        st.markdown(f"#### 🗂️ 大类汇总（主大类 · {window} 日窗口）")
        df_big = _big_table_df(resp.get('bigs') or [], as_of)
        if not df_big.empty:
            st.dataframe(df_big, hide_index=True, use_container_width=True, column_config={
                '占比%': st.column_config.NumberColumn(format="%.1f%%"),
            })
        if resp.get('cross_bigs'):
            st.markdown("##### 横切标签（泛催化 / 主题标签）")
            st.caption("仅作温度读数，不参与主线判定")
            st.dataframe(_big_table_df(resp['cross_bigs'], as_of), hide_index=True, use_container_width=True,
                         column_config={'占比%': st.column_config.NumberColumn(format="%.1f%%")})
    with col_r:
        st.markdown("#### 🔤 当日涨跌停词频统计")
        st.caption(f"{as_of} · 原始词条按 +＋;； 拆分、同票同词去重，多标签不按家数相加")
        if not wf or wf.get('hint'):
            st.info((wf or {}).get('hint') or f"{as_of} 无涨跌停词频数据")
        else:
            up_df, up_empty = _wordfreq_table(wf.get('up_terms') or [], wf.get('up_total'), '#d62728', '当日无涨停')
            st.markdown(f"**涨停原因词频（{wf.get('up_total', 0)} 只）**")
            if up_df is not None:
                st.dataframe(up_df.head(12), hide_index=True, use_container_width=True, height=240,
                             column_config={'占比%': st.column_config.NumberColumn(format="%.1f%%")})
            else:
                st.caption(up_empty)
            dn_df, dn_empty = _wordfreq_table(wf.get('down_terms') or [], wf.get('down_total'), '#2ca02c', '当日无跌停')
            st.markdown(f"**跌停原因词频（{wf.get('down_total', 0)} 只）**")
            if dn_df is not None:
                st.dataframe(dn_df.head(12), hide_index=True, use_container_width=True, height=240,
                             column_config={'占比%': st.column_config.NumberColumn(format="%.1f%%")})
            else:
                st.caption(dn_empty)

    st.markdown("---")

    # ---------- 主线四条件判定 ----------
    subs = resp.get('subs') or []
    if mode == 'main' and subs:
        st.markdown("#### 🏁 主线四条件判定")
        st.caption("厚度=窗口例次居首 · 活跃=窗口全勤 · 高度=有2板+且最高板≥2 · 占比=当日占全场涨停≥20%")
        rows = []
        for s in subs:
            c = s.get('conditions') or {}
            rows.append({
                '判定': '主线' if s.get('mainline') else f"{s.get('pass_count', 0)}/4",
                '小类': s['sub'],
                '大类': s['big'],
                '窗口例次': s['total'],
                '厚度排名': s.get('thickness_rank'),
                '活跃日': f"{s['active_days']}/{len(dates)}",
                '2板+': s['two_plus'],
                '最高板': s['max_board'],
                '当日只数': s['today'],
                '当日占比%': s['today_share'],
                '厚度': '✓' if c.get('thickness') else '✗',
                '活跃': '✓' if c.get('activity') else '✗',
                '高度': '✓' if c.get('height') else '✗',
                '占比': '✓' if c.get('share') else '✗',
            })
        df_ml = pd.DataFrame(rows)
        try:
            styler = df_ml.style.apply(
                lambda r: ['background-color:#fff5f5;font-weight:600'] * len(r) if r['判定'] == '主线' else [''] * len(r),
                axis=1)
            st.dataframe(styler, hide_index=True, use_container_width=True, column_config={
                '当日占比%': st.column_config.NumberColumn(format="%.1f%%"),
            })
        except Exception:
            st.dataframe(df_ml, hide_index=True, use_container_width=True, column_config={
                '当日占比%': st.column_config.NumberColumn(format="%.1f%%"),
            })

        # ---------- 小类按日命中矩阵 ----------
        st.markdown("#### 🧮 小类按日命中矩阵")
        st.caption("行按窗口合计排序，末列为当日（红底=当日列）；单元格底色按行内最大值分档")
        st.markdown(_matrix_html(subs, dates, as_of), unsafe_allow_html=True)

        # ---------- 各小类梯队厚度与代表票 ----------
        st.markdown("#### 🪜 各小类梯队厚度与代表票")
        st.caption(f"窗口最高板=窗口内该小类最高板；当日最高板={today_lbl} 当日该小类最高连板；连板代表取 2 板+ 前 10")
        rows2 = []
        for s in subs:
            leaders = s.get('leaders') or []
            leaders_txt = '、'.join(
                f"{x['name']}({x['lbc']}板,{str(x['date'])[5:]}{'，当日最高' if str(x['date']) == as_of and x['lbc'] >= 2 and x['lbc'] == (s.get('today_max_board') or 0) else ''})"
                for x in leaders) or '—'
            today_stocks = s.get('today_stocks') or []
            today_txt = '、'.join(
                f"{x['name']}({x['lbc']}板)" if x['lbc'] >= 2 else x['name'] for x in today_stocks) or '—'
            rows2.append({
                '小类': s['sub'], '大类': s['big'], '窗口例次': s['total'], '2板+': s['two_plus'],
                '窗口最高板': s['max_board'], '当日最高板': s.get('today_max_board') or None,
                '活跃日': s['active_days'], '当日只数': s['today'],
                '连板代表（板数,日期）': leaders_txt,
                f'当日涨停（{today_lbl}）': today_txt,
            })
        st.dataframe(pd.DataFrame(rows2), hide_index=True, use_container_width=True, column_config={
            '窗口最高板': st.column_config.NumberColumn(format="%d板"),
            '当日最高板': st.column_config.NumberColumn(format="%d板"),
            '连板代表（板数,日期）': st.column_config.TextColumn(width="large"),
            f'当日涨停（{today_lbl}）': st.column_config.TextColumn(width="large"),
        })
    elif mode == 'top2_dedup' and subs:
        st.markdown("#### 🧮 小类按日命中矩阵（校验口径：前两原因去重）")
        st.markdown(_matrix_html(subs, dates, as_of), unsafe_allow_html=True)
    else:
        st.caption("当前口径为「全词条·每票每类去重」，仅展示大类汇总、横切温度计与当日词频。")

    # ---------- 横切温度计 ----------
    thermos = resp.get('thermometers') or []
    if thermos:
        st.markdown("#### 🌡️ 横切温度计")
        st.caption("横切属性可叠加，不进主大类、不参与主线判定")
        st.markdown(_thermo_html(thermos, dates), unsafe_allow_html=True)