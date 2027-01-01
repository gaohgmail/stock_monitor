# -*- coding: utf-8 -*-
"""手机端复盘入口（初版）。

启动：streamlit run mobile_app.py
与桌面端 ui/ui_main.py 相互独立：共用数据层/计算模块，页面按手机单列卡片重新组织。
"""
import importlib
import inspect
from datetime import date, datetime
from pathlib import Path

import streamlit as st

from tools.data_loader import get_trade_dates
import ui.mobile_pages as mobile_pages

PAGE_OPTIONS = ["总览", "涨停", "题材", "个股", "更多"]

MOBILE_CSS = """
<style>
:root {
  --m-bg: #f4f6fb;
  --m-card: #ffffff;
  --m-border: #e8edf5;
  --m-text: #0f172a;
  --m-muted: #64748b;
  --m-faint: #94a3b8;
  --m-accent: #2563eb;
  --m-up: #dc2626;
  --m-down: #16a34a;
}
html, body, [class*="css"] {
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB",
               "Microsoft YaHei", sans-serif;
}
[data-testid="stAppViewContainer"], [data-testid="stApp"] {
  background: var(--m-bg);
}
[data-testid="stHeader"], [data-testid="stToolbar"], .stAppDeployButton {
  display: none !important;
}
[data-testid="stMainBlockContainer"], .block-container {
  max-width: 480px;
  padding: 0.75rem 0.75rem 3.2rem;
}
[data-testid="stSidebar"] { display: none; }
p, li, .stMarkdown { color: var(--m-text); }
.stButton > button, .stLinkButton > a {
  min-height: 42px;
  border-radius: 12px;
  font-size: 13px;
  font-weight: 600;
  padding: 0.3rem 0.5rem;
}
[data-testid="stButtonGroup"] {
  gap: 4px;
}
[data-testid="stButtonGroup"] button {
  min-height: 36px;
  padding: 0.3rem 0.35rem;
  font-size: 13px;
  border-radius: 10px;
}
[data-testid="stDateInput"] label { display: none; }
[data-testid="stDateInput"] input {
  text-align: center;
  font-weight: 700;
  font-size: 14px;
  padding: 0.35rem 0.25rem;
}
.st-key-mob_date_bar [data-testid="stHorizontalBlock"] {
  display: flex !important;
  flex-direction: row !important;
  flex-wrap: nowrap !important;
  align-items: center !important;
  gap: 6px !important;
}
.st-key-mob_date_bar [data-testid="stColumn"] {
  width: auto !important;
  max-width: none !important;
  min-width: 0 !important;
  flex: 1 1 0% !important;
}
.st-key-mob_date_bar [data-testid="stColumn"]:nth-child(1),
.st-key-mob_date_bar [data-testid="stColumn"]:nth-child(3) {
  flex: 0 0 38px !important;
  width: 38px !important;
}
.st-key-mob_date_bar [data-testid="stColumn"]:nth-child(4) {
  flex: 0 0 52px !important;
  width: 52px !important;
}
.st-key-mob_date_bar .stButton > button {
  min-height: 38px !important;
  padding: 0 0.15rem !important;
  font-size: 13px !important;
}
.st-key-mob_date_bar [data-testid="stDateInput"] input {
  font-size: 13px !important;
  padding: 0.3rem 0.2rem !important;
}
.st-key-mob_date_bar [data-testid="stDateInput"] svg {
  display: none !important;
}

/* 兼容不同 Streamlit 版本的移动端列堆叠：日期条强制单行 */
div[data-testid="stHorizontalBlock"] {
  display: flex !important;
  flex-direction: row !important;
  flex-wrap: nowrap !important;
  align-items: center !important;
  gap: 6px !important;
}
div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
  width: auto !important;
  max-width: none !important;
  min-width: 0 !important;
  flex: 1 1 0% !important;
}
div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"]:nth-child(1),
div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"]:nth-child(3) {
  flex: 0 0 38px !important;
  width: 38px !important;
}
div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"]:nth-child(4) {
  flex: 0 0 52px !important;
  width: 52px !important;
}
div[data-testid="stHorizontalBlock"] [data-testid="stDateInput"] svg {
  display: none !important;
}
[data-testid="stTextInput"] input {
  border-radius: 12px;
  font-size: 14px;
}
[data-testid="stExpander"] details {
  border-radius: 14px;
  border: 1px solid var(--m-border);
  background: var(--m-card);
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.03);
}
[data-testid="stExpander"] summary {
  font-size: 13px;
  font-weight: 600;
  padding: 0.65rem 0.8rem;
}
.stCaption, [data-testid="stCaptionContainer"] {
  font-size: 11px;
  color: var(--m-faint);
}
.m-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin: 0 0 6px;
}
.m-title { font-size: 21px; font-weight: 800; color: var(--m-text); letter-spacing: -0.3px; }
.m-subtitle { font-size: 11px; color: var(--m-faint); margin-top: 1px; }
.m-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin: 8px 0 4px;
}
.m-card {
  background: var(--m-card);
  border: 1px solid var(--m-border);
  border-radius: 16px;
  padding: 12px 12px 10px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
  min-width: 0;
}
.m-card-title { font-size: 12px; color: var(--m-muted); margin-bottom: 4px; }
.m-card-value {
  font-size: 21px;
  font-weight: 800;
  color: var(--m-text);
  line-height: 1.2;
  letter-spacing: -0.5px;
  word-break: break-all;
}
.m-card-sub { font-size: 11px; color: var(--m-faint); margin-top: 5px; line-height: 1.45; }
.m-unit { font-size: 12px; font-weight: 600; color: #475569; }
.m-slash { color: #cbd5e1; margin: 0 4px; font-weight: 400; }
.up { color: var(--m-up) !important; }
.down { color: var(--m-down) !important; }
.flat { color: var(--m-text) !important; }
.m-section {
  margin: 18px 0 8px;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.m-section-title {
  font-size: 15px;
  font-weight: 800;
  color: var(--m-text);
  border-left: 3px solid var(--m-accent);
  padding-left: 8px;
  line-height: 1.2;
}
.m-section-sub { font-size: 11px; color: var(--m-faint); }
.m-sub-label { font-size: 12px; font-weight: 700; color: #475569; margin: 8px 0 2px; }
.m-list { display: flex; flex-direction: column; gap: 8px; }
.m-stock {
  background: var(--m-card);
  border: 1px solid #edf1f7;
  border-radius: 14px;
  padding: 10px 12px;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.03);
}
.m-stock-top { display: flex; justify-content: space-between; gap: 8px; align-items: center; }
.m-name { font-size: 15px; font-weight: 800; color: var(--m-text); }
.m-code { font-size: 10px; color: var(--m-faint); margin-left: 4px; }
.m-tag {
  font-size: 10px;
  background: #f1f5f9;
  color: #475569;
  border-radius: 6px;
  padding: 2px 5px;
  margin-left: 4px;
  font-weight: 600;
  white-space: nowrap;
}
.m-tag-red { background: #fee2e2; color: #b91c1c; }
.m-tag-green { background: #dcfce7; color: #15803d; }
.m-lock { font-size: 12px; font-weight: 700; color: #b91c1c; white-space: nowrap; }
.m-lock-down { color: var(--m-down); }
.m-stock-mid {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  font-size: 12px;
  color: var(--m-muted);
  margin: 6px 0 4px;
}
.m-reason { font-size: 12px; color: #334155; line-height: 1.5; word-break: break-word; }
.m-cond-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px;
  margin-top: 6px;
}
.m-cond-box {
  font-size: 10px;
  line-height: 1.35;
  padding: 4px 6px;
  border-radius: 6px;
  font-weight: 600;
  word-break: break-word;
}
.m-cond-box.ok { background: #f0fdf4; color: #166534; }
.m-cond-box.no { background: #fef2f2; color: #b91c1c; }
.m-day-bars {
  display: flex;
  align-items: flex-end;
  gap: 5px;
  margin-top: 8px;
  padding: 6px 4px 2px;
  background: #f8fafc;
  border-radius: 8px;
}
.m-day-col { flex: 1 1 0%; text-align: center; min-width: 0; }
.m-day-count { font-size: 10px; font-weight: 700; color: #475569; line-height: 1.2; }
.m-day-track {
  height: 24px;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  margin: 2px 0;
}
.m-day-fill { width: 60%; max-width: 16px; background: #93c5fd; border-radius: 3px 3px 0 0; }
.m-day-col.today .m-day-fill { background: #dc2626; }
.m-day-col.today .m-day-count { color: #b91c1c; }
.m-day-date { font-size: 9px; color: #94a3b8; white-space: nowrap; }
.m-cap-hl {
  background: #fde68a;
  color: #92400e !important;
  font-weight: 700;
  border-radius: 5px;
  padding: 1px 4px;
}
.m-reason-muted { color: var(--m-faint); margin-top: 2px; font-size: 11px; }
.m-ladder-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--m-muted);
  margin: 10px 2px 4px;
}
.m-ladder-board {
  background: var(--m-accent);
  color: #fff;
  font-weight: 800;
  font-size: 12px;
  border-radius: 8px;
  padding: 3px 8px;
}
.m-ladder-stock {
  background: var(--m-card);
  border: 1px solid #edf1f7;
  border-radius: 14px;
  padding: 9px 12px;
  margin-bottom: 6px;
}
.m-ladder-top { display: flex; justify-content: space-between; gap: 8px; font-size: 14px; }
.m-ladder-top span { font-size: 10px; color: var(--m-faint); }
.m-empty {
  background: var(--m-card);
  border: 1px dashed #cbd5e1;
  border-radius: 14px;
  padding: 20px 12px;
  text-align: center;
  color: var(--m-faint);
  font-size: 13px;
  margin: 8px 0;
}
.m-banner {
  border-radius: 14px;
  padding: 10px 12px;
  margin: 6px 0 8px;
  font-size: 14px;
}
.m-banner-red { background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }
.m-banner-yellow { background: #fffbeb; border: 1px solid #fde68a; color: #92400e; }
.m-banner-note { font-size: 11px; opacity: 0.82; margin-top: 4px; font-weight: 400; line-height: 1.45; }
.m-bars { display: flex; flex-direction: column; gap: 8px; }
.m-bar-row {
  background: var(--m-card);
  border: 1px solid #edf1f7;
  border-radius: 14px;
  padding: 10px 12px;
}
.m-bar-label {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
  font-weight: 700;
  color: #1e293b;
}
.m-bar-num { font-size: 11px; font-weight: 500; color: var(--m-muted); white-space: nowrap; }
.m-bar-track {
  height: 7px;
  background: #eef2f7;
  border-radius: 999px;
  overflow: hidden;
  margin: 7px 0 5px;
}
.m-bar-fill {
  height: 100%;
  background: linear-gradient(90deg, #60a5fa, #2563eb);
  border-radius: 999px;
}
.m-bar-sub { font-size: 11px; color: var(--m-faint); }
.m-chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 4px 0; }
.m-chip {
  background: var(--m-card);
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  padding: 5px 9px;
  font-size: 12px;
  color: #334155;
}
.m-chip-red { background: #fef2f2; border-color: #fecaca; color: #b91c1c; }
.m-chip-green { background: #f0fdf4; border-color: #bbf7d0; color: #15803d; }
.m-chip-muted { background: #f8fafc; color: var(--m-muted); }
.m-cond-row { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.m-cond { font-size: 10px; padding: 2px 5px; border-radius: 6px; font-weight: 600; }
.m-cond.ok { background: #dcfce7; color: #15803d; }
.m-cond.no { background: #f1f5f9; color: var(--m-faint); }
.m-kv {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  padding: 5px 0;
  border-bottom: 1px solid #f1f5f9;
  font-size: 13px;
}
.m-kv:last-child { border-bottom: none; }
.m-kv-label { color: var(--m-muted); }
.m-kv-right { display: flex; align-items: baseline; gap: 6px; }
.m-kv-delta { font-size: 10px; color: var(--m-faint); }
.m-detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin-top: 4px;
}
.m-detail-item {
  background: #f8fafc;
  border-radius: 10px;
  padding: 7px 9px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.m-detail-item span { font-size: 10px; color: var(--m-faint); }
.m-detail-item b { font-size: 13px; color: #1e293b; }
.m-code-line { font-size: 11px; color: var(--m-faint); margin-bottom: 6px; }
.m-info-card {
  background: var(--m-card);
  border: 1px solid var(--m-border);
  border-radius: 16px;
  padding: 12px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
}
.m-info-row {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  font-size: 13px;
  padding: 6px 0;
  border-bottom: 1px solid #f1f5f9;
}
.m-info-row span { color: var(--m-muted); }
.m-info-note { font-size: 11px; color: var(--m-faint); line-height: 1.6; margin-top: 8px; }
.m-card-wide { grid-column: 1 / -1; }
.m-card-hl { border-color: #fecaca; background: #fffafa; }
.m-delta {
  font-size: 11px;
  font-weight: 700;
  line-height: 1.4;
  margin-top: 3px;
  color: var(--m-muted);
}
.m-delta .up { color: var(--m-up); }
.m-delta .down { color: var(--m-down); }
.m-dt-label { font-weight: 600; color: var(--m-muted); }
.m-pct-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  margin-top: 7px;
  padding-top: 6px;
  border-top: 1px dashed #eef2f7;
}
.m-pct-label { font-size: 10px; color: var(--m-faint); white-space: nowrap; }
.m-pct-pill {
  border-radius: 6px;
  padding: 2px 6px;
  font-size: 10px;
  font-weight: 700;
  line-height: 1.5;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.m-pct-hot { background: #fee2e2; color: #b91c1c; }
.m-pct-warm { background: #ffedd5; color: #c2410c; }
.m-pct-mid { background: #f1f5f9; color: #475569; }
.m-pct-cool { background: #e0f2fe; color: #0369a1; }
.m-pct-cold { background: #dcfce7; color: #15803d; }
.m-dual-pcts {
  display: flex;
  gap: 4px;
  margin-top: 7px;
  padding-top: 6px;
  border-top: 1px dashed #eef2f7;
}
.m-dual-pcts .m-pct-pill { flex: 1 1 0%; text-align: center; font-size: 9px; padding: 2px 3px; }
.m-mini-rows { margin-top: 2px; }
.m-mini-row { padding: 5px 0; border-bottom: 1px solid #f1f5f9; }
.m-mini-row:last-child { border-bottom: none; padding-bottom: 0; }
.m-mini-top {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 6px;
  font-size: 12px;
  color: var(--m-text);
}
.m-mini-top b { font-size: 13px; font-weight: 800; }
.m-mini-delta { font-style: normal; font-size: 10px; font-weight: 600; }
.m-mini-sub { font-size: 10px; color: var(--m-faint); margin-top: 2px; }
.m-index-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 5px;
  margin-top: 4px;
}
.m-index-item {
  background: #f8fafc;
  border-radius: 10px;
  padding: 7px 4px;
  text-align: center;
  min-width: 0;
}
.m-index-item .lab { display: block; font-size: 10px; color: var(--m-muted); }
.m-index-item .val { display: block; font-size: 14px; font-weight: 800; line-height: 1.35; }
.m-index-item .chg { display: block; font-size: 9px; color: var(--m-faint); white-space: nowrap; }
.m-chart-title {
  font-size: 12px;
  font-weight: 700;
  color: #334155;
  padding: 2px 6px 0;
}
[class*="st-key-mob_chart_"] {
  background: var(--m-card);
  border: 1px solid var(--m-border);
  border-radius: 16px;
  padding: 8px 5px 2px;
  margin: 6px 0 8px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
}
@media (max-width: 360px) {
  .m-card-value { font-size: 19px; }
  .m-index-item .val { font-size: 12px; }
  .m-index-item .chg { font-size: 8px; }
  [data-testid="stButtonGroup"] button { font-size: 12px; padding: 0.25rem 0.2rem; }
}
</style>
"""


