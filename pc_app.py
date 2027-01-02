# -*- coding: utf-8 -*-
"""PC 端复盘研究台入口。

启动：streamlit run pc_app.py
与手机端 appp888 相互独立：共享数据层/计算模块，页面按 PC 宽屏重新组织。
"""
import importlib
import inspect
import re
import sys
from datetime import date, datetime
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.data_loader import get_trade_dates  # noqa: E402
import ui.pc.style as pc_style  # noqa: E402
import ui.pc.home as pc_home  # noqa: E402
import ui.pc.limit as pc_limit  # noqa: E402
import ui.pc.stock as pc_stock  # noqa: E402
import ui.pc.placeholder as pc_placeholder  # noqa: E402

PAGE_GROUPS = [
    ("复盘", [("复盘总览", "复盘总览")]),
    ("研究", [("涨停研究", "涨停研究"), ("题材结构", "题材结构"), ("个股档案", "个股档案")]),
    ("情绪", [("情绪与广度", "情绪与广度")]),
]
PAGE_NAMES = [name for _, pages in PAGE_GROUPS for _, name in pages]
PAGE_SUBS = {
    "复盘总览": "市场资金、广度、结构与近60日趋势一屏总览",
    "涨停研究": "连板高度、原因结构、扩散、分市场与涨停基因",
    "题材结构": "题材主线四条件、扩散与风格轮动",
    "个股档案": "日K、历史涨跌停原因时间线、连板记录与概念基因",
    "情绪与广度": "情绪指标趋势、滚动分位与历史对比",
}

MODULE_NAMES = [
    "modules.limit_research",
    "modules.stock_archive",
    "ui.mobile_pages",
    "ui.pc.common",
    "ui.pc.style",
    "ui.pc.home",
    "ui.pc.limit",
    "ui.pc.stock",
    "ui.pc.placeholder",
]


def _reload_if_changed(name, force=False):
    try:
        mod = importlib.import_module(name)
        mtime = Path(mod.__file__).stat().st_mtime_ns
        if force or getattr(mod, "_pc_loaded_mtime_ns", None) != mtime:
            mod = importlib.reload(mod)
            mod._pc_loaded_mtime_ns = mtime
            return True
    except Exception:
        pass
    return False


def _reload_modules():
    try:
        force = bool(st.session_state.pop("pc_force_reload", False))
    except Exception:
        force = False
    changed = force
    if not changed:
        for name in MODULE_NAMES:
            try:
                mod = importlib.import_module(name)
                mtime = Path(mod.__file__).stat().st_mtime_ns
                if getattr(mod, "_pc_loaded_mtime_ns", None) != mtime:
                    changed = True
                    break
            except Exception:
                continue
    if changed:
        # 任一模块变化时统一重载全部 PC 模块，避免公共函数被旧引用持有
        for name in MODULE_NAMES:
            _reload_if_changed(name, force=True)
        try:
            st.cache_data.clear()
            st.cache_resource.clear()
        except Exception:
            pass


def _trade_day_list():
    dates = []
    for d in get_trade_dates(count=120):
        try:
            dates.append(d.date() if isinstance(d, datetime) else d)
        except Exception:
            continue
    return sorted(set(dates))


def _normalize_date(picked, trade_dates):
    if picked in trade_dates:
        return picked
    prior = [d for d in trade_dates if d <= picked]
    return prior[-1] if prior else trade_dates[0]


def _sidebar_html():
    st.markdown(
        '<div class="pc-brand">'
        '<div class="pc-brand-logo">Q</div>'
        '<div><div class="pc-brand-name">A股复盘 · 研究台</div>'
        '<div class="pc-brand-sub">PC 版 · 与手机端数据同源</div></div>'
        '</div>',
        unsafe_allow_html=True,
    )


