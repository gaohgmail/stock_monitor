# -*- coding: utf-8 -*-
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from tools.config import COL
from tools.data_loader import load_concept_data
from collections import Counter
from datetime import datetime

CONCEPT_BLACKLIST = {'深股通', '沪股通', '融资融券', '转融券标的', '标普道琼斯A股', 'MSCIA股'}

def _get_code_col(df):
    for col in [COL.CODE, '股票代码', 'code']:
        if col in df.columns:
            return col
    return None

def enrich_concept(df_zt, trade_date=None):
    if df_zt.empty:
        return df_zt
    if trade_date is None:
        trade_date = datetime.now()
    df_concept = load_concept_data(trade_date)
    if df_concept.empty:
        return df_zt
    code_col = _get_code_col(df_zt)
    if not code_col:
        return df_zt
    merge_cols = [COL.CODE, COL.CONCEPT, COL.INDUSTRY]
    reason_cols = ['历史涨停原因类别', '涨停原因类别']
    for rc in reason_cols:
        if rc in df_concept.columns and rc not in merge_cols:
            merge_cols.append(rc)
    df_merged = df_zt.merge(df_concept[merge_cols], on=COL.CODE, how='left')
    if COL.CONCEPT in df_merged.columns:
        df_merged['热点概念'] = df_merged[COL.CONCEPT]
    if COL.INDUSTRY in df_merged.columns:
        df_merged['所属行业'] = df_merged[COL.INDUSTRY]
    reason_cols = ['历史涨停原因类别', '涨停原因类别']
    for rc in reason_cols:
        if rc in df_merged.columns:
            df_merged['涨停原因'] = df_merged[rc]
            break
    return df_merged

def _dist_concept(df):
    if df.empty or '热点概念' not in df.columns:
        return {}
    concept_list = [c.strip() for concepts in df['热点概念'].fillna('') for c in str(concepts).split(';') if c.strip() and c.strip() not in CONCEPT_BLACKLIST and len(c.strip()) >= 2]
    return dict(Counter(concept_list).most_common(10))

def _dist_industry(df):
    if df.empty or '所属行业' not in df.columns:
        return {}
    return dict(df['所属行业'].fillna('').value_counts().head(10))

def _dist_reason(df):
    if df.empty:
        return pd.DataFrame()
    reason_col = None
    for col in ['历史涨停原因类别', '涨停原因类别']:
        if col in df.columns:
            reason_col = col
            break
    if not reason_col:
        return pd.DataFrame()
    reason_list = [r.strip() for reasons in df[reason_col].fillna('') for r in str(reasons).split('+') if r.strip() and len(r.strip()) >= 2]
    if not reason_list:
        return pd.DataFrame()
    df_reason = pd.DataFrame(Counter(reason_list).most_common(20), columns=['涨停原因', '出现次数'])
    return df_reason

def analyze_zhangting_stats(df):
    if df.empty:
        return {'count': 0, 'avg_amount': 0, 'max_board': 0, 'leader': '--', 'board_map': {}}
    stats = {'count': len(df), 'avg_amount': (df[COL.STD_AMOUNT].mean() / 1e8) if COL.STD_AMOUNT in df.columns else 0}
    if COL.CONSECUTIVE_LIMIT_UP_DAYS in df.columns:
        stats['max_board'] = int(df[COL.CONSECUTIVE_LIMIT_UP_DAYS].max())
        leaders = df[df[COL.CONSECUTIVE_LIMIT_UP_DAYS] == stats['max_board']][COL.NAME].tolist()
        stats['leader'] = leaders[0] if leaders else "--"
        vc = df[COL.CONSECUTIVE_LIMIT_UP_DAYS].value_counts()
        stats['board_map'] = {'首板': int(vc.get(1, 0)), '2板': int(vc.get(2, 0)), '3板': int(vc.get(3, 0)), '4板': int(vc.get(4, 0)), '5板+': int(vc[vc.index >= 5].sum())}
    else:
        stats.update({'max_board': 1, 'leader': '--', 'board_map': {'首板': len(df)}})
    return stats

