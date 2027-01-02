# -*- coding: utf-8 -*-
"""手机端复盘入口（初版）。

启动：streamlit run mobile_app.py
与桌面端 ui/ui_main.py 相互独立：共用数据层/计算模块，页面按手机单列卡片重新组织。
"""
import importlib
import inspect
import json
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
.m-tag-amber { background: #fef3c7; color: #92400e; }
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
.m-stock-detail { font-size: 11px; color: var(--m-faint); margin-top: 2px; line-height: 1.5; word-break: break-word; }
.m-kline-row {
  display: flex; align-items: center; gap: 8px;
  margin-top: 5px; padding-top: 5px; border-top: 1px dashed #eef2f7;
}
.m-kline { flex: none; overflow: visible; }
.m-kline-meta {
  flex: 1; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 2px 10px; font-size: 10px; color: var(--m-faint); line-height: 1.4;
}
.m-kline-meta b { font-size: 11px; font-weight: 700; color: #334155; }
.m-kline-row + .m-reason { margin-top: 4px; }
.m-dist-bar {
  display: flex; height: 10px; border-radius: 999px; overflow: hidden;
  background: #f1f5f9; margin: 8px 0 7px;
}
.m-dist-seg { min-width: 1px; }
.m-dist-seg.up-hot, .m-dist-dot.up-hot { background: #dc2626; }
.m-dist-seg.up-soft, .m-dist-dot.up-soft { background: #fca5a5; }
.m-dist-seg.flat, .m-dist-dot.flat { background: #cbd5e1; }
.m-dist-seg.down-soft, .m-dist-dot.down-soft { background: #86efac; }
.m-dist-seg.down-hot, .m-dist-dot.down-hot { background: #16a34a; }
.m-dist-legend { display: flex; flex-wrap: wrap; gap: 3px 10px; font-size: 10px; color: var(--m-muted); }
.m-dist-legend b { color: var(--m-text); font-weight: 700; }
.m-dist-dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 3px; vertical-align: 1px; }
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
iframe { border: 0 !important; }
.m-chip b { font-weight: 800; color: inherit; }
.m-note {
  background: #f8fafc;
  border: 1px solid #eef2f7;
  border-radius: 10px;
  padding: 7px 9px;
  margin: 6px 0 4px;
  font-size: 11px;
  line-height: 1.55;
  color: #64748b;
}
.m-note b { color: #475569; }
.m-mkt-row {
  display: grid;
  grid-template-columns: 42px 38px 42px 44px minmax(0, 1fr);
  align-items: center;
  gap: 4px;
  padding: 7px 0;
  border-bottom: 1px solid #f1f5f9;
  font-size: 11px;
  color: #334155;
  text-align: right;
}
.m-mkt-row:last-child { border-bottom: none; }
.m-mkt-row > span:first-child { text-align: left; }
.m-mkt-head { font-size: 10px; color: #94a3b8; padding-top: 0; }
.m-mkt-name { font-weight: 700; color: #1e293b; }
.m-mkt-share { display: flex; flex-direction: column; align-items: flex-end; line-height: 1.25; gap: 1px; }
.m-mkt-share b { font-size: 11px; font-weight: 800; color: #334155; }
.m-mkt-share i { font-style: normal; font-size: 9px; font-weight: 700; }
.m-mkt-dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 3px; vertical-align: 1px; }
.m-share-legend { display: flex; flex-wrap: wrap; gap: 3px 10px; font-size: 10px; color: #64748b; margin: 4px 0 2px; }
.m-share-chart {
  display: flex;
  align-items: flex-end;
  gap: 3px;
  height: 68px;
  padding: 5px 4px 0;
  background: #f8fafc;
  border-radius: 10px;
  margin-top: 2px;
}
.m-share-col { flex: 1 1 0%; min-width: 0; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; }
.m-share-stack { width: 100%; max-width: 14px; height: 48px; display: flex; flex-direction: column; border-radius: 3px 3px 0 0; overflow: hidden; }
.m-share-seg { width: 100%; display: block; }
.m-share-date { font-size: 8px; color: #94a3b8; height: 10px; line-height: 10px; margin-top: 2px; white-space: nowrap; }
.m-trend-bars {
  display: flex;
  align-items: flex-end;
  gap: 3px;
  height: 64px;
  padding: 5px 4px 3px;
  background: #f8fafc;
  border-radius: 10px;
  margin-top: 4px;
}
.m-trend-col { flex: 1 1 0%; min-width: 0; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; }
.m-trend-val { font-size: 8px; line-height: 10px; color: #64748b; height: 10px; }
.m-trend-fill { width: 65%; max-width: 13px; background: #93c5fd; border-radius: 3px 3px 0 0; min-height: 2px; }
.m-trend-col.today .m-trend-fill { background: #dc2626; }
.m-trend-col.today .m-trend-val { color: #b91c1c; font-weight: 700; }
@media (max-width: 360px) {
  .m-card-value { font-size: 19px; }
  .m-mkt-row { grid-template-columns: 38px 32px 36px 38px minmax(0, 1fr); font-size: 10px; }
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


def _mobile_fab_html(trade_dates):
    """可拖拽悬浮导航：切换日期 + 页面直达（注入父页面 DOM）。"""
    dates_js = json.dumps([d.isoformat() for d in trade_dates])
    html = r"""
<script>
(function () {
  let p, doc;
  try {
    p = window.parent;
    doc = p.document;
  } catch (e) { return; }
  if (!doc || !doc.body) return;

  // 每次组件 iframe 重新加载时重建（旧 iframe 的闭包监听可能已失效）
  ['mob-fab', 'mob-fab-backdrop', 'mob-fab-panel'].forEach(function (id) {
    const old = doc.getElementById(id);
    if (old && old.parentNode) old.parentNode.removeChild(old);
  });

  const DATES = __DATES__;
  const MIN_DATE = DATES[0] || '';
  const MAX_DATE = DATES[DATES.length - 1] || '';
  const STORE_KEY = 'mobFabPos_v1';
  const PAGES = ['总览', '涨停', '题材', '个股', '更多'];

  if (!doc.getElementById('mob-fab-style')) {
    const style = doc.createElement('style');
    style.id = 'mob-fab-style';
    style.textContent = `
      #mob-fab {
        position: fixed; z-index: 2147483000; width: 54px; height: 54px;
        border-radius: 50%; border: none; padding: 0;
        background: linear-gradient(135deg, #3b82f6, #1d4ed8); color: #fff;
        box-shadow: 0 8px 22px rgba(37, 99, 235, 0.38);
        display: flex; flex-direction: column; align-items: center; justify-content: center;
        gap: 1px; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
        cursor: grab; touch-action: none; user-select: none; -webkit-user-select: none;
        -webkit-tap-highlight-color: transparent; transition: opacity 0.15s, box-shadow 0.15s;
      }
      #mob-fab.dragging { cursor: grabbing; box-shadow: 0 10px 28px rgba(37, 99, 235, 0.55); }
      #mob-fab.hidden { opacity: 0; pointer-events: none; }
      .mob-fab-ico { font-size: 18px; line-height: 18px; font-weight: 700; }
      .mob-fab-txt { font-size: 9px; line-height: 10px; font-weight: 700; letter-spacing: 1px; }
      #mob-fab-backdrop {
        position: fixed; inset: 0; background: rgba(15, 23, 42, 0.32);
        z-index: 2147482998; opacity: 0; pointer-events: none; transition: opacity 0.18s;
      }
      #mob-fab-backdrop.open { opacity: 1; pointer-events: auto; }
      #mob-fab-panel {
        position: fixed; left: 50%; bottom: calc(10px + env(safe-area-inset-bottom));
        transform: translate(-50%, 12px);
        width: min(342px, calc(100vw - 24px)); box-sizing: border-box;
        z-index: 2147482999; background: #fff; border-radius: 18px;
        box-shadow: 0 18px 50px rgba(15, 23, 42, 0.28); padding: 14px;
        opacity: 0; pointer-events: none; transition: opacity 0.18s, transform 0.18s;
        color: #0f172a; text-align: left;
        font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
      }
      #mob-fab-panel.open { opacity: 1; pointer-events: auto; transform: translate(-50%, 0); }
      .mob-fab-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
      .mob-fab-head b { display: block; font-size: 15px; line-height: 20px; }
      .mob-fab-head span { display: block; margin-top: 2px; font-size: 10px; color: #94a3b8; }
      #mob-fab-close {
        width: 28px; height: 28px; border-radius: 50%; border: none; background: #f1f5f9;
        color: #64748b; font-size: 19px; line-height: 26px; padding: 0; cursor: pointer; flex: none;
      }
      .mob-fab-label { font-size: 11px; font-weight: 600; color: #64748b; margin: 12px 0 6px; }
      .mob-date-row { display: flex; align-items: center; gap: 8px; }
      .mob-date-arrows { display: flex; align-items: center; gap: 6px; flex: none; }
      .mob-date-arrows button {
        width: 38px; height: 38px; border-radius: 10px; border: 1px solid #e2e8f0;
        background: #f8fafc; color: #334155; font-size: 13px; font-weight: 700;
        padding: 0; cursor: pointer; flex: none;
      }
      .mob-date-arrows button:disabled { opacity: 0.35; cursor: default; }
      #mob-fab-date {
        flex: 1; min-width: 0; height: 38px; border: 1px solid #e2e8f0; border-radius: 10px;
        padding: 0 8px; font-size: 14px; font-weight: 600; color: #0f172a;
        background: #fff; text-align: center; font-family: inherit; box-sizing: border-box;
      }
      .mob-date-foot { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-top: 6px; }
      #mob-fab-date-tip { font-size: 10px; color: #94a3b8; }
      #mob-fab-latest {
        height: 30px; padding: 0 10px; border-radius: 8px; border: 1px solid #dbeafe;
        background: #f0f7ff; color: #1d4ed8; font-size: 11px; font-weight: 700;
        cursor: pointer; flex: none; font-family: inherit;
      }
      #mob-fab-latest:disabled { opacity: 0.4; cursor: default; }
      .mob-pages { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 6px; }
      .mob-pages button {
        height: 38px; border-radius: 10px; border: 1px solid #e2e8f0;
        background: #f8fafc; color: #334155; font-size: 12px; font-weight: 600;
        padding: 0 2px; cursor: pointer; font-family: inherit; white-space: nowrap;
      }
      .mob-pages button.active {
        background: #2563eb; border-color: #2563eb; color: #fff;
        box-shadow: 0 4px 10px rgba(37, 99, 235, 0.25);
      }
    `;
    doc.head.appendChild(style);
  }

  let fab = doc.getElementById('mob-fab');
  if (!fab) {
    fab = doc.createElement('button');
    fab.id = 'mob-fab';
    fab.type = 'button';
    fab.setAttribute('aria-label', '快捷导航（按住可拖动）');
    fab.innerHTML = '<span class="mob-fab-ico">☰</span><span class="mob-fab-txt">导航</span>';
    doc.body.appendChild(fab);
  }

  let backdrop = doc.getElementById('mob-fab-backdrop');
  if (!backdrop) {
    backdrop = doc.createElement('div');
    backdrop.id = 'mob-fab-backdrop';
    doc.body.appendChild(backdrop);
  }

  let panel = doc.getElementById('mob-fab-panel');
  if (!panel) {
    panel = doc.createElement('div');
    panel.id = 'mob-fab-panel';
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-label', '快捷导航');
    panel.innerHTML =
      '<div class="mob-fab-head"><div><b>快捷导航</b><span>按住圆钮可拖动位置</span></div>' +
      '<button type="button" id="mob-fab-close" aria-label="关闭">×</button></div>' +
      '<div class="mob-fab-label">切换日期</div>' +
      '<div class="mob-date-row">' +
      '<input type="date" id="mob-fab-date" min="' + MIN_DATE + '" max="' + MAX_DATE + '">' +
      '<div class="mob-date-arrows">' +
      '<button type="button" id="mob-fab-prev" aria-label="前一交易日">◀</button>' +
      '<button type="button" id="mob-fab-next" aria-label="后一交易日">▶</button>' +
      '</div>' +
      '</div>' +
      '<div class="mob-date-foot"><span id="mob-fab-date-tip"></span>' +
      '<button type="button" id="mob-fab-latest">最新交易日</button></div>' +
      '<div class="mob-fab-label">页面直达</div>' +
      '<div class="mob-pages">' +
      PAGES.map(function (name) {
        return '<button type="button" data-page="' + name + '">' + name + '</button>';
      }).join('') +
      '</div>';
    doc.body.appendChild(panel);
  }

  let open = false;
  let dragging = false;
  let moved = false;
  let sx = 0, sy = 0, ox = 0, oy = 0;

  function vw() { return p.innerWidth || 390; }
  function vh() { return p.innerHeight || 844; }
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  function setPos(x, y) {
    const r = fab.getBoundingClientRect();
    const w = r.width || 54;
    const h = r.height || 54;
    fab.style.left = clamp(x, 6, Math.max(6, vw() - w - 6)) + 'px';
    fab.style.top = clamp(y, 6, Math.max(6, vh() - h - 6)) + 'px';
    fab.style.right = 'auto';
    fab.style.bottom = 'auto';
  }

  function initPos() {
    const r = fab.getBoundingClientRect();
    const w = r.width || 54;
    const h = r.height || 54;
    let x = vw() - w - 14;
    let y = vh() - h - 92;
    try {
      const saved = JSON.parse(p.localStorage.getItem(STORE_KEY) || 'null');
      if (saved && typeof saved.x === 'number' && typeof saved.y === 'number') {
        x = saved.x;
        y = saved.y;
      }
    } catch (e) {}
    setPos(x, y);
  }

  function savePos() {
    const r = fab.getBoundingClientRect();
    try {
      p.localStorage.setItem(STORE_KEY, JSON.stringify({ x: r.left, y: r.top }));
    } catch (e) {}
  }

  function parentDateInput() {
    return doc.querySelector('[data-testid="stDateInput"] input[type="date"]');
  }

  function currentDate() {
    const inp = parentDateInput();
    return inp ? (inp.value || '') : '';
  }

  function activePage() {
    const btn = doc.querySelector('.st-key-mob_page button[aria-checked="true"]');
    return btn ? btn.innerText.trim() : '';
  }

  function clickParentButton(key) {
    const btn = doc.querySelector('.st-key-' + key + ' button');
    if (!btn || btn.disabled) return false;
    closePanel();
    setTimeout(function () { btn.click(); }, 30);
    return true;
  }

  function gotoDate(v) {
    if (!v) return;
    const cur = currentDate();
    if (v === cur) { closePanel(); return; }
    const page = activePage() || '总览';
    try {
      const url = new URL(p.location.href);
      url.searchParams.set('mob_date', v);
      url.searchParams.set('mob_page', page);
      closePanel();
      const a = doc.createElement('a');
      a.href = url.toString();
      a.style.display = 'none';
      doc.body.appendChild(a);
      a.click();
      setTimeout(function () { if (a.parentNode) a.parentNode.removeChild(a); }, 800);
    } catch (e) {}
  }

  function shiftDate(step) {
    clickParentButton(step < 0 ? 'mob_prev' : 'mob_next');
  }

  function goPage(name) {
    const root = doc.querySelector('.st-key-mob_page');
    if (!root) { closePanel(); return; }
    const btn = Array.from(root.querySelectorAll('button')).find(function (el) {
      return el.innerText.trim() === name;
    });
    closePanel();
    if (btn) setTimeout(function () { btn.click(); }, 30);
  }

  function syncPanel() {
    const cur = currentDate();
    const dateInp = doc.getElementById('mob-fab-date');
    if (dateInp && cur) dateInp.value = cur;
    const idx = DATES.indexOf(cur);
    const prevBtn = doc.getElementById('mob-fab-prev');
    const nextBtn = doc.getElementById('mob-fab-next');
    const latestBtn = doc.getElementById('mob-fab-latest');
    const tip = doc.getElementById('mob-fab-date-tip');
    if (prevBtn) prevBtn.disabled = idx <= 0;
    if (nextBtn) nextBtn.disabled = idx < 0 || idx >= DATES.length - 1;
    if (latestBtn) latestBtn.disabled = cur === MAX_DATE;
    if (tip) tip.textContent = '改日期直接跳转 · 共 ' + DATES.length + ' 日';
    const page = activePage();
    panel.querySelectorAll('[data-page]').forEach(function (b) {
      b.classList.toggle('active', b.getAttribute('data-page') === page);
    });
  }

  function openPanel() {
    open = true;
    syncPanel();
    panel.classList.add('open');
    backdrop.classList.add('open');
    fab.classList.add('hidden');
  }

  function closePanel() {
    open = false;
    panel.classList.remove('open');
    backdrop.classList.remove('open');
    fab.classList.remove('hidden');
  }

  function togglePanel() {
    if (open) closePanel(); else openPanel();
  }

  if (!fab.__mobFabBound) {
    fab.__mobFabBound = true;
    fab.addEventListener('pointerdown', function (e) {
      if (open) return;
      e.preventDefault();
      const r = fab.getBoundingClientRect();
      dragging = true;
      moved = false;
      sx = e.clientX;
      sy = e.clientY;
      ox = r.left;
      oy = r.top;
      try { fab.setPointerCapture(e.pointerId); } catch (err) {}
      fab.classList.add('dragging');
    });
    fab.addEventListener('pointermove', function (e) {
      if (!dragging) return;
      const dx = e.clientX - sx;
      const dy = e.clientY - sy;
      if (Math.hypot(dx, dy) > 6) moved = true;
      if (moved) setPos(ox + dx, oy + dy);
    });
    function endDrag() {
      if (!dragging) return;
      dragging = false;
      fab.classList.remove('dragging');
      if (moved) savePos(); else togglePanel();
    }
    fab.addEventListener('pointerup', endDrag);
    fab.addEventListener('pointercancel', function () {
      dragging = false;
      fab.classList.remove('dragging');
    });
    fab.addEventListener('click', function (e) { e.preventDefault(); });
  }

  if (!panel.__mobFabBound) {
    panel.__mobFabBound = true;
    doc.getElementById('mob-fab-close').addEventListener('click', closePanel);
    backdrop.addEventListener('click', closePanel);
    doc.getElementById('mob-fab-prev').addEventListener('click', function () { shiftDate(-1); });
    doc.getElementById('mob-fab-next').addEventListener('click', function () { shiftDate(1); });
    doc.getElementById('mob-fab-latest').addEventListener('click', function () { clickParentButton('mob_latest'); });
    doc.getElementById('mob-fab-date').addEventListener('change', function (e) {
      if (e.target && e.target.value) gotoDate(e.target.value);
    });
    panel.querySelectorAll('[data-page]').forEach(function (b) {
      b.addEventListener('click', function () { goPage(b.getAttribute('data-page')); });
    });
    doc.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && open) closePanel();
    });
    p.addEventListener('resize', function () {
      if (!dragging) {
        const r = fab.getBoundingClientRect();
        setPos(r.left, r.top);
      }
    });
  }

  p.__mobFabInit = true;
  p.__mobFabSync = syncPanel;
  initPos();
  setTimeout(function () { syncPanel(); }, 0);
})();
</script>
"""
    return html.replace("__DATES__", dates_js)


def _reload_module_if_changed(name, force=False):
    """按文件 mtime 重载项目子模块（Streamlit Cloud 热更新不会自动刷新 sys.modules）。"""
    try:
        mod = importlib.import_module(name)
        mtime = Path(mod.__file__).stat().st_mtime_ns
        if force or getattr(mod, "_loaded_mtime_ns", None) != mtime:
            mod = importlib.reload(mod)
            mod._loaded_mtime_ns = mtime
            return mod, True
        return mod, False
    except Exception:
        return None, False


def _load_mobile_pages():
    """确保研究数据模块与手机端页面模块在代码更新后都刷新。"""
    changed = False
    try:
        force = bool(st.session_state.pop("mob_force_reload", False))
    except Exception:
        force = False
    if force:
        try:
            import tools.hf_sync as hf
            hf._siblings_cache.update(ts=0.0, files=None)
            hf._metadata_cache.clear()
            hf._metadata_neg.clear()
            hf._metadata_status.clear()
            hf._negative.clear()
            hf._LAST_FETCH_ERROR.clear()
            hf._concept_cache.update(checked=False, path=None)
        except Exception:
            pass
    # 先刷新数据研究模块，再刷新页面模块，保证页面拿到最新函数
    _, c1 = _reload_module_if_changed("modules.limit_research", force=force)
    _, c2 = _reload_module_if_changed("ui.mobile_pages", force=force)
    changed = c1 or c2
    if changed:
        try:
            st.cache_data.clear()
            st.cache_resource.clear()
        except Exception:
            pass
    # 返回可能已 reload 的 mobile_pages
    import sys
    return sys.modules.get("ui.mobile_pages", mobile_pages)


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
    qp = st.query_params
    qp_date = qp.get("mob_date")
    qp_page = qp.get("mob_page")
    qp_changed = False
    if qp_date:
        try:
            picked_qp = datetime.strptime(str(qp_date)[:10], "%Y-%m-%d").date()
            st.session_state.mob_date = _normalize_date(picked_qp, trade_dates)
        except Exception:
            pass
        qp_changed = True
    if qp_page:
        if qp_page in PAGE_OPTIONS:
            st.session_state.mob_page = qp_page
        qp_changed = True
    if qp_changed:
        qp.clear()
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

    st.iframe(_mobile_fab_html(trade_dates), height=1)


if __name__ == "__main__":
    main()
