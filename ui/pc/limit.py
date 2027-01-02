# -*- coding: utf-8 -*-
"""PC 研究台 · 涨停研究页。"""
import json
import re

import numpy as np
import pandas as pd
import streamlit as st

import ui.mobile_pages as mp
from ui.pc.common import (
    empty, esc, intval, is_na, kpi_card, kpi_grid, note, num, pct, section,
    signed_span, to_num,
)


# ==================== 表格 ====================

def _cap_highlight(v):
    try:
        if pd.notna(v) and float(v) > 300:
            return "background-color:#fef3c7;color:#92400e;font-weight:700;"
    except Exception:
        pass
    return ""


def _chg_color(v):
    try:
        f = float(v)
        if f > 0:
            return "color:#dc2626;font-weight:700;"
        if f < 0:
            return "color:#16a34a;font-weight:700;"
    except Exception:
        pass
    return ""


def _table(df, cols, rename=None, height=None, cap_col=None, chg_col=None, formats=None):
    if df is None or df.empty:
        empty("当前筛选下没有数据")
        return
    view = df.copy()
    keep = [c for c in cols if c in view.columns]
    view = view[keep].rename(columns=rename or {})
    if "股票代码" in view.columns:
        view["股票代码"] = view["股票代码"].astype(str).str.replace(r"^(sh|sz|bj)", "", regex=True)
    fmt = formats or {}
    if cap_col and cap_col in view.columns:
        view[cap_col] = pd.to_numeric(view[cap_col], errors="coerce")
    if chg_col and chg_col in view.columns:
        view[chg_col] = pd.to_numeric(view[chg_col], errors="coerce")
    try:
        styler = view.style.format(fmt, na_rep="—")
        if cap_col and cap_col in view.columns:
            styler = styler.map(_cap_highlight, subset=[cap_col])
        if chg_col and chg_col in view.columns:
            styler = styler.map(_chg_color, subset=[chg_col])
        height = height or min(620, 38 * (len(view) + 1) + 8)
        st.dataframe(styler, width="stretch", hide_index=True, height=max(120, height))
    except Exception:
        height = height or min(620, 38 * (len(view) + 1) + 8)
        st.dataframe(view, width="stretch", hide_index=True, height=max(120, height))


def _download_csv(df, filename, label="下载当前明细 CSV"):
    if df is None or df.empty:
        return
    csv_bytes = df.to_csv(index=False).encode("utf-8-sig")
    st.download_button(label, data=csv_bytes, file_name=filename, mime="text/csv",
                       key=f"pc_dl_{filename}_{len(df)}")


# ==================== 连板高度图 ====================

def _height_chart_html(rows):
    data_json = json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")
    tpl = r"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;color:#0f172a}