def _render_metrics(stats):
    cols = st.columns(6)
    bm = stats.get('board_map', {})
    metrics = [("📈 涨停家数", f"{stats['count']}", None), ("💰 平均成交", f"{stats['avg_amount']:.2f}亿", None), ("🚀 最高板", f"{stats['max_board']}板", stats['leader']), ("⭐ 首板", f"{bm.get('首板', 0)}", None), ("⭐⭐ 2板", f"{bm.get('2板', 0)}", None), ("🔥 高板(3+)", f"{bm.get('3板',0) + bm.get('4板',0) + bm.get('5板+',0)}", None)]
    for col, (label, value, delta) in zip(cols, metrics):
        col.metric(label, value, delta=delta, delta_color="normal" if delta else "off")

def _render_bar_chart(board_map):
    if not board_map:
        return
    categories = list(board_map.keys())
    values = list(board_map.values())
    colors = ['#C8E6C9', '#81C784', '#FFB74D', '#FF8A65', '#E57373']
    fig = go.Figure(go.Bar(x=categories, y=values, text=[f"<b>{v}</b>" for v in values], textposition='inside', marker_color=colors[:len(categories)], hovertemplate="板次: %{x}<br>家数: %{y}<extra></extra>"))
    fig.update_layout(height=300, template="plotly_white", margin=dict(l=10, r=10, t=30, b=10), yaxis=dict(title="家数", showgrid=True, gridcolor='#F0F2F6'), xaxis=dict(title=None))
    st.plotly_chart(fig)

def render_zhangting_dashboard(df_zt, stats, target_date=None, stage="收盘", show_concept=False):
    if df_zt.empty:
        st.info("💡 该交易日暂无符合条件的涨停数据")
        return
    pct_col = "竞价涨幅" if stage == "竞价" else "收盘涨幅"
    st.markdown("##### 🎯 市场情绪脉搏")
    _render_metrics(stats)
    col_chart, col_info = st.columns([2, 1])
    with col_chart:
        st.markdown("##### 📊 连板梯队分布")
        _render_bar_chart(stats.get('board_map'))
    with col_info:
        st.markdown("##### 💡 盘面观察")
        if stats['max_board'] >= 5:
            st.markdown(f"""<div style="background-color: #fffbe6; border-left: 4px solid #faad14; padding: 10px; border-radius: 4px; margin: 5px 0;">核心龙头 <span style="color: #eb2f96; font-weight: bold; font-size: 16px;">【{stats['leader']}】</span> 已突破至 <span style="color: #ff4d4f; font-weight: bold; font-size: 16px;"> {stats['max_board']} </span>板，关注抱团释放。</div>""", unsafe_allow_html=True)
        elif stats['max_board'] >= 3:
            st.markdown(f"""<div style="background-color: #fffbe6; border-left: 4px solid #faad14; padding: 10px; border-radius: 4px; margin: 5px 0;">空间板处于 <span style="color: #ff4d4f; font-weight: bold; font-size: 16px;"> {stats['max_board']} </span>板，市场进入中位竞争阶段。</div>""", unsafe_allow_html=True)
        else:
            st.info("市场以首板和二板为主，处在试错期或混沌期。")
        if pct_col in df_zt.columns:
            high_pct = df_zt[df_zt[pct_col] >= 19]
            if not high_pct.empty:
                names = " | ".join(high_pct[COL.NAME].tolist())
                st.markdown(f"""<div style="background-color: #fff2e6; border: 2px solid #ff7a45; border-radius: 8px; padding: 12px; margin-top: 10px;"><b>🔥 涨幅超19%涨停股 ({len(high_pct)}只)</b><br><span>{names}</span></div>""", unsafe_allow_html=True)
    
    # 截断左右分栏，后续内容占满全宽
    st.write("")
    st.markdown("---")
    st.markdown("##### 📋 涨停梯队明细")
    
    # 先富集概念数据，获取涨停原因
    df_show = df_zt.copy()
    if target_date is not None:
        df_enriched = enrich_concept(df_zt, target_date)
        if '涨停原因' in df_enriched.columns:
            df_show = df_show.merge(df_enriched[[COL.CODE, '涨停原因']], on=COL.CODE, how='left')
    
    if COL.STD_AMOUNT in df_show.columns:
        df_show[COL.STD_AMOUNT] = df_show[COL.STD_AMOUNT] / 1e8
    
    display_cols = [COL.NAME, COL.CONSECUTIVE_LIMIT_UP_DAYS, pct_col, COL.LOCK_AMOUNT, COL.STD_AMOUNT]
    if '涨停原因' in df_show.columns:
        display_cols.append('涨停原因')
    
    valid_display = [c for c in display_cols if c in df_show.columns]
    
    col_config = {COL.NAME: st.column_config.TextColumn("名称", width="small"), 
                  COL.CONSECUTIVE_LIMIT_UP_DAYS: st.column_config.NumberColumn("连板", format="%d 🔥"), 
                  pct_col: st.column_config.NumberColumn("涨幅", format="%.2f%%"), 
                  COL.LOCK_AMOUNT: st.column_config.NumberColumn("封单(亿)", format="%.2f"), 
                  COL.STD_AMOUNT: st.column_config.NumberColumn("成交额(亿)", format="%.2f"),
                  '涨停原因': st.column_config.TextColumn("涨停原因", width="large")}
    
    sort_by = [c for c in [COL.CONSECUTIVE_LIMIT_UP_DAYS, COL.LOCK_AMOUNT] if c in df_show.columns]
    st.dataframe(df_show[valid_display].sort_values(sort_by, ascending=False) if sort_by else df_show[valid_display], column_config=col_config, hide_index=True, height=500)
    
    if stage == "收盘" and show_concept:
        render_concept_analysis_tables(df_zt, target_date)