def _inject_css():
    st.markdown(MOBILE_CSS, unsafe_allow_html=True)


def _trade_day_list():
    dates = []
    for d in get_trade_dates(count=90):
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


def _load_mobile_pages():
    """Streamlit Cloud 热更新只重跑主脚本时，确保子页面模块也能刷新。"""
    try:
        path = Path(mobile_pages.__file__)
        mtime = path.stat().st_mtime_ns
        if getattr(mobile_pages, "_loaded_mtime_ns", None) != mtime:
            importlib.reload(mobile_pages)
            mobile_pages._loaded_mtime_ns = mtime
    except Exception:
        pass
    return mobile_pages


def main():
    st.set_page_config(
        page_title="A股复盘 · 手机版",
        page_icon="📱",
        layout="centered",
        initial_sidebar_state="collapsed",
    )
    _inject_css()
    pages = _load_mobile_pages()

    trade_dates = _trade_day_list()
    if not trade_dates:
        st.error("交易日历为空，请检查 metadata/交易日历.csv")
        return
    latest = trade_dates[-1]
    if "mob_date" not in st.session_state:
        st.session_state.mob_date = latest
    elif st.session_state.mob_date not in trade_dates:
        st.session_state.mob_date = _normalize_date(st.session_state.mob_date, trade_dates)

    st.markdown(
        '<div class="m-header"><div><div class="m-title">A股复盘</div>'
        '<div class="m-subtitle">总览同源 GitHub · 明细按需 HF</div></div></div>',
        unsafe_allow_html=True,
    )

    def _go(step):
        idx = trade_dates.index(st.session_state.mob_date)
        idx = max(0, min(len(trade_dates) - 1, idx + step))
        st.session_state.mob_date = trade_dates[idx]

    with st.container(key="mob_date_bar"):
        col_kwargs = dict(vertical_alignment="center", gap="small")
        try:
            if "wrap" in inspect.signature(st.columns).parameters:
                col_kwargs["wrap"] = False
        except Exception:
            pass
        c1, c2, c3, c4 = st.columns([1, 4.2, 1, 1.5], **col_kwargs)
        with c1:
            st.button("◀", key="mob_prev", width="stretch",
                      disabled=st.session_state.mob_date <= trade_dates[0],
                      on_click=_go, args=(-1,))
        with c2:
            picked = st.date_input(
                "日期",
                value=st.session_state.mob_date,
                min_value=trade_dates[0],
                max_value=latest,
                label_visibility="collapsed",
                key=f"mob_picker_{st.session_state.mob_date.isoformat()}",
            )
            if isinstance(picked, date) and picked != st.session_state.mob_date:
                st.session_state.mob_date = _normalize_date(picked, trade_dates)
                st.rerun()
        with c3:
            st.button("▶", key="mob_next", width="stretch",
                      disabled=st.session_state.mob_date >= latest,
                      on_click=_go, args=(1,))
        with c4:
            st.button("最新", key="mob_latest", width="stretch",
                      disabled=st.session_state.mob_date >= latest,
                      on_click=lambda: st.session_state.update(mob_date=latest))

    page = st.segmented_control(
        "页面",
        PAGE_OPTIONS,
        default="总览",
        key="mob_page",
        label_visibility="collapsed",
    ) or "总览"
    if page not in PAGE_OPTIONS:
        page = "总览"

    date_str = st.session_state.mob_date.strftime("%Y-%m-%d")
    if page == "总览":
        pages.render_overview(date_str)
    elif page == "涨停":
        pages.render_limit(date_str)
    elif page == "题材":
        pages.render_theme(date_str)
    elif page == "个股":
        pages.render_stock(date_str)
    else:
        pages.render_more(date_str)


if __name__ == "__main__":
    main()