def main():
    st.set_page_config(
        page_title="A股复盘 · PC 研究台",
        page_icon="🖥️",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _reload_modules()
    st.markdown(pc_style.PC_CSS, unsafe_allow_html=True)

    trade_dates = _trade_day_list()
    if not trade_dates:
        st.error("交易日历为空，请检查 metadata/交易日历.csv")
        return
    latest = trade_dates[-1]

    qp = st.query_params
    qp_date = qp.get("pc_date")
    qp_page = qp.get("pc_page")
    qp_stock = qp.get("pc_stock")
    if qp_date:
        try:
            picked_qp = datetime.strptime(str(qp_date)[:10], "%Y-%m-%d").date()
            st.session_state.pc_date = _normalize_date(picked_qp, trade_dates)
        except Exception:
            pass
    if qp_stock:
        m_code = re.search(r"\d{6}", str(qp_stock))
        if m_code:
            st.session_state.pc_stock_code = m_code.group(0)
            st.session_state.pc_stock_q = ""
            if not qp_page:
                st.session_state.pc_page = "个股档案"
    if qp_page and qp_page in PAGE_NAMES:
        st.session_state.pc_page = qp_page
    if qp_date or qp_page or qp_stock:
        qp.clear()

    if "pc_date" not in st.session_state or st.session_state.pc_date not in trade_dates:
        st.session_state.pc_date = latest
    if "pc_page" not in st.session_state or st.session_state.pc_page not in PAGE_NAMES:
        st.session_state.pc_page = "复盘总览"

    # ---------- 侧边栏 ----------
    with st.sidebar:
        _sidebar_html()
        st.markdown('<div class="pc-nav-label">交易日</div>', unsafe_allow_html=True)
        current_idx = trade_dates.index(st.session_state.pc_date)

        def _go(step):
            i = trade_dates.index(st.session_state.pc_date)
            i = max(0, min(len(trade_dates) - 1, i + step))
            st.session_state.pc_date = trade_dates[i]

        with st.container(key="pc_date_box"):
            col_kwargs = dict(vertical_alignment="center", gap="small")
            try:
                if "wrap" in inspect.signature(st.columns).parameters:
                    col_kwargs["wrap"] = False
            except Exception:
                pass
            c1, c2, c3 = st.columns([1, 3.4, 1], **col_kwargs)
            with c1:
                st.button("◀", key="pc_prev", width="stretch",
                          disabled=st.session_state.pc_date <= trade_dates[0],
                          on_click=_go, args=(-1,))
            with c2:
                picked = st.date_input(
                    "日期",
                    value=st.session_state.pc_date,
                    min_value=trade_dates[0],
                    max_value=latest,
                    label_visibility="collapsed",
                    key=f"pc_picker_{st.session_state.pc_date.isoformat()}",
                )
                if isinstance(picked, date) and picked != st.session_state.pc_date:
                    st.session_state.pc_date = _normalize_date(picked, trade_dates)
                    st.rerun()
            with c3:
                st.button("▶", key="pc_next", width="stretch",
                          disabled=st.session_state.pc_date >= latest,
                          on_click=_go, args=(1,))
        with st.container(key="pc_date_latest"):
            st.button("回到最新交易日", key="pc_latest", width="stretch",
                      disabled=st.session_state.pc_date >= latest,
                      on_click=lambda: st.session_state.update(pc_date=latest))

        for group_label, pages in PAGE_GROUPS:
            st.markdown(f'<div class="pc-nav-label">{group_label}</div>', unsafe_allow_html=True)
            for label, p_name in pages:
                if st.button(
                    label, key=f"pc_nav_{p_name}", width="stretch",
                    type="primary" if st.session_state.pc_page == p_name else "secondary",
                ):
                    st.session_state.pc_page = p_name
                    st.rerun()

        with st.container(key="pc_refresh"):
            if st.button("清除缓存并刷新", key="pc_refresh_btn", width="stretch"):
                st.cache_data.clear()
                st.cache_resource.clear()
                st.session_state["pc_force_reload"] = True
                st.rerun()

        st.markdown(
            '<div class="pc-side-foot">数据源：GitHub 情绪总表 · HF raw / metadata<br>'
            '手机版：<a href="https://appp888.streamlit.app" target="_blank">appp888.streamlit.app</a>'
            '</div>',
            unsafe_allow_html=True,
        )

    # ---------- 主区顶栏 ----------
    page = st.session_state.pc_page
    target_dt = st.session_state.pc_date
    date_str = target_dt.strftime("%Y-%m-%d")
    weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    weekday = weekdays[target_dt.weekday()]
    st.markdown(
        '<div class="pc-topbar">'
        f'<div><div class="pc-page-title">{pc_home.esc(page)}</div>'
        f'<div class="pc-page-sub">{date_str} {weekday} · {pc_home.esc(PAGE_SUBS.get(page, ""))}</div></div>'
        '<div class="pc-top-chips">'
        '<span class="pc-chip blue">PC 研究台</span>'
        '<span class="pc-chip green">数据同源手机版</span>'
        f'<span class="pc-chip">{date_str}</span>'
        '</div></div>',
        unsafe_allow_html=True,
    )

    # ---------- 页面路由 ----------
    if page == "复盘总览":
        pc_home.render(date_str)
    elif page == "涨停研究":
        pc_limit.render(date_str)
    elif page == "个股档案":
        pc_stock.render(date_str)
    else:
        pc_placeholder.render(page)


if __name__ == "__main__":
    main()
