# -*- coding: utf-8 -*-
import importlib
import sys
from pathlib import Path

import streamlit as st

# ==================== 0. 手机版后缀入口 ====================
# 访问 ...streamlit.app/?mobile 时直接进入手机版；不带后缀保持原桌面端不变。
if "mobile" in st.query_params and str(st.query_params.get("mobile", "1")).lower() not in ("0", "false", "no"):
    project_root = Path(__file__).parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    from mobile_app import main as _mobile_main
    _mobile_main()
    st.stop()

# ==================== 1. 页面配置 ====================
st.set_page_config(page_title="Quant V3 复盘系统", layout="wide", initial_sidebar_state="auto")

# ==================== 2. 导入 UI 模块 ====================

# 添加项目根目录到 Python 路径
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from tools.data_loader import get_trade_dates
from tools.date_utils import ensure_datetime
from core.service_layer import market_service
from ui.ui_sentiment_v2 import render_sentiment_dashboard
from ui.ui_sentiment_analysis_deep import render_sentiment_analysis_deep
from ui.ui_top15gupiao_v2 import render_top15_dashboard
from ui.ui_concepts import render_concept_dashboard
from ui.ui_concept_analysis_deep import render_concept_analysis_deep

# ==================== 3. 通用样式与懒加载 ====================
GLOBAL_CSS = """<style>
.block-container { padding-top: 1.4rem; padding-bottom: 2.5rem; }
[data-testid="stSidebar"] { border-right: 1px solid #e6e9ef; }
[data-testid="stSidebar"] .stButton > button {
    justify-content: flex-start; text-align: left; border-radius: 8px;
    padding: 0.38rem 0.72rem; font-size: 0.92rem;
}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
    margin-top: 0.6rem; margin-bottom: 0.1rem; font-size: 11px; letter-spacing: 1px;
}
div[data-testid="stMetricValue"] { font-size: 1.55rem; }
.js-plotly-plot .modebar { display: none !important; }

@media (max-width: 768px) {
    [data-testid="stMainBlockContainer"] { padding: 3.9rem 0.65rem 2rem !important; }
    [data-testid="stMain"] h3 { font-size: 1.15rem !important; line-height: 1.35 !important; margin-bottom: .35rem !important; }
    [data-testid="stMain"] h5 { font-size: .95rem !important; margin: .55rem 0 .25rem !important; }
    [data-testid="stMain"] [data-testid="stMarkdownContainer"] p { font-size: 12.5px; line-height: 1.55; }
    [data-testid="stMain"] [data-testid="stAlertContainer"] { padding: .55rem .65rem !important; font-size: 12px; line-height: 1.5; }
    [data-testid="stMain"] hr { margin: .5rem 0 !important; }
    [data-testid="stMain"] [data-testid="stPlotlyChart"] { margin-bottom: 2px; }
    [data-testid="stMain"] .stPlotlyChart, [data-testid="stMain"] .js-plotly-plot { max-width: 100% !important; }
    [data-testid="stMain"] .js-plotly-plot { touch-action: pan-y; }

    /* 情绪 KPI 卡片：手机端两列布局 */
    .st-key-kpi_auction [data-testid="stHorizontalBlock"],
    .st-key-kpi_close [data-testid="stHorizontalBlock"] {
        display: flex !important;
        flex-direction: row !important;
        flex-wrap: wrap !important;
        gap: 8px !important;
        align-items: stretch !important;
    }
    .st-key-kpi_auction [data-testid="stColumn"],
    .st-key-kpi_close [data-testid="stColumn"] {
        flex: 0 0 calc(50% - 4px) !important;
        width: calc(50% - 4px) !important;
        min-width: 0 !important;
    }
    .st-key-kpi_auction .qm-card,
    .st-key-kpi_close .qm-card {
        margin-bottom: 0 !important;
        box-shadow: 0 1px 3px rgba(15,23,42,.08) !important;
    }
    .st-key-kpi_auction .qm-card-content,
    .st-key-kpi_close .qm-card-content { padding: 7px 8px 4px 8px !important; }
    .st-key-kpi_auction .qm-card-label,
    .st-key-kpi_close .qm-card-label { font-size: 11px !important; }
    .st-key-kpi_auction .qm-card-value,
    .st-key-kpi_close .qm-card-value { font-size: 18px !important; line-height: 1.15; }
    .st-key-kpi_auction .qm-card-delta,
    .st-key-kpi_close .qm-card-delta { font-size: 12px !important; margin-top: 2px !important; }
    .st-key-kpi_auction .qm-card-pct,
    .st-key-kpi_close .qm-card-pct { font-size: 10px !important; padding: 3px 4px !important; line-height: 1.25; white-space: normal !important; }
    .st-key-kpi_auction .qm-card-pctrow > div,
    .st-key-kpi_close .qm-card-pctrow > div { font-size: 9px !important; padding: 3px 2px !important; }

    /* 侧边栏日期导航：手机端保持一行 */
    [data-testid="stSidebar"] [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; align-items: center; }
    [data-testid="stSidebar"] [data-testid="stHorizontalBlock"] [data-testid="stColumn"] {
        flex: 1 1 0% !important; width: auto !important; min-width: 0 !important;
    }
    [data-testid="stSidebar"] [data-testid="stHorizontalBlock"] [data-testid="stColumn"]:first-child,
    [data-testid="stSidebar"] [data-testid="stHorizontalBlock"] [data-testid="stColumn"]:last-child {
        flex: 0 0 40px !important; width: 40px !important;
    }
    [data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button { padding: .25rem !important; min-width: 0 !important; }
}
</style>"""


