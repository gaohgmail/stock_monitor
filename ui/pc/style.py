# -*- coding: utf-8 -*-
"""PC 研究台样式（独立于手机端样式）。"""

PC_CSS = """
<style>
:root {
  --pc-bg: #f2f5fa;
  --pc-card: #ffffff;
  --pc-border: #e3eaf4;
  --pc-border-soft: #edf2f8;
  --pc-text: #0f172a;
  --pc-muted: #5b6b82;
  --pc-faint: #94a3b8;
  --pc-blue: #2563eb;
  --pc-blue-dark: #1d4ed8;
  --pc-blue-soft: #eff6ff;
  --pc-up: #dc2626;
  --pc-down: #16a34a;
  --pc-amber: #b45309;
  --pc-amber-soft: #fef3c7;
}
html, body, [class*="css"] {
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB",
               "Microsoft YaHei", "Segoe UI", sans-serif;
}
[data-testid="stAppViewContainer"], [data-testid="stApp"] {
  background: var(--pc-bg);
}
[data-testid="stHeader"] {
  background: transparent !important;
  height: 2.7rem !important;
  min-height: 2.7rem !important;
}
.stAppDeployButton { display: none !important; }
[data-testid="stToolbar"] {
  background: transparent !important;
  padding: 0.35rem 0.55rem 0 0 !important;
}
[data-testid="stExpandSidebarButton"] {
  background: #ffffff !important;
  border: 1px solid var(--pc-border) !important;
  border-radius: 9px !important;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08);
}
[data-testid="stMainBlockContainer"], .block-container {
  max-width: 1580px;
  padding: 0.4rem 1.5rem 2.4rem 1.5rem;
}
body:has([data-testid="stSidebar"][data-collapsed="true"]) [data-testid="stMainBlockContainer"] {
  padding-top: 2.9rem !important;
}
/* ---------- 侧边栏 ---------- */
[data-testid="stSidebar"] {
  background: #ffffff;
  border-right: 1px solid var(--pc-border);
}
[data-testid="stSidebar"][data-collapsed="false"] {
  width: 268px !important;
  min-width: 268px !important;
}
[data-testid="stSidebar"][data-collapsed="false"] > div:first-child {
  width: 268px !important;
  padding: 1.05rem 0.95rem 1.3rem;
}
[data-testid="stSidebarContent"] {
  padding-top: 0 !important;
}
[data-testid="stSidebar"][data-collapsed="true"] {
  min-width: 0 !important;
  border-right: none !important;
}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: 0.38rem; }
[data-testid="stSidebar"] .stButton > button > div,
[data-testid="stSidebar"] .stButton > button > div > span,
[data-testid="stSidebar"] .stButton > button > div > span > span { justify-content: flex-start !important; }
[data-testid="stSidebar"] .stButton > button p { width: 100%; text-align: left; }
[data-testid="stSidebar"] .stButton > button {
  min-height: 42px;
  border-radius: 10px;
  font-size: 15px;
  font-weight: 600;
  padding: 0.32rem 0.75rem;
  border: 1px solid transparent;
  background: transparent;
  color: #334155;
  justify-content: flex-start;
  text-align: left;
  box-shadow: none;
}
[data-testid="stSidebar"] .stButton > button:hover {
  background: #f1f5f9;
  border-color: #e2e8f0;
  color: #0f172a;
}
[data-testid="stSidebar"] .stButton > button[kind="primary"] {
  background: var(--pc-blue-soft);
  border-color: #bfdbfe;
  color: var(--pc-blue-dark);
  font-weight: 800;
  box-shadow: inset 3px 0 0 var(--pc-blue);
}
[data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {
  background: #dbeafe;
  border-color: #93c5fd;
}
.pc-brand {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 4px 2px 14px;
  border-bottom: 1px solid var(--pc-border-soft);
  margin-bottom: 10px;
}
.pc-brand-logo {
  width: 42px;
  height: 42px;
  border-radius: 12px;
  background: linear-gradient(135deg, #2563eb, #0ea5e9);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  font-weight: 800;
  box-shadow: 0 4px 10px rgba(37, 99, 235, 0.25);
  flex: 0 0 auto;
}
.pc-brand-name { font-size: 17px; font-weight: 800; color: var(--pc-text); line-height: 1.25; }
.pc-brand-sub { font-size: 11.5px; color: var(--pc-faint); margin-top: 2px; }
.pc-nav-label {
  font-size: 11.5px;
  font-weight: 700;
  color: #94a3b8;
  letter-spacing: 1.4px;
  padding: 14px 6px 6px;
}
.st-key-pc_date_box {
  background: #f8fafc;
  border: 1px solid var(--pc-border-soft);
  border-radius: 12px;
  padding: 9px 9px 5px;
  margin: 2px 0 4px;
}
.st-key-pc_date_box [data-testid="stHorizontalBlock"] {
  display: flex !important;
  flex-wrap: nowrap !important;
  align-items: center !important;
  gap: 4px !important;
}
.st-key-pc_date_box [data-testid="stColumn"] {
  width: auto !important;
  min-width: 0 !important;
  flex: 1 1 0% !important;
}
.st-key-pc_date_box [data-testid="stColumn"]:nth-child(1),
.st-key-pc_date_box [data-testid="stColumn"]:nth-child(3) {
  flex: 0 0 36px !important;
  width: 36px !important;
}
.st-key-pc_date_box .stButton > button > div { justify-content: center !important; }
.st-key-pc_date_box .stButton > button {
  min-height: 38px !important;
  padding: 0 !important;
  justify-content: center !important;
  border: 1px solid var(--pc-border) !important;
  background: #fff !important;
  font-size: 13px !important;
}
.st-key-pc_date_box [data-testid="stDateInput"] label { display: none !important; }
.st-key-pc_date_box [data-testid="stDateInput"] > div {
  border-radius: 8px;
  min-height: 38px;
}
.st-key-pc_date_box [data-testid="stDateInput"] input {
  font-size: 13.5px !important;
  font-weight: 700;
  text-align: center;
  padding: 0.2rem 0.1rem !important;
  color: #1e293b;
}
.st-key-pc_date_box [data-testid="stDateInput"] svg { display: none !important; }
.st-key-pc_refresh .stButton > button > div { justify-content: center !important; }
.st-key-pc_refresh .stButton > button p { text-align: center !important; }
.st-key-pc_refresh .stButton > button {
  min-height: 34px !important;
  font-size: 12.5px !important;
  justify-content: center !important;
  border: 1px solid var(--pc-border) !important;
  background: #fff !important;
  border-radius: 9px !important;
  color: #475569 !important;
}
.st-key-pc_date_latest .stButton > button {
  min-height: 32px !important;
  font-size: 12.5px !important;
  justify-content: center !important;
  border: 1px solid var(--pc-border) !important;
  background: #fff !important;
  border-radius: 8px !important;
  color: #475569 !important;
}
.pc-side-foot {
  margin-top: 12px;
  padding: 10px 4px 0;
  border-top: 1px solid var(--pc-border-soft);
  font-size: 11px;
  color: var(--pc-faint);
  line-height: 1.65;
}
.pc-side-foot a { color: var(--pc-blue); text-decoration: none; font-weight: 600; }
/* ---------- 主区顶栏 ---------- */
.pc-topbar {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin: 0 0 14px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--pc-border);
}
.pc-page-title {
  font-size: 28px;
  font-weight: 800;
  color: var(--pc-text);
  letter-spacing: -0.3px;
  line-height: 1.25;
}
.pc-page-sub { font-size: 13.5px; color: var(--pc-muted); margin-top: 4px; }
.pc-top-chips { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
.pc-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  font-weight: 600;
  color: #475569;
  background: #fff;
  border: 1px solid var(--pc-border);
  border-radius: 999px;
  padding: 5px 11px;
  white-space: nowrap;
}
.pc-chip.blue { background: var(--pc-blue-soft); border-color: #bfdbfe; color: var(--pc-blue-dark); }
.pc-chip.green { background: #ecfdf5; border-color: #bbf7d0; color: #15803d; }
.pc-chip.amber { background: var(--pc-amber-soft); border-color: #fde68a; color: #92400e; }
/* ---------- 通用文本 ---------- */
p, li, .stMarkdown { color: var(--pc-text); }
.up { color: var(--pc-up) !important; }
.down { color: var(--pc-down) !important; }
.flat { color: var(--pc-text) !important; }
.stCaption, [data-testid="stCaptionContainer"] { font-size: 12px; color: var(--pc-faint); }
.pc-section {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin: 17px 0 8px;
}
.pc-section-title {
  font-size: 17.5px;
  font-weight: 800;
  color: var(--pc-text);
  border-left: 3px solid var(--pc-blue);
  padding-left: 9px;
  line-height: 1.2;
}
.pc-section-sub { font-size: 12.5px; color: var(--pc-faint); }
.pc-note {
  background: #f8fafc;
  border: 1px solid var(--pc-border-soft);
  border-left: 3px solid #93c5fd;
  color: #475569;
  font-size: 12.5px;
  line-height: 1.6;
  padding: 7px 10px;
  border-radius: 8px;
  margin: 8px 0 2px;
}
.pc-empty {
  background: #fff;
  border: 1px dashed #cbd5e1;
  color: var(--pc-muted);
  border-radius: 12px;
  padding: 26px 16px;
  text-align: center;
  font-size: 14px;
  margin: 10px 0;
}
/* ---------- 顶栏工具 ---------- */
.st-key-pc_stage_row [data-testid="stHorizontalBlock"],
.st-key-pc_limit_tools [data-testid="stHorizontalBlock"] {
  align-items: center !important;
}
[data-testid="stButtonGroup"] { gap: 4px; }
[data-testid="stButtonGroup"] button {
  border-radius: 8px;
  min-height: 34px;
  padding: 0.22rem 0.7rem;
  font-size: 13px;
  font-weight: 600;
  border-color: var(--pc-border);
  background: #fff;
  color: #475569;
}
[data-testid="stButtonGroup"] button[data-selected="true"],
[data-testid="stButtonGroup"] button[aria-checked="true"] {
  background: var(--pc-blue-soft) !important;
  border-color: #93c5fd !important;
  color: var(--pc-blue-dark) !important;
  font-weight: 800;
  box-shadow: none !important;
}
[data-testid="stButtonGroup"] button[data-selected="true"] *,
[data-testid="stButtonGroup"] button[aria-checked="true"] * { color: var(--pc-blue-dark) !important; }
.st-key-pc_stage_row .stMarkdown { font-size: 13px; }
.st-key-pc_stage_row [data-testid="stButtonGroup"] { justify-content: flex-end; display: flex; }
/* ---------- 速览条 ---------- */
.pc-factstrip {
  background: linear-gradient(100deg, #eff6ff, #f8fbff);
  border: 1px solid #dbeafe;
  border-radius: 12px;
  padding: 11px 14px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px 18px;
  align-items: center;
  margin: 4px 0 14px;
  font-size: 14px;
  color: #334155;
  line-height: 1.6;
}
.pc-factstrip .tag {
  font-size: 11px;
  font-weight: 800;
  color: #1d4ed8;
  background: #fff;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  padding: 2px 7px;
  letter-spacing: 0.5px;
}
.pc-factstrip b { font-weight: 800; }
/* ---------- KPI 卡片 ---------- */
.pc-kpi-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 11px;
  margin: 8px 0 4px;
}
.pc-kpi-grid.cols-4 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.pc-kpi-grid.cols-3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.pc-kpi {
  background: var(--pc-card);
  border: 1px solid var(--pc-border);
  border-radius: 14px;
  padding: 14px 14px 12px;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.035);
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.pc-kpi.hl { border-color: #bfdbfe; box-shadow: 0 3px 10px rgba(37, 99, 235, 0.07); }
.pc-kpi-title { font-size: 13px; color: var(--pc-muted); margin-bottom: 6px; font-weight: 600; }
.pc-kpi-value {
  font-size: 26px;
  font-weight: 800;
  color: var(--pc-text);
  line-height: 1.2;
  letter-spacing: -0.5px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.pc-kpi-value.sm { font-size: 20px; }
.pc-kpi.pc-kpi-dual .pc-kpi-value { font-size: 19px; letter-spacing: -0.8px; }
.pc-kpi-value .unit { font-size: 13px; font-weight: 600; color: #64748b; margin-left: 2px; }
.pc-kpi-value .slash { color: #cbd5e1; font-weight: 400; margin: 0 3px; }
.pc-kpi-delta { font-size: 14px; margin-top: 6px; color: #64748b; line-height: 1.4; }
.pc-kpi-sub { font-size: 12px; color: var(--pc-faint); margin-top: 4px; line-height: 1.45; }
.pc-kpi-pcts { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 7px; }
.pc-kpi .pc-pct-row { margin-top: auto; padding-top: 7px; display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.pc-pct-label { font-size: 11px; color: var(--pc-faint); }
.pc-pct-pill {
  font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 999px; white-space: nowrap;
}
.pc-pct-hot { background: #fee2e2; color: #b91c1c; }
.pc-pct-warm { background: #ffedd5; color: #c2410c; }
.pc-pct-mid { background: #e2e8f0; color: #475569; }
.pc-pct-cool { background: #e0f2fe; color: #0369a1; }
.pc-pct-cold { background: #dcfce7; color: #15803d; }
.pc-pct-track { height: 3px; border-radius: 99px; background: #eef2f7; overflow: hidden; margin-top: 3px; }
.pc-pct-fill { height: 100%; border-radius: 99px; background: #94a3b8; }
.pc-pct-fill.pc-pct-hot { background: #ef4444; }
.pc-pct-fill.pc-pct-warm { background: #f97316; }
.pc-pct-fill.pc-pct-mid { background: #64748b; }
.pc-pct-fill.pc-pct-cool { background: #0ea5e9; }
.pc-pct-fill.pc-pct-cold { background: #16a34a; }
/* ---------- 卡片与布局 ---------- */
.pc-grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 8px 0; }
.pc-grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 8px 0; }
.pc-card {
  background: var(--pc-card);
  border: 1px solid var(--pc-border);
  border-radius: 14px;
  padding: 13px 14px 12px;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.035);
  min-width: 0;
}
.pc-card-title { font-size: 13.5px; font-weight: 700; color: var(--pc-muted); margin-bottom: 9px; display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
.pc-card-title small { font-size: 11.5px; font-weight: 500; color: var(--pc-faint); }
.pc-mini-rows { display: flex; flex-direction: column; gap: 8px; }
.pc-mini-row { padding: 7px 9px; background: #f8fafc; border-radius: 9px; border: 1px solid #f1f5f9; }
.pc-mini-top { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; font-size: 13.5px; color: #334155; }
.pc-subcap { font-size: 11px; color: var(--pc-faint); margin-bottom: 3px; }
.pc-submrow { display: flex; justify-content: space-between; align-items: baseline; gap: 6px; font-size: 12.5px; color: #64748b; line-height: 1.55; white-space: nowrap; }
.pc-submrow b { font-weight: 700; }
.pc-mini-top b { font-size: 18px; font-weight: 800; }
.pc-mini-delta { font-style: normal; font-size: 13.5px; margin-left: 4px; }
.pc-mini-sub { font-size: 12.5px; color: var(--pc-faint); margin-top: 3px; }
.pc-index-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.pc-index-item { background: #f8fafc; border: 1px solid #f1f5f9; border-radius: 9px; padding: 8px 9px; min-width: 0; }
.pc-index-item .lab { font-size: 12.5px; color: var(--pc-faint); display: block; }
.pc-index-item .val { font-size: 19px; font-weight: 800; display: block; margin-top: 2px; }
.pc-index-item .chg { font-size: 12.5px; color: var(--pc-faint); display: block; margin-top: 2px; }
.pc-yj-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; }
.pc-yj-box { background: #f8fafc; border: 1px solid #f1f5f9; border-radius: 10px; padding: 9px 10px; }
.pc-yj-head { font-size: 12.5px; font-weight: 700; color: #475569; margin-bottom: 5px; }
.pc-kv { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; padding: 4px 0; font-size: 13px; color: #64748b; }
.pc-kv b { font-size: 15px; font-weight: 800; }
.pc-kv-delta { font-size: 12.5px; margin-left: 4px; }
/* ---------- 图表容器 ---------- */
.st-key-pc_chart_box {
  background: #fff;
  border: 1px solid var(--pc-border);
  border-radius: 14px;
  padding: 10px 10px 2px;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.035);
}
.pc-chart-title { font-size: 14px; font-weight: 700; color: #475569; margin: 2px 3px 0; }
.st-key-pc_chart_box [data-testid="stPlotlyChart"] { margin-top: -4px; }
/* ---------- 涨停页 ---------- */
.pc-table-wrap { background: #fff; border: 1px solid var(--pc-border); border-radius: 12px; overflow: hidden; }
.pc-mkt-row {
  display: grid;
  grid-template-columns: 1.15fr 0.7fr 0.7fr 0.8fr 1.5fr;
  gap: 6px;
  align-items: center;
  padding: 8px 9px;
  font-size: 13.5px;
  background: #f8fafc;
  border-radius: 8px;
  margin-bottom: 6px;
  color: #334155;
}
.pc-mkt-head { background: transparent; color: var(--pc-faint); font-size: 11.5px; font-weight: 600; padding-top: 2px; padding-bottom: 2px; margin-bottom: 2px; }
.pc-mkt-name { font-weight: 800; color: var(--pc-text); }
.pc-mkt-share { display: flex; justify-content: space-between; align-items: baseline; gap: 4px; }
.pc-mkt-share b { font-weight: 800; }
.pc-mkt-share i { font-style: normal; font-size: 12px; }
.pc-chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0 4px; }
.pc-chip-tag {
  display: inline-flex;
  align-items: baseline;
  gap: 5px;
  font-size: 13px;
  padding: 4px 9px;
  border-radius: 8px;
  background: #f1f5f9;
  color: #334155;
  border: 1px solid #e2e8f0;
}
.pc-chip-tag b { font-weight: 800; color: #0f172a; }
.pc-chip-tag.red { background: #fef2f2; border-color: #fecaca; color: #b91c1c; }
.pc-chip-tag.green { background: #f0fdf4; border-color: #bbf7d0; color: #15803d; }
.pc-chip-tag.amber { background: #fffbeb; border-color: #fde68a; color: #92400e; }
.pc-bar-row { padding: 7px 0; border-bottom: 1px dashed #e8edf5; }
.pc-bar-row:last-child { border-bottom: none; }
.pc-bar-label { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; font-size: 13.5px; color: #334155; }
.pc-bar-num { font-size: 12px; color: #64748b; white-space: nowrap; }
.pc-bar-track { height: 6px; border-radius: 99px; background: #f1f5f9; overflow: hidden; margin: 4px 0 3px; }
.pc-bar-fill { height: 100%; border-radius: 99px; background: linear-gradient(90deg, #fca5a5, #dc2626); }
.pc-bar-sub { font-size: 12px; color: var(--pc-faint); }
.pc-tag {
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  border-radius: 5px;
  padding: 1px 6px;
  margin-left: 4px;
  background: #f1f5f9;
  color: #475569;
  white-space: nowrap;
}
.pc-tag.red { background: #fee2e2; color: #b91c1c; }
.pc-tag.green { background: #dcfce7; color: #15803d; }
.pc-tag.amber { background: #fef3c7; color: #92400e; }

.pc-trend-bars { display: flex; align-items: flex-end; gap: 8px; height: 132px; padding: 6px 4px 0; overflow-x: auto; }
.pc-trend-col { flex: 1; min-width: 24px; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; }
.pc-trend-val { font-size: 11px; color: #64748b; height: 14px; line-height: 14px; font-weight: 600; }
.pc-trend-fill { width: 14px; border-radius: 4px 4px 0 0; background: #93c5fd; min-height: 4px; }
.pc-trend-col.today .pc-trend-fill { background: #2563eb; }
.pc-trend-date { font-size: 10px; color: #94a3b8; margin-top: 3px; white-space: nowrap; }

/* ---------- 数据表 ---------- */
[data-testid="stDataFrame"] {
  border: 1px solid var(--pc-border);
  border-radius: 12px;
  background: #fff;
  padding: 4px;
}
[data-testid="stTextInput"] input {
  border-radius: 9px;
  font-size: 14px;
  min-height: 38px;
}
[data-testid="stDownloadButton"] button {
  border-radius: 9px;
  background: #fff;
  border: 1px solid var(--pc-border);
  color: #334155;
  font-size: 13px;
  font-weight: 600;
  min-height: 36px;
}
[data-testid="stExpander"] details {
  border-radius: 12px;
  border: 1px solid var(--pc-border);
  background: #fff;
  box-shadow: none;
}
/* ---------- 占位页 ---------- */
.pc-placeholder {
  background: #fff;
  border: 1px solid var(--pc-border);
  border-radius: 16px;
  padding: 26px 28px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.035);
  max-width: 880px;
}
.pc-placeholder h3 { margin: 0 0 6px; font-size: 22px; color: var(--pc-text); }
.pc-placeholder p { font-size: 14.5px; color: var(--pc-muted); line-height: 1.7; }
.pc-placeholder ul { margin: 10px 0 0; padding-left: 18px; }
.pc-placeholder li { font-size: 14px; color: #475569; line-height: 1.85; }
.pc-placeholder .pc-plan-badge {
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  color: #1d4ed8;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  padding: 2px 7px;
  margin-bottom: 10px;
}
/* ---------- 个股档案 ---------- */
.pc-stock-head {
  background: #fff;
  border: 1px solid var(--pc-border);
  border-radius: 16px;
  padding: 15px 18px 14px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.035);
  margin: 4px 0 14px;
}
.pc-stock-name-row { display: flex; align-items: center; flex-wrap: wrap; gap: 9px; }
.pc-stock-name { font-size: 29px; font-weight: 800; color: var(--pc-text); line-height: 1.2; letter-spacing: -0.3px; }
.pc-stock-code { font-size: 15px; font-weight: 700; color: #64748b; letter-spacing: 0.4px; }
.pc-stock-badge {
  font-size: 11.5px; font-weight: 700; color: #1d4ed8; background: var(--pc-blue-soft);
  border: 1px solid #bfdbfe; border-radius: 999px; padding: 2px 8px;
}
.pc-stock-badge.amber { color: #92400e; background: #fffbeb; border-color: #fde68a; }
.pc-stock-badge.muted { color: #64748b; background: #f1f5f9; border-color: #e2e8f0; }
.pc-stock-meta { font-size: 13px; color: var(--pc-muted); margin-top: 6px; line-height: 1.55; }
.st-key-pc_stock_tools { max-width: 840px; margin-bottom: 2px; }
.st-key-pc_stock_tools [data-testid="stTextInput"] input {
  min-height: 44px; font-size: 15px; border-radius: 11px; padding-left: 14px;
  background: #fff; border-color: #cfdcf0;
}
.st-key-pc_stock_tools [data-testid="stTextInput"] input:focus { border-color: #60a5fa; box-shadow: 0 0 0 2px rgba(37,99,235,.12); }
.pc-stock-hit-label, .pc-stock-quick-label {
  font-size: 12px; font-weight: 700; color: var(--pc-faint); margin: 7px 0 5px 2px;
}
.st-key-pc_stock_hits .stButton > button,
.st-key-pc_stock_quick .stButton > button {
  min-height: 40px; border-radius: 10px; border: 1px solid var(--pc-border);
  background: #fff; color: #334155; font-size: 13px; font-weight: 600;
  padding: 0.25rem 0.55rem; justify-content: center;
}
.st-key-pc_stock_hits .stButton > button:hover,
.st-key-pc_stock_quick .stButton > button:hover {
  border-color: #93c5fd; background: var(--pc-blue-soft); color: var(--pc-blue-dark);
}
.st-key-pc_stock_quick .stButton > button { min-height: 36px; font-size: 12.5px; }
.st-key-pc_stock_hits { margin-bottom: 10px; }
.st-key-pc_stock_quick { margin-bottom: 10px; }
.st-key-pc_stock_tl_tools [data-testid="stHorizontalBlock"] { align-items: center !important; }
.st-key-pc_stock_tl_tools .stToggle { margin-top: 0 !important; }
.pc-timeline {
  background: #fff; border: 1px solid var(--pc-border); border-radius: 14px;
  overflow: hidden; box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03);
}
.pc-tl-row {
  display: grid; grid-template-columns: 96px 58px 86px minmax(0, 1fr) 150px;
  gap: 8px; align-items: center; padding: 9px 14px;
  border-bottom: 1px dashed #e8edf5; font-size: 13.5px; color: #334155;
}
.pc-tl-row:last-child { border-bottom: none; }
.pc-tl-date { font-weight: 700; color: #475569; font-variant-numeric: tabular-nums; }
.pc-tl-kind { font-weight: 800; font-size: 12.5px; text-align: center; border-radius: 6px; padding: 2px 0; }
.pc-tl-kind.up { background: #fef2f2; color: #b91c1c; }
.pc-tl-kind.down { background: #f0fdf4; color: #15803d; }
.pc-tl-streak { font-weight: 800; font-size: 13px; }
.pc-tl-streak.up { color: #b91c1c; }
.pc-tl-streak.down { color: #15803d; }
.pc-tl-reason { min-width: 0; line-height: 1.55; word-break: break-word; }
.pc-tl-time { color: var(--pc-faint); font-size: 12px; text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.pc-concept-hist {
  display: flex; justify-content: space-between; gap: 10px; align-items: baseline;
  padding: 5px 0; border-bottom: 1px dashed #eef2f7; font-size: 13px; color: var(--pc-muted);
}
.pc-concept-hist span { flex: 0 0 auto; color: var(--pc-faint); }
.pc-concept-hist b { font-weight: 700; color: #334155; text-align: right; word-break: break-word; }
.pc-concept-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.pc-concept-chip {
  display: inline-flex; align-items: center; font-size: 12.5px; color: #334155;
  background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 3px 8px;
}
.pc-concept-more { font-size: 12px; color: var(--pc-faint); align-self: center; }
.pc-dna-label { font-size: 12px; font-weight: 700; color: var(--pc-faint); margin: 2px 0 2px; }

.st-key-pc_stock_k_tools [data-testid="stHorizontalBlock"] { align-items: center !important; }
.st-key-pc_stock_k_tools [data-testid="stButtonGroup"] { justify-content: flex-end; display: flex; }
.st-key-pc_stock_k_tools .stCaption { margin: 0; }
.st-key-pc_stock_chart_box {
  background: #fff; border: 1px solid var(--pc-border); border-radius: 14px;
  padding: 8px 10px 2px; box-shadow: 0 2px 6px rgba(15, 23, 42, 0.035);
  margin: 8px 0 4px;
}

/* ---------- 响应式 ---------- */
@media (max-width: 1420px) {
  .pc-kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .pc-grid-3 { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 900px) {
  .pc-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pc-grid-3, .pc-grid-2 { grid-template-columns: 1fr; }
  .pc-tl-row { grid-template-columns: 86px 52px 76px minmax(0, 1fr); }
  .pc-tl-time { display: none; }
}
</style>
"""


def render_pc_css():
    import streamlit as st
    st.markdown(PC_CSS, unsafe_allow_html=True)