def render_concept_analysis_tables(df_zt, target_date):
    """渲染概念分析表格（热门概念、热门行业、涨停原因分析）"""
    df_enriched = enrich_concept(df_zt, target_date)
    c1, c2, c3 = st.columns(3)
    concept_dist = _dist_concept(df_enriched)
    industry_dist = _dist_industry(df_enriched)
    reason_df = _dist_reason(df_enriched)
    with c1:
        st.markdown("##### 🔥 热门概念 TOP 10")
        if concept_dist:
            st.dataframe(pd.DataFrame(list(concept_dist.items()), columns=['概念', '涨停数']), hide_index=True, height=400)
        else:
            st.info("暂无概念数据")
    with c2:
        st.markdown("##### 🏭 热门行业 TOP 10")
        if industry_dist:
            st.dataframe(pd.DataFrame(list(industry_dist.items()), columns=['行业', '涨停数']), hide_index=True, height=400)
        else:
            st.info("暂无行业数据")
    with c3:
        st.markdown("##### 📊 涨停原因分析")
        if not reason_df.empty:
            st.dataframe(reason_df, hide_index=True, height=400)
        else:
            st.info("暂无原因数据")


# =============================================================================
# 涨停分析（升级版）：融合 v3.8 涨跌停页（原因/首末封时间/搜索/板数筛选/跌停明细）
# =============================================================================

from modules.limit_structure import build_limit_data


@st.cache_data(ttl=300, show_spinner=False)
def _load_zt_data(date_str, exclude_st):
    return build_limit_data(date_str, exclude_st=exclude_st)


_BOARD_OPTIONS = ["全部", "首板", "2板", "3板", "4板+", "一字板"]