def _render_lazy_page(module_name: str, func_name: str, target_dt, label: str):
    """路由内懒加载页面模块，导入/初始化失败时给出清晰错误而不是整页崩溃。"""
    try:
        mod = importlib.import_module(module_name)
        getattr(mod, func_name)(target_dt)
    except Exception as e:  # noqa: BLE001 - 页面级兜底，错误展示给用户
        st.error(f"{label}页加载失败：{type(e).__name__}: {e}")
        st.stop()

# ==================== 4. 主程序 ====================
def main():
    st.markdown(GLOBAL_CSS, unsafe_allow_html=True)

    # --- 侧边栏：全局控制 ---
    with st.sidebar:
        st.title("📊 Quant V3")
        st.caption("A股复盘工作台 · 数据按需从公开数据仓加载")
        
        # 获取日历数据
        all_dates = get_trade_dates(count=60)
        if not all_dates:
            st.error("无法加载交易日历")
            return

        # 初始化 Session State（日期不在最近交易日窗口时回退到最新）
        if st.session_state.get('selected_date') not in all_dates:
            st.session_state.selected_date = all_dates[-1]

        # --- 侧边栏：日期导航 ---
        st.markdown("📅 **日期导航**")
        current_idx = all_dates.index(st.session_state.selected_date)
        
        # 1. 使用 vertical_alignment="center" 解决高度不一问题
        # 2. 比例 [1, 3, 1] 让日期框居中
        col1, col2, col3 = st.columns([1, 3, 1], vertical_alignment="center")
        
        with col1:
            if st.button("◀", key="prev_day", disabled=current_idx <= 0):
                if current_idx > 0:  # 双重检查防止越界
                    st.session_state.selected_date = all_dates[current_idx - 1]
                    st.rerun()  # 强制刷新以更新日期框的 value
        
        with col2:
            # 联动关键点：value 绑定 session_state.selected_date
            # 不要给这个 date_input 设置 key，或者 key 不要和 session_state 变量同名
            selected_date_raw = st.date_input(
                "选择日期",
                value=st.session_state.selected_date,
                min_value=all_dates[0],
                max_value=all_dates[-1],
                label_visibility="collapsed"
            )
            # 实时同步：如果手动改了日期框，立即更新 session_state
            if ensure_datetime(selected_date_raw) != st.session_state.selected_date:
                st.session_state.selected_date = ensure_datetime(selected_date_raw)
                st.rerun()
        
        with col3:
            if st.button("▶", key="next_day", disabled=current_idx >= len(all_dates)-1):
                if current_idx < len(all_dates) - 1:  # 双重检查防止越界
                    st.session_state.selected_date = all_dates[current_idx + 1]
                    st.rerun()

        st.markdown("---")
        
        # 3. 页面路由导航（按复盘链路分组：情绪 → 涨停 → 题材 → 个股）
        if 'current_page' not in st.session_state:
            st.session_state.current_page = "市场情绪"

        page_groups = [
            ("📊 情绪", [
                ("📈 市场情绪", "市场情绪"),
                ("🔬 情绪深度分析", "情绪深度分析"),
            ]),
            ("🔥 涨停", [
                ("🔥 涨停分析", "涨停分析"),
                ("🧱 涨停结构", "涨停结构"),
                ("⛰️ 涨停峰谷", "涨停峰谷"),
            ]),
            ("🌪️ 题材", [
                ("🌪️ 题材共振", "题材共振"),
                ("🔬 题材深度分析", "题材深度分析"),
                ("🧬 题材结构", "题材结构"),
            ]),
            ("🏆 个股", [
                ("🏆 个股趋势", "个股趋势"),
            ]),
        ]
        for group_label, pages in page_groups:
            st.caption(group_label)
            for label, p_name in pages:
                if st.button(label, width="stretch", key=f"nav_{p_name}",
                             type="primary" if st.session_state.current_page == p_name else "secondary"):
                    st.session_state.current_page = p_name
                    st.rerun()
        
        st.markdown("---")
        
        # 4. 数据刷新控制
        st.subheader("🔄 数据刷新")
        if st.button("🧹 清除缓存并刷新", width="stretch", type="secondary"):
            market_service.clear_memory_cache()
            st.cache_data.clear()
            st.toast("缓存已清空，正在刷新…")
            st.rerun()

        cache_info = market_service.cache.info()
        st.caption(f"本地缓存：{cache_info['count']} 项")
        
        st.markdown("---")
        


    # 当前确定的日期和字符串
    target_dt = st.session_state.selected_date
    date_str = target_dt.strftime('%Y-%m-%d')
    page = st.session_state.current_page

    # --- 主界面路由分发 ---
    
    # 场景 1: 市场情绪
    if page == "市场情绪":
        valid_dates = [d for d in all_dates if d <= target_dt][-60:]
        with st.spinner("加载趋势中..."):
            df_trend = market_service.get_market_sentiment(list(valid_dates))
            render_sentiment_dashboard(df_trend)
    
    # 场景 1.5: 情绪深度分析
    elif page == "情绪深度分析":
        render_sentiment_analysis_deep()

    # 场景 2: 个股趋势 (修复点：找回 Top15 计算与渲染逻辑)
    elif page == "个股趋势":
        st.subheader(f"🏆 Top15 个股趋势分析 ({date_str})")

        # 调用服务层获取数据（服务层会自动触发计算）
        df_top15 = market_service.get_top15_data(target_dt, trend_days=30)
        
        if df_top15.empty:
            st.warning("⚠️ 暂无Top15数据")
        else:
            # 区分竞价和收盘数据
            df_auc = df_top15[df_top15['类型'] == '竞价'].copy()
            df_cls = df_top15[df_top15['类型'] == '收盘'].copy()
            
            # 判断数据完整性
            has_auc = not df_auc.empty
            has_cls = not df_cls.empty
            
            if has_auc and has_cls:
                # 完整数据
                render_top15_dashboard(df_auc, df_cls, target_date=target_dt)
            elif has_auc and not has_cls:
                # 只有竞价数据
                st.info("📊 只有竞价数据，收盘数据将在15:00后自动更新")
                render_top15_dashboard(df_auc, df_cls, target_date=target_dt)
            elif not has_auc and has_cls:
                # 只有收盘数据（异常情况）
                st.warning("⚠️ 缺少竞价数据")
                render_top15_dashboard(df_auc, df_cls, target_date=target_dt)
            else:
                st.warning("⚠️ 暂无Top15数据")

    # 场景 3: 涨停分析（升级：融合 v3.8 涨跌停页 + 旧版涨停统计/概念分析）
    elif page == "涨停分析":
        _render_lazy_page("ui.ui_zhangting", "render_limit_analysis", target_dt, "涨停分析")

    # 场景 3.5: 涨停结构（新页：概览对比 / 连板梯队 / 时间结构 / 封单结构 / 跌停结构）
    elif page == "涨停结构":
        _render_lazy_page("ui.ui_limit_structure", "render_limit_structure", target_dt, "涨停结构")

    # 场景 3.6: 涨停峰谷（新页：涨停原因词频峰谷 / 阶段判定 / 每日最高板 / 峰值复盘）
    elif page == "涨停峰谷":
        _render_lazy_page("ui.ui_limit_peaks", "render_limit_peaks", target_dt, "涨停峰谷")

    # 场景 4: 题材共振
    elif page == "题材共振":
        render_concept_dashboard(target_dt)

    # 场景 6: 题材深度分析
    elif page == "题材深度分析":
        render_concept_analysis_deep(target_dt)

    # 场景 7: 题材结构（新页：v3.8 全市场题材结构与主线判定）
    elif page == "题材结构":
        _render_lazy_page("ui.ui_subthemes", "render_subthemes", target_dt, "题材结构")

if __name__ == "__main__":
    main()