.hl-wrap{background:#fff;border:1px solid #e3eaf4;border-radius:14px;padding:10px 12px 10px;box-shadow:0 2px 6px rgba(15,23,42,.035)}
.hl-head{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:12.5px;color:#94a3b8;padding:0 2px 6px}
.hl-head b{font-size:13.5px;color:#475569;font-weight:700}
.hl-scroll{overflow-x:auto;overflow-y:hidden;padding:0 0 2px}
.hl-bars{display:flex;align-items:flex-end;gap:5px;height:185px;padding:4px 2px 0;min-width:760px}
.hl-col{flex:1 0 10px;max-width:18px;height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;cursor:pointer;position:relative;border-radius:5px 5px 0 0}
.hl-num{font-size:11px;line-height:13px;color:#64748b;margin-bottom:2px;font-weight:700}
.hl-bar{width:70%;border-radius:4px 4px 0 0;background:#fca5a5;min-height:4px;transition:background .15s, transform .15s}
.hl-col:hover .hl-bar{transform:scaleX(1.15)}
.hl-col.mid .hl-bar{background:#f87171}
.hl-col.hot .hl-bar{background:#ef4444}
.hl-col.sel .hl-num{color:#b91c1c;font-weight:800}
.hl-col.sel .hl-bar{background:#b91c1c;box-shadow:0 0 0 3px rgba(185,28,28,.12)}
.hl-col .hl-tick{font-size:10px;color:#94a3b8;height:12px;line-height:12px;white-space:nowrap;visibility:hidden}
.hl-col.show-tick .hl-tick{visibility:visible}
.hl-detail{margin-top:10px;background:#f8fafc;border-radius:10px;padding:9px 11px;border:1px solid #eef2f7}
.hl-d-top{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.hl-d-date{font-size:14px;font-weight:800;color:#334155}
.hl-d-board{font-size:14px;color:#b91c1c;font-weight:800;white-space:nowrap}
.hl-d-mid{display:flex;flex-wrap:wrap;gap:5px 16px;font-size:12.5px;color:#64748b;margin-top:4px}
.hl-top-title{font-size:12.5px;font-weight:700;color:#475569;margin:8px 0 4px}
.hl-top-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px 14px}
.hl-top-item{font-size:13px;color:#475569;line-height:1.55;padding:3px 0;border-bottom:1px dashed #e2e8f0;word-break:break-word}
.hl-top-item b{color:#0f172a}
.hl-top-item .hl-st{color:#b91c1c;font-weight:700}
@media(max-width:700px){.hl-top-grid{grid-template-columns:1fr}}
</style></head>
<body><div class="hl-wrap">
  <div class="hl-head"><b>近60日最高连板高度</b><span>点击柱子查看当日梯队 · 可左右滑动</span></div>
  <div class="hl-scroll" id="hl-scroll"><div class="hl-bars" id="hl-bars"></div></div>
  <div class="hl-detail" id="hl-detail"></div>
</div>
<script>
const DATA = __DATA__;
const barsEl = document.getElementById('hl-bars');
const detailEl = document.getElementById('hl-detail');
const scrollEl = document.getElementById('hl-scroll');
const maxV = Math.max.apply(null, DATA.map(d => d.max_board).concat([1]));
const SHOW_TICKS = 8;
DATA.forEach((d, i) => {
  const col = document.createElement('div');
  let cls = 'hl-col';
  if (d.max_board >= 5) cls += ' hot';
  else if (d.max_board >= 3) cls += ' mid';
  if (i % Math.max(1, Math.ceil(DATA.length / SHOW_TICKS)) === 0 || i === DATA.length - 1) cls += ' show-tick';
  col.className = cls;
  col.title = d.date + ' · 最高' + d.max_board + '板 · 涨停' + d.total + '只';
  const h = Math.max(8, Math.round(150 * d.max_board / maxV));
  col.innerHTML = '<div class="hl-num">' + d.max_board + '</div><div class="hl-bar" style="height:' + h + 'px"></div><div class="hl-tick">' + d.date.slice(5) + '</div>';
  col.addEventListener('click', () => selectBar(i));
  barsEl.appendChild(col);
});
function esc(v) {
  return String(v == null ? '' : v).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}
function selectBar(i) {
  const d = DATA[i];
  if (!d) return;
  barsEl.querySelectorAll('.hl-col').forEach((el, idx) => el.classList.toggle('sel', idx === i));
  let tops = d.top_list || [];
  if (!tops.length) tops = [{name: d.top_name || '—', code: d.top_code || '—', reason: d.top_reason || '—'}];
  const topHtml = tops.map(t =>
    '<div class="hl-top-item"><b class="' + (t.st ? 'hl-st' : '') + '">' + esc(t.name || '—') + '</b>(' +
    esc(t.code || '—') + ') ' + esc(t.reason || '—') + '</div>'
  ).join('');
  detailEl.innerHTML =
    '<div class="hl-d-top"><span class="hl-d-date">' + esc(d.date) + '</span>' +
    '<span class="hl-d-board">最高 ' + d.max_board + ' 板 · 涨停 ' + d.total + ' 只</span></div>' +
    '<div class="hl-d-mid"><span>首板 ' + d.first + '</span><span>2板 ' + d.two + '</span><span>3板+ ' + d.three_plus + '</span></div>' +
    '<div class="hl-top-title">最高 ' + d.max_board + ' 板身位（共 ' + tops.length + ' 只）</div>' +
    '<div class="hl-top-grid">' + topHtml + '</div>';
}
if (DATA.length) {
  selectBar(DATA.length - 1);
  requestAnimationFrame(() => { try { scrollEl.scrollLeft = scrollEl.scrollWidth; } catch(e) {} });
}
</script></body></html>"""
    return tpl.replace("__DATA__", data_json)


# ==================== 区块渲染 ====================

def _overview_cards(ov):
    ov = ov or {}
    up, down = ov.get("up_count"), ov.get("down_count")
    cards = [
        kpi_card(
            "收盘涨停", f'{num(up, 0)}<span class="unit">只</span>',
            f"较昨日 {signed_span(ov.get('up_delta'), 0, '只')}",
            f"昨日 {num(ov.get('up_prev'), 0)} 只", "up", extra_cls="hl",
        ),
        kpi_card(
            "收盘跌停", f'{num(down, 0)}<span class="unit">只</span>',
            f"较昨日 {signed_span(ov.get('down_delta'), 0, '只', invert=True)}",
            f"昨日 {num(ov.get('down_prev'), 0)} 只", "down",
        ),
        kpi_card(
            "最高板 / 连板", f'{num(ov.get("max_board"), 0)}<span class="unit">板</span>'
            f'<span class="slash">/</span>{num(ov.get("multi_board"), 0)}',
            f"昨日最高 {num(ov.get('max_prev'), 0)} 板",
            f"首板 {num(ov.get('first_board'), 0)} 只 · 一字 {num(ov.get('one_word'), 0)} 只",
        ),
        kpi_card(
            "涨跌停比", num(ov.get("ratio"), 2),
            f"昨日 涨停 {num(ov.get('up_prev'), 0)} / 跌停 {num(ov.get('down_prev'), 0)}",
            "收盘涨停 / 收盘跌停",
        ),
    ]
    ditian_names = ov.get("ditian_names") or []
    tiandi_names = ov.get("tiandi_names") or []
    ditian_sub = "最低=跌停价 → 收盘=涨停价"
    if ditian_names:
        ditian_sub += "<br>" + esc("、".join(ditian_names[:4])) + ("…" if len(ditian_names) > 4 else "")
    tiandi_sub = "最高=涨停价 → 收盘=跌停价"
    if tiandi_names:
        tiandi_sub += "<br>" + esc("、".join(tiandi_names[:4])) + ("…" if len(tiandi_names) > 4 else "")
    cards.extend([
        kpi_card("地天板", f'{num(ov.get("ditian_count"), 0)}<span class="unit">只</span>',
                 "", ditian_sub, "up" if intval(ov.get("ditian_count")) else ""),
        kpi_card("天地板", f'{num(ov.get("tiandi_count"), 0)}<span class="unit">只</span>',
                 "", tiandi_sub, "down" if intval(ov.get("tiandi_count")) else ""),
    ])
    return cards


def _market_card(market):
    rows = (market or {}).get("rows") or []
    if not rows:
        return '<div class="pc-card"><div class="pc-card-title">分市场结构</div><div class="pc-empty">暂无分市场统计</div></div>'
    head = ('<div class="pc-mkt-row pc-mkt-head"><span>市场</span><span>涨停</span>'
            '<span>最高</span><span>首板占比</span><span>占比 / 5日Δ</span></div>')
    body = []
    for r in rows:
        delta = r.get("delta")
        if delta is None:
            d_cls, d_txt = "flat", "—"
        elif delta > 0:
            d_cls, d_txt = "up", f"+{delta:.1f}pp"
        elif delta < 0:
            d_cls, d_txt = "down", f"{delta:.1f}pp"
        else:
            d_cls, d_txt = "flat", "0.0pp"
        first = r.get("first_ratio")
        first_txt = f"{first * 100:.0f}%" if first is not None else "—"
        body.append(
            '<div class="pc-mkt-row">'
            f'<span class="pc-mkt-name">{esc(r.get("market"))}</span>'
            f'<span>{intval(r.get("count"))}</span>'
            f'<span>{intval(r.get("max_board"))}板</span>'
            f'<span>{esc(first_txt)}</span>'
            f'<span class="pc-mkt-share"><b>{num(r.get("today_share"), 1)}%</b>'
            f'<i class="{d_cls}">{esc(d_txt)}</i></span></div>'
        )
    stage_note = (market or {}).get("stage_note") or ""
    return (
        '<div class="pc-card"><div class="pc-card-title">分市场结构 <small>按代码划分 · 今日 / 近5日</small></div>'
        + head + "".join(body)
        + (f'<div class="pc-bar-sub" style="margin-top:6px">{esc(stage_note)}</div>' if stage_note else "")
        + "</div>"
    )


def _reason_structure_html(struct):
    if not struct:
        return '<div class="pc-card"><div class="pc-card-title">涨停原因结构</div><div class="pc-empty">暂无当日涨停原因数据</div></div>'
    tags = struct.get("tags") or []
    cls_map = {"新": "red", "持续": "", "收缩": "green", "间歇": "amber"}
    chips = []
    for t in tags[:12]:
        st_name = t.get("status")
        css = cls_map.get(st_name, "")
        status = st_name if st_name not in ("", "—", None) else ""
        suffix = f" · {status}" if status else ""
        chips.append(
            f'<span class="pc-chip-tag {css}">{esc(t.get("tag"))} '
            f'<b>{intval(t.get("count"))}只</b>{esc(suffix)}</span>'
        )
    metrics = (
        '<div class="pc-yj-grid" style="grid-template-columns:repeat(4,minmax(0,1fr));margin-bottom:8px">'
        f'<div class="pc-yj-box"><div class="pc-yj-head">原因集中度 CR3</div>'
        f'<div class="pc-mini-top"><b>{pct((struct.get("cr3") or 0) * 100, 1)}</b></div>'
        f'<div class="pc-mini-sub">CR1 {pct((struct.get("cr1") or 0) * 100, 1)}</div></div>'
        f'<div class="pc-yj-box"><div class="pc-yj-head">原因标签数</div>'
        f'<div class="pc-mini-top"><b>{num(struct.get("n_tags"), 0, "个")}</b></div>'
        f'<div class="pc-mini-sub">按 + 拆分去重</div></div>'
        f'<div class="pc-yj-box"><div class="pc-yj-head">30日新标签</div>'
        f'<div class="pc-mini-top"><b>{num(struct.get("new_count"), 0, "个")}</b></div>'
        f'<div class="pc-mini-sub">前30个交易日未出现</div></div>'
        f'<div class="pc-yj-box"><div class="pc-yj-head">主线标签</div>'
        f'<div class="pc-mini-top"><b style="font-size:13px">{esc(struct.get("main_tag") or "—")}</b></div>'
        f'<div class="pc-mini-sub">{num(struct.get("main_count"), 0, "只")} · 覆盖 {pct((struct.get("main_share") or 0) * 100, 1)}</div></div>'
        "</div>"
    )
    note_html = (
        '<div class="pc-note"><b>标签状态：</b>新=前30个交易日首次出现；持续=前30日出现≥3日且今日家数≥前5日均值60%；'
        '收缩=前30日出现≥3日且今日家数<前5日均值60%；间歇=前30日仅出现1-2日。</div>'
    )
    return (
        '<div class="pc-card"><div class="pc-card-title">涨停原因结构 '
        f'<small>当日涨停 {intval(struct.get("total"))} 只 · 原因按 + 拆标签去重</small></div>'
        + metrics
        + '<div class="pc-chips">' + "".join(chips) + "</div>"
        + note_html + "</div>"
    )


def _diffusion_rows_html(rows, win):
    if not rows:
        return '<div class="pc-empty">暂无原因扩散统计（需要历史涨停表）</div>'
    max_cnt = max([intval(x.get("count")) for x in rows] or [1])
    out = []
    for r in rows[:6]:
        cnt = intval(r.get("count"))
        width = max(4, int(cnt / max_cnt * 100)) if max_cnt else 0
        delta = r.get("delta")
        delta_txt = "新出现" if delta is None else f"{delta:+.0f}%"
        stage = str(r.get("stage") or "")
        stage_cls = "red" if stage in ("扩散", "新") else ("green" if stage == "收缩" else "")
        first = r.get("first_ratio")
        first_txt = f"{first * 100:.0f}%" if first is not None else "—"
        out.append(
            '<div class="pc-bar-row">'
            '<div class="pc-bar-label">'
            f'<span>{esc(r.get("tag"))}<span class="pc-tag {stage_cls}">{esc(stage)}</span></span>'
            f'<span class="pc-bar-num">{cnt}只 · {esc(delta_txt)}</span></div>'
            f'<div class="pc-bar-track"><div class="pc-bar-fill" style="width:{width}%"></div></div>'
            f'<div class="pc-bar-sub">前{win}日均值 {num(r.get("avg"), 1)}只 · 首板占比 {esc(first_txt)} · 最高 {intval(r.get("max_board"))} 板</div>'
            '</div>'
        )
    return "".join(out)


# ==================== 明细页签 ====================

def _render_close_tab(close_df, date_str):
    if close_df is None or close_df.empty:
        empty("暂无涨停明细")
        return
    with st.container(key="pc_zt_filter_row"):
        c1, c2, c3, c4 = st.columns([2.1, 2.1, 4.2, 1.5], vertical_alignment="center")
        with c1:
            flt = st.segmented_control(
                "涨停筛选", ["全部", "首板", "2板", "3板+"], default="3板+",
                key="pc_zt_filter", label_visibility="collapsed",
            ) or "3板+"
        default_sort = "按连板高度" if flt == "3板+" else "按市值"
        suffix = {"全部": "all", "首板": "first", "2板": "2b", "3板+": "3plus"}.get(flt, "other")
        with c2:
            sort_mode = st.segmented_control(
                "涨停排序", ["按连板高度", "按封单额", "按市值"], default=default_sort,
                key=f"pc_zt_sort_{suffix}", label_visibility="collapsed",
            ) or default_sort
        with c3:
            query = st.text_input(
                "搜索涨停股", placeholder="搜索名称 / 代码", key="pc_zt_search",
                label_visibility="collapsed",
            )
        with c4:
            pass

    view = close_df.copy()
    if "连续涨停天数" in view.columns:
        boards = pd.to_numeric(view["连续涨停天数"], errors="coerce").fillna(0)
        if flt == "首板":
            view = view[boards <= 1]
        elif flt == "2板":
            view = view[boards == 2]
        elif flt == "3板+":
            view = view[boards >= 3]
    q = str(query or "").strip().lower()
    if q and not view.empty:
        name_s = view.get("股票简称", pd.Series("", index=view.index)).astype(str).str.lower()
        code_s = view.get("股票代码", pd.Series("", index=view.index)).astype(str).str.lower()
        view = view[name_s.str.contains(re.escape(q), na=False) | code_s.str.contains(re.escape(q), na=False)]
    view = mp._sort_limit_df(view, sort_mode)
    sort_desc = "按连板高度↓（同高度按封单额）" if "连板高度" in sort_mode else f"{sort_mode}↓"
    st.caption(f"当前筛选：{flt} · {len(view)} 只 · 排序：{sort_desc} · 市值 >300 亿黄色高亮")
    _table(
        view,
        ["股票代码", "股票简称", "连续涨停天数", "收盘涨幅", "封单额(亿)", "金额(亿)",
         "市值(亿)", "首次涨停时间", "最终涨停时间", "涨停原因类别"],
        rename={"连续涨停天数": "连板", "收盘涨幅": "涨幅(%)", "封单额(亿)": "封单(亿)",
                "金额(亿)": "成交(亿)", "市值(亿)": "市值(亿)", "首次涨停时间": "首封",
                "最终涨停时间": "终封", "涨停原因类别": "涨停原因"},
        cap_col="市值(亿)", chg_col="涨幅(%)",
        formats={"涨幅(%)": "{:+.2f}", "封单(亿)": "{:.2f}", "成交(亿)": "{:.2f}", "市值(亿)": "{:.1f}"},
    )
    _download_csv(view, f"涨停明细_{date_str}.csv")


def _render_auction_tab(auction_df, date_str):
    if auction_df is None or auction_df.empty:
        empty("暂无竞价涨停数据")
        return
    c1, c2, c3 = st.columns([3, 5, 2], vertical_alignment="center")
    with c1:
        sort_mode = st.segmented_control(
            "竞价涨停排序", ["按封单额", "按市值"], default="按封单额",
            key="pc_zt_auc_sort", label_visibility="collapsed",
        ) or "按封单额"
    view = mp._sort_limit_df(auction_df, sort_mode)
    with c2:
        st.caption(f"共 {len(view)} 只 · 排序：{sort_mode}↓ · 市值 >300 亿黄色高亮")
    with c3:
        _download_csv(view, f"竞价涨停_{date_str}.csv", "下载 CSV")
    _table(
        view,
        ["股票代码", "股票简称", "竞价涨幅", "连续涨停天数", "封单额(亿)", "金额(亿)",
         "市值(亿)", "涨停原因类别"],
        rename={"竞价涨幅": "竞价涨幅(%)", "连续涨停天数": "连板", "封单额(亿)": "封单(亿)",
                "金额(亿)": "成交(亿)", "涨停原因类别": "涨停原因"},
        cap_col="市值(亿)", chg_col="竞价涨幅(%)",
        formats={"竞价涨幅(%)": "{:+.2f}", "封单(亿)": "{:.2f}", "成交(亿)": "{:.2f}", "市值(亿)": "{:.1f}"},
    )


def _render_down_tab(down_df, date_str):
    if down_df is None or down_df.empty:
        empty("暂无跌停数据")
        return
    c1, c2, c3 = st.columns([3, 5, 2], vertical_alignment="center")
    with c1:
        sort_mode = st.segmented_control(
            "跌停排序", ["按市值", "按封单额"], default="按市值",
            key="pc_zt_down_sort", label_visibility="collapsed",
        ) or "按市值"
    view = mp._sort_limit_df(down_df, sort_mode)
    if "封单额(亿)" in view.columns:
        view = view.assign(**{"封单额(亿)": pd.to_numeric(view["封单额(亿)"], errors="coerce").abs()})
    sort_desc = "按封单额绝对值↓" if "封单额" in sort_mode else "按市值↓"
    with c2:
        st.caption(f"共 {len(view)} 只 · 排序：{sort_desc} · 市值 >300 亿黄色高亮")
    with c3:
        _download_csv(view, f"跌停明细_{date_str}.csv", "下载 CSV")
    _table(
        view,
        ["股票代码", "股票简称", "连续跌停天数", "收盘跌幅", "封单额(亿)", "市值(亿)",
         "首次跌停时间", "最终跌停时间", "跌停原因类型"],
        rename={"连续跌停天数": "连跌停", "收盘跌幅": "跌幅(%)", "封单额(亿)": "封单(亿)",
                "首次跌停时间": "首封", "最终跌停时间": "终封", "跌停原因类型": "跌停原因"},
        cap_col="市值(亿)", chg_col="跌幅(%)",
        formats={"跌幅(%)": "{:+.2f}", "封单(亿)": "{:.2f}", "市值(亿)": "{:.1f}"},
    )


def _render_gene_tab(research, date_str):
    mode = st.segmented_control(
        "涨停基因视角", ["按个股", "按原因"], default="按个股",
        key="pc_zt_gene_mode", label_visibility="collapsed",
    ) or "按个股"
    if mode == "按个股":
        gene = research.get("gene_stocks")
        if gene is None or gene.empty:
            empty("暂无历史涨停数据")
            return
        c1, c2, c3, c4 = st.columns([3, 5, 2, 2], vertical_alignment="center")
        with c1:
            sort_mode = st.segmented_control(
                "个股排序", ["涨停次数", "近60日", "最新涨停"], default="涨停次数",
                key="pc_zt_gene_sort", label_visibility="collapsed",
            ) or "涨停次数"
        d = gene.copy()
        if sort_mode == "涨停次数":
            d = d.sort_values(["全部次数", "近60日次数", "涨停日期"], ascending=[False, False, False])
        elif sort_mode == "近60日":
            d = d.sort_values(["近60日次数", "全部次数", "涨停日期"], ascending=[False, False, False])
        else:
            d = d.sort_values(["涨停日期", "全部次数"], ascending=[False, False])
        with c2:
            st.caption(f"共 {len(d)} 只曾涨停股 · 排序：{sort_mode}↓")
        with c4:
            _download_csv(d, f"涨停基因个股_{date_str}.csv", "下载 CSV")
        _table(
            d,
            ["股票代码", "股票简称", "全部次数", "近60日次数", "最高板", "涨停日期", "涨停原因"],
            rename={"全部次数": "涨停次数", "近60日次数": "近60日次数", "涨停日期": "最新涨停日"},
        )
    else:
        summary = research.get("reason_summary")
        tag_long = research.get("tag_long")
        if summary is None or summary.empty:
            empty("暂无历史涨停原因数据")
            return
        c1, c2, c3 = st.columns([2.2, 5, 2.2], vertical_alignment="center")
        with c1:
            reason_sort = st.segmented_control(
                "原因列表排序", ["累计次数", "最新出现"], default="累计次数",
                key="pc_zt_reason_sort", label_visibility="collapsed",
            ) or "累计次数"
        pool = summary.sort_values(["涨停次数", "最近日期"], ascending=[False, False]).head(100).copy()
        if reason_sort == "最新出现":
            d = pool.sort_values(["最近日期", "涨停次数"], ascending=[False, False])
        else:
            d = pool.sort_values(["涨停次数", "最近日期"], ascending=[False, False])
        options = d["标签"].astype(str).tolist()
        if not options:
            empty("暂无原因标签")
            return
        today_rank = summary[summary["今日家数"] > 0].sort_values(
            ["今日家数", "涨停次数"], ascending=[False, False]
        ) if "今日家数" in summary.columns else pd.DataFrame()
        default_tag = str(today_rank.iloc[0]["标签"]) if not today_rank.empty else ""
        if default_tag not in options:
            default_tag = options[0]
        default_idx = options.index(default_tag)
        with c1:
            pass
        with c2:
            sel = st.selectbox(
                "选择原因标签（Top100 常见原因）", options, index=default_idx,
                key=f"pc_zt_reason_select_{date_str}", label_visibility="collapsed",
            )
        st.caption(f"原因候选：历史涨停次数前 {len(options)} 个常见标签，已过滤一次性长尾")
        row = d[d["标签"].astype(str) == str(sel)].iloc[0]
        st.caption(
            f"「{sel}」历史涨停 {intval(row.get('涨停次数'))} 次 · 涉及 {intval(row.get('股票数'))} 只 · "
            f"今日 {intval(row.get('今日家数'))} 只 · 最近 {row.get('最近日期') or '—'}"
        )
        dates = research.get("dates") or []
        trend_dates = dates[-20:] if dates else []
        sub = (tag_long[tag_long["标签"].astype(str) == str(sel)]
               if tag_long is not None and not tag_long.empty else pd.DataFrame())
        day_counts = sub.groupby("涨停日期")["股票代码"].nunique().to_dict() if not sub.empty else {}
        vals = [intval(day_counts.get(x)) for x in trend_dates]
        if trend_dates:
            maxv = max(vals) if vals else 0
            bars = []
            for d0, v in zip(trend_dates, vals):
                hgt = (8 + int(64 * v / maxv)) if maxv else 4
                cls = " today" if d0 == date_str else ""
                bars.append(
                    f'<div class="pc-trend-col{cls}" title="{esc(d0)} · {v}只">'
                    f'<div class="pc-trend-val">{v if v else ""}</div>'
                    f'<div class="pc-trend-fill" style="height:{hgt}px"></div>'
                    f'<div class="pc-trend-date">{esc(str(d0)[5:])}</div></div>'
                )
            st.markdown(
                '<div class="pc-card"><div class="pc-card-title">近20日该原因涨停家数 '
                f'<small>{esc(trend_dates[0])} ~ {esc(trend_dates[-1])} · 单日最高 {maxv} 只</small></div>'
                '<div class="pc-trend-bars">' + "".join(bars) + "</div></div>",
                unsafe_allow_html=True,
            )
        import modules.limit_research as lr
        assoc = lr.build_reason_stocks(tag_long, str(sel), h_dates=dates)
        if assoc is None or assoc.empty:
            empty("该原因暂无关联股票")
            return
        c1, c2, c3, c4 = st.columns([2.4, 4.5, 2.2, 2], vertical_alignment="center")
        with c1:
            stock_sort = st.segmented_control(
                "关联个股排序", ["该原因次数", "最新涨停"], default="该原因次数",
                key="pc_zt_reason_stock_sort", label_visibility="collapsed",
            ) or "该原因次数"
        if stock_sort == "最新涨停":
            assoc = assoc.sort_values(["最近涨停日", "该原因次数"], ascending=[False, False])
        else:
            assoc = assoc.sort_values(["该原因次数", "最近涨停日"], ascending=[False, False])
        with c2:
            st.caption(f"关联 {len(assoc)} 只 · 按{stock_sort}↓")
        with c4:
            _download_csv(assoc, f"涨停原因_{sel}_{date_str}.csv", "下载 CSV")
        _table(
            assoc,
            ["股票代码", "股票简称", "该原因次数", "近60日次数", "最近涨停日", "最近板数", "最近原因"],
            rename={"该原因次数": "该原因次数", "近60日次数": "近60日次数", "最近板数": "最近板数"},
        )


# ==================== 主入口 ====================

def render(date_str):
    with st.container(key="pc_limit_tools"):
        c1, c2, c3 = st.columns([2, 5, 3], vertical_alignment="center")
        with c1:
            exclude_st = st.toggle("去除 ST / *ST", value=False, key="pc_zt_ex_st")
    with st.spinner("正在加载涨停数据（HF 按需拉取）..."):
        data = mp.load_limit(date_str, exclude_st)
    if data.get("hint"):
        empty(str(data["hint"]))
        return
    if data.get("stage_hint"):
        st.info(data["stage_hint"])
    close_df = data.get("close")
    auction_df = data.get("auction")
    down_df = data.get("close_down")
    close_df = pd.DataFrame() if close_df is None else close_df
    auction_df = pd.DataFrame() if auction_df is None else auction_df
    down_df = pd.DataFrame() if down_df is None else down_df

    with st.spinner("正在整理涨停历史研究数据..."):
        research = mp.load_limit_research(date_str, exclude_st)
    st.caption("数据源：HuggingFace raw · 收盘/竞价行情与涨跌停 + metadata 涨停原因历史")
    hist_status = str(research.get("history_status") or "")
    if hist_status and not hist_status.startswith("ok"):
        st.caption(f"历史涨停原因表：{hist_status}（仅展示当日可用统计）")

    kpi_grid(_overview_cards(data.get("overview")))

    section("连板高度与分市场", "近60个交易日最高连板 · 点击柱子查看当日全部最高板身位个股")
    c1, c2 = st.columns([2.05, 1], gap="medium")
    with c1:
        rows = research.get("height") or []
        if rows:
            st.iframe(_height_chart_html(rows))
        else:
            empty("暂无历史连板高度数据")
    with c2:
        st.markdown(_market_card(research.get("market")), unsafe_allow_html=True)

    section("涨停原因结构", "原因标签集中度、状态与扩散榜 · 数据来自历史涨停原因总表")
    c1, c2 = st.columns([1.15, 1], gap="medium")
    with c1:
        st.markdown(_reason_structure_html(research.get("reason_struct")), unsafe_allow_html=True)
    with c2:
        win_label = st.segmented_control(
            "扩散窗口", ["5日", "10日", "20日"], default="5日",
            key="pc_zt_diff_win", label_visibility="collapsed",
        ) or "5日"
        win = win_label.replace("日", "")
        rows = (research.get("diffusion") or {}).get(win) or []
        diff_note = (
            f'<div class="pc-note"><b>扩散：</b>今日家数≥前{win}日均值1.5倍且至少2只；'
            f'<b>收缩：</b>低于前{win}日均值60%；其余平稳；无历史均值为新出现。</div>'
        )
        st.markdown(
            '<div class="pc-card"><div class="pc-card-title">原因扩散榜 '
            f'<small>当日家数 vs 前{win}个交易日均值 · Top6</small></div>'
            + _diffusion_rows_html(rows, win)
            + diff_note + '</div>',
            unsafe_allow_html=True,
        )

    section("涨停明细与研究", "涨停 / 竞价涨停 / 跌停 / 涨停基因 · 表格支持排序，明细可导出 CSV")
    tab = st.segmented_control(
        "明细类型", ["涨停明细", "竞价涨停", "跌停明细", "涨停基因"], default="涨停明细",
        key="pc_zt_tab", label_visibility="collapsed",
    ) or "涨停明细"
    if tab == "涨停明细":
        _render_close_tab(close_df, date_str)
    elif tab == "竞价涨停":
        _render_auction_tab(auction_df, date_str)
    elif tab == "跌停明细":
        _render_down_tab(down_df, date_str)
    else:
        _render_gene_tab(research, date_str)

    note(
        "<b>口径说明：</b>涨停/跌停家数与连板高度取当日收盘涨跌停；连板图柱子为每日最高连板，"
        "点击柱子列出当日全部最高板个股（非 ST 在前）；市值 >300 亿在明细表中黄色高亮；"
        "跌停封单额展示为绝对值并按数值排序。"
    )