def _filter_board(df, board_key):
    if df is None or df.empty:
        return df
    days = pd.to_numeric(df.get('连续涨停天数', 1), errors='coerce').fillna(1).astype(int)
    if board_key == '首板':
        return df[days == 1]
    if board_key == '2板':
        return df[days == 2]
    if board_key == '3板':
        return df[days == 3]
    if board_key == '4板+':
        return df[days >= 4]
    if board_key == '一字板':
        ft = df.get('首次涨停时间', pd.Series('', index=df.index)).astype(str).str.strip()
        return df[ft.map(lambda t: bool(t) and t <= '09:25:59')]
    return df


def _filter_search(df, q, reason_cols):
    if df is None or df.empty or not q:
        return df
    q = q.strip().lower()
    if not q:
        return df
    hay = pd.Series('', index=df.index, dtype=str)
    for c in ['股票代码', '股票简称'] + list(reason_cols):
        if c in df.columns:
            hay = hay + ' ' + df[c].astype(str).fillna('')
    return df[hay.str.lower().str.contains(q, regex=False)]


def _prep_up_display(df, pct_col, has_yest_board=True, auction=False):
    d = df.copy()
    d['代码'] = d['股票代码'].astype(str).str.replace(r'^(sz|sh|bj)', '', regex=True)
    cols = ['代码', '股票简称', pct_col]
    if has_yest_board and '昨日连板天数' in d.columns:
        cols.append('昨日连板天数')
    cols.append('连续涨停天数')
    for c in ['涨停原因类别', '首次涨停时间', '最终涨停时间']:
        if c in d.columns:
            cols.append(c)
    cols += ['金额(亿)', '竞价放量倍数' if auction else '放量倍数', '封单额(亿)']
    cols = [c for c in cols if c in d.columns]
    d = d[cols].rename(columns={
        '股票简称': '名称', pct_col: '涨幅', '连续涨停天数': '连板',
        '昨日连板天数': '昨连板', '涨停原因类别': '涨停原因',
        '首次涨停时间': '首封时间', '最终涨停时间': '末封时间',
        '竞价放量倍数': '放量倍数',
    })
    sort_cols = [c for c in ['连板', '封单额(亿)'] if c in d.columns]
    if sort_cols:
        d = d.sort_values(sort_cols, ascending=False)
    return d


def _show_up_table(d, auction=False, height=420):
    col_cfg = {
        '代码': st.column_config.TextColumn("代码", width="small"),
        '名称': st.column_config.TextColumn("名称", width="small"),
        '涨幅': st.column_config.NumberColumn("涨幅", format="%.2f%%"),
        '连板': st.column_config.NumberColumn("连板", format="%d板"),
        '昨连板': st.column_config.NumberColumn("昨连板", format="%d板"),
        '涨停原因': st.column_config.TextColumn("涨停原因", width="large"),
        '首封时间': st.column_config.TextColumn("首封时间", width="small"),
        '末封时间': st.column_config.TextColumn("末封时间", width="small"),
        '金额(亿)': st.column_config.NumberColumn("金额(亿)", format="%.2f"),
        '放量倍数': st.column_config.NumberColumn("放量倍数", format="%.2f"),
        '封单额(亿)': st.column_config.NumberColumn("封单额(亿)", format="%.2f"),
    }
    st.dataframe(d, hide_index=True, use_container_width=True, height=height,
                 column_config={k: v for k, v in col_cfg.items() if k in d.columns})


def _up_section(df, title, pct_col, search_key, board_key, auction=False):
    st.markdown(f"#### {title}")
    if df is None or df.empty:
        st.info("暂无数据")
        return
    c1, c2 = st.columns([2, 3])
    with c1:
        q = st.text_input("搜索代码 / 名称 / 涨停原因", key=search_key, placeholder="输入关键词过滤")
    with c2:
        board = st.radio("板数筛选", _BOARD_OPTIONS, key=board_key, horizontal=True, label_visibility="collapsed")
    view = _filter_search(df, q, ['涨停原因类别'])
    view = _filter_board(view, board)
    st.caption(f"显示 {len(view)} / {len(df)} 只 · 表格含涨停原因与首次/最终封板时间")
    if view.empty:
        st.info("当前筛选条件下无个股")
        return
    _show_up_table(_prep_up_display(view, pct_col, auction=auction), auction=auction)


def render_limit_analysis(target_dt):
    """涨停分析页：收盘/竞价涨停明细 + 跌停明细 + 概念/行业/原因 TOP10 + 连板分布与盘面观察。"""
    date_str = target_dt.strftime('%Y-%m-%d') if hasattr(target_dt, 'strftime') else str(target_dt)[:10]
    st.subheader(f"🔥 涨停分析 · {date_str}")

    c0, c1 = st.columns([1.2, 4])
    with c0:
        exclude_st = st.toggle("去除 ST / *ST", value=False, key="zt_exclude_st")
    with c1:
        st.caption("升级版：融合 v3.8 涨跌停页（涨停原因 / 首末封时间 / 搜索 / 板数筛选 / 跌停明细）与旧版概念行业统计")

    with st.spinner("读取涨跌停数据..."):
        data = _load_zt_data(date_str, exclude_st)

    if data.get('stage_hint'):
        st.warning(data['stage_hint'])
    if data.get('hint') and data['close'].empty and data['auction'].empty:
        st.info(data['hint'])
        return

    df_close = data['close']
    df_auc = data['auction']
    df_down = data['close_down']
    df_auc_down = data['auction_down']
    ov = data['overview']

    # ---------- 摘要 ----------
    s1, s2, s3, s4 = st.columns(4)
    s1.metric("收盘涨停", f"{len(df_close)}")
    s2.metric("收盘跌停", f"{len(df_down)}")
    s3.metric("竞价涨停", f"{len(df_auc)}")
    s4.metric("竞价跌停", f"{len(df_auc_down)}")

    # ---------- 1. 收盘涨停 ----------
    _up_section(df_close, "📋 收盘涨停明细", "收盘涨幅", "zt_close_search", "zt_close_board")

    st.markdown("---")
    # ---------- 2. 竞价涨停 ----------
    _up_section(df_auc, "⚡ 竞价涨停明细", "竞价涨幅", "zt_auc_search", "zt_auc_board", auction=True)

    st.markdown("---")
    # ---------- 3. 跌停明细 ----------
    st.markdown("#### 📉 跌停明细")
    if df_down is None or df_down.empty:
        st.info("当日无收盘跌停")
    else:
        q_down = st.text_input("搜索跌停代码 / 名称 / 跌停原因", key="zt_down_search", placeholder="输入关键词过滤")
        v_down = _filter_search(df_down, q_down, ['跌停原因类型'])
        st.caption(f"显示 {len(v_down)} / {len(df_down)} 只")
        if not v_down.empty:
            d = v_down.copy()
            d['代码'] = d['股票代码'].astype(str).str.replace(r'^(sz|sh|bj)', '', regex=True)
            show_cols = ['代码', '股票简称', '收盘跌幅', '连续跌停天数', '跌停原因类型',
                         '首次跌停时间', '最终跌停时间', '封单额(亿)', '市值(亿)']
            d = d[[c for c in show_cols if c in d.columns]].rename(columns={
                '股票简称': '名称', '收盘跌幅': '跌幅', '连续跌停天数': '连跌天数',
                '跌停原因类型': '跌停原因', '首次跌停时间': '首跌时间', '最终跌停时间': '末跌时间',
                '封单额(亿)': '封单额(亿)', '市值(亿)': '市值(亿)',
            })
            st.dataframe(d, hide_index=True, use_container_width=True, height=360, column_config={
                '跌幅': st.column_config.NumberColumn("跌幅", format="%.2f%%"),
                '连跌天数': st.column_config.NumberColumn("连跌天数", format="%d天"),
                '封单额(亿)': st.column_config.NumberColumn("封单额(亿)", format="%.2f"),
                '市值(亿)': st.column_config.NumberColumn("市值(亿)", format="%.1f"),
                '跌停原因': st.column_config.TextColumn("跌停原因", width="large"),
            })
    if df_auc_down is not None and not df_auc_down.empty:
        with st.expander(f"竞价跌停明细（{len(df_auc_down)} 只）"):
            d = df_auc_down.copy()
            d['代码'] = d['股票代码'].astype(str).str.replace(r'^(sz|sh|bj)', '', regex=True)
            d = d[['代码', '股票简称', '竞价跌幅', '市值(亿)']].rename(
                columns={'股票简称': '名称', '竞价跌幅': '竞价跌幅', '市值(亿)': '市值(亿)'})
            st.dataframe(d, hide_index=True, use_container_width=True,
                         column_config={'竞价跌幅': st.column_config.NumberColumn(format="%.2f%%"),
                                        '市值(亿)': st.column_config.NumberColumn(format="%.1f")})

    st.markdown("---")
    # ---------- 4. 概念 / 行业 / 涨停原因 TOP10 ----------
    st.markdown("#### 🧩 涨停题材分布（同花顺所属概念 / 行业 / 涨停原因）")
    if df_close is None or df_close.empty:
        st.info("收盘涨停数据尚未生成，暂无题材分布")
    else:
        render_concept_analysis_tables(df_close, target_dt)

    st.markdown("---")
    # ---------- 5. 连板分布与盘面观察（保留旧版能力） ----------
    st.markdown("#### 📊 连板分布与盘面观察")
    if df_close is None or df_close.empty:
        st.info("当日无收盘涨停数据")
    else:
        col_a, col_b = st.columns([2, 1])
        with col_a:
            bs = pd.DataFrame(data.get('board_stats') or [])
            if not bs.empty:
                fig = go.Figure(go.Bar(
                    x=bs['board'], y=bs['count'],
                    text=[f"<b>{v}</b>" for v in bs['count']], textposition='inside',
                    marker_color=['#90CAF9', '#FFB74D', '#FF8A65', '#E57373', '#B71C1C'][:len(bs)],
                    hovertemplate="%{x}<br>家数 %{y}<extra></extra>",
                ))
                fig.update_layout(height=300, template="plotly_white",
                                  margin=dict(l=10, r=10, t=20, b=10), yaxis=dict(title="家数"))
                st.plotly_chart(fig, use_container_width=True)
        with col_b:
            mb = ov['max_board']
            leaders = df_close[df_close['连续涨停天数'] == mb]['股票简称'].tolist() if mb else []
            leader_txt = leaders[0] if leaders else '--'
            if mb >= 5:
                st.markdown(f"""<div style="background-color:#fffbe6;border-left:4px solid #faad14;padding:10px;border-radius:4px;">
                核心龙头 <b style="color:#eb2f96">【{leader_txt}】</b> 已突破至 <b style="color:#ff4d4f">{mb}</b> 板，关注抱团释放。</div>""",
                            unsafe_allow_html=True)
            elif mb >= 3:
                st.markdown(f"""<div style="background-color:#fffbe6;border-left:4px solid #faad14;padding:10px;border-radius:4px;">
                空间板处于 <b style="color:#ff4d4f">{mb}</b> 板（{leader_txt}），市场进入中位竞争阶段。</div>""",
                            unsafe_allow_html=True)
            else:
                st.info("市场以首板和二板为主，处在试错期或混沌期。")
            high_pct = df_close[df_close['收盘涨幅'] >= 19] if '收盘涨幅' in df_close.columns else pd.DataFrame()
            if not high_pct.empty:
                names = " | ".join(high_pct['股票简称'].tolist())
                st.markdown(f"""<div style="background-color:#fff2e6;border:2px solid #ff7a45;border-radius:8px;padding:12px;margin-top:10px;">
                <b>🔥 涨幅超19%涨停股 ({len(high_pct)}只)</b><br><span>{names}</span></div>""",
                            unsafe_allow_html=True)
