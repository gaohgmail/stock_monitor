# -*- coding: utf-8 -*-
"""手机端复盘页面（初版）。

数据统一从 HuggingFace 数据仓按需拉取（复用现有 hf_sync / 数据层），
GitHub 仓库只放代码；页面按手机单列卡片布局，不依赖桌面端宽屏表格。
"""
import html
import io
import json
import re
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.service_layer import market_service
from modules import subthemes
from modules.limit_structure import build_limit_data, load_market
from tools.config import SENTIMENT_TREND_PATH
from tools.data_loader import get_trade_dates
from tools.date_utils import ensure_datetime

DESKTOP_URL = "https://stockmonitor-888.streamlit.app"
PAGES_URL = "https://gaohgmail.github.io/stock_monitor/"
LOCAL_PAGES_URL = "https://gaohgmail.github.io/stock_monitor/local.html"


# ==================== 通用格式化 / HTML ====================

def _e(value):
    return html.escape(str(value if value is not None else ""))


def _is_na(value):
    try:
        return value is None or (isinstance(value, float) and np.isnan(value)) or pd.isna(value)
    except Exception:
        return value is None


def _num(value, digits=1, unit="", signed=False):
    if _is_na(value):
        return "—"
    try:
        v = float(value)
    except Exception:
        return "—"
    fmt = f"{{:{'+' if signed else ''}.{digits}f}}"
    return fmt.format(v) + unit


def _pct(value, digits=2, signed=False):
    if _is_na(value):
        return "—"
    return _num(value, digits=digits, unit="%", signed=signed)


def _intval(value, default=0):
    try:
        if _is_na(value):
            return default
        return int(float(value))
    except Exception:
        return default


def _flag(row, col):
    try:
        if col not in row.index:
            return False
        v = row.get(col)
        if _is_na(v):
            return False
        if isinstance(v, str):
            return v.strip().lower() in ("true", "1", "yes", "是")
        return bool(v)
    except Exception:
        return False


def _tone(value):
    try:
        v = float(value)
    except Exception:
        return "flat"
    if v > 0:
        return "up"
    if v < 0:
        return "down"
    return "flat"


def _short_date(date_str):
    return str(date_str)[5:] if len(str(date_str)) >= 10 else str(date_str)


def _card(title, value_html, sub_html="", tone=""):
    return (
        '<div class="m-card">'
        f'<div class="m-card-title">{_e(title)}</div>'
        f'<div class="m-card-value {tone}">{value_html}</div>'
        f'<div class="m-card-sub">{sub_html}</div>'
        '</div>'
    )


def _grid(cards):
    st.markdown('<div class="m-grid">' + "".join(cards) + "</div>", unsafe_allow_html=True)


def _section(title, sub=""):
    s = f'<div class="m-section-sub">{sub}</div>' if sub else ""
    st.markdown(f'<div class="m-section"><div class="m-section-title">{_e(title)}</div>{s}</div>',
                unsafe_allow_html=True)


def _empty(text):
    st.markdown(f'<div class="m-empty">{_e(text)}</div>', unsafe_allow_html=True)


# ==================== 数据加载（缓存） ====================

def _read_github_sentiment_table():
    """读取 GitHub 仓库内的情绪总表快照（与桌面端同源）。"""
    try:
        if SENTIMENT_TREND_PATH.exists() and SENTIMENT_TREND_PATH.stat().st_size > 0:
            df = pd.read_csv(SENTIMENT_TREND_PATH, dtype={"日期": str})
            if df is not None and not df.empty:
                df = df.copy()
                df["日期"] = df["日期"].astype(str).str[:10]
                return df
    except Exception:
        pass
    return pd.DataFrame()


def _read_hf_sentiment_history():
    """HF 兜底一：读取 HF 数据仓「情绪总表历史版本」的最新快照。"""
    try:
        from tools.hf_sync import HF_DATASET, HF_ENDPOINT, remote_files
        files = [
            f for f in remote_files()
            if f.startswith("情绪总表历史版本/daily_sentiment_trend_") and f.endswith(".csv")
        ]
        if not files:
            return pd.DataFrame()
        rel = sorted(files)[-1]
        url = (f"{HF_ENDPOINT}/datasets/{HF_DATASET}/resolve/main/"
               f"{urllib.parse.quote(rel, safe='/')}")
        req = urllib.request.Request(url, headers={"User-Agent": "stock-monitor-mobile/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            df = pd.read_csv(io.BytesIO(resp.read()), dtype={"日期": str})
        if df is not None and not df.empty and "日期" in df.columns:
            df = df.copy()
            df["日期"] = df["日期"].astype(str).str[:10]
            return df
    except Exception:
        pass
    return pd.DataFrame()


def _compute_sentiment_from_hf(date_str, trend_days=60):
    """HF 兜底二：当 GitHub 快照与 HF 历史表都缺该日期时，用 HF raw 即时计算。"""
    try:
        from modules.analyzer_market_1 import calculate_derivatives, process_single_date
        all_dates = [d.strftime("%Y-%m-%d") for d in get_trade_dates(count=400)]
        window = [d for d in all_dates if d <= date_str][-trend_days:]
        if date_str not in window:
            window.append(date_str)
        window = sorted(set(window))[-trend_days:]
        rows = []
        for d in window:
            try:
                row = process_single_date(datetime.strptime(d, "%Y-%m-%d"))
            except Exception:
                row = None
            if row:
                rows.append(row)
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows).sort_values("日期", key=lambda x: pd.to_datetime(x))
        df = calculate_derivatives(df)
        if "_raw_date" in df.columns:
            df = df.drop(columns=["_raw_date"])
        df["日期"] = df["日期"].astype(str).str[:10]
        return df.sort_values("日期")
    except Exception:
        return pd.DataFrame()


def _slice_sentiment(df, date_str, trend_days=60):
    if df is None or df.empty or "日期" not in df.columns:
        return pd.DataFrame(), None
    all_dates = sorted(df["日期"].dropna().astype(str).str[:10].unique().tolist())
    window = [d for d in all_dates if d <= date_str][-trend_days:]
    if not window:
        return pd.DataFrame(), None
    part = df[df["日期"].astype(str).str[:10].isin(window)].copy().sort_values("日期")
    records = part.to_dict("records")
    selected = next((r for r in records if str(r.get("日期")) == date_str), None)
    return part, selected


def _with_sentiment_dna(part):
    """与桌面端一致：补滚动百分位（竞价 20 日、收盘 60 日窗口）。"""
    if part is None or part.empty:
        return part
    try:
        from ui.components.percentile_calculator import calculate_market_dna
        out = part.copy()
        out["日期"] = pd.to_datetime(out["日期"], errors="coerce")
        out = out.sort_values("日期").reset_index(drop=True)
        out = calculate_market_dna(out, prefix="竞价_", window=20)
        out = calculate_market_dna(out, prefix="收盘_", window=60)
        out["日期"] = out["日期"].dt.strftime("%Y-%m-%d")
        return out
    except Exception:
        return part


@st.cache_data(ttl=900, show_spinner=False)
def load_overview(date_str, trend_days=60):
    """与桌面端同源：GitHub 情绪总表快照；失败/缺日期时用 HF 历史表与 HF raw 兜底。"""
    def _pack(part, selected, source):
        part = _with_sentiment_dna(part)
        recs = part.to_dict("records") if part is not None and not part.empty else []
        sel = next((r for r in recs if str(r.get("日期")) == date_str), None)
        return {"row": sel, "rows": recs, "source": source}

    df = _read_github_sentiment_table()
    part, selected = _slice_sentiment(df, date_str, trend_days)
    if selected is not None:
        return _pack(part, selected, "GitHub 情绪总表")

    # GitHub 快照缺失该日期：先看 HF 情绪总表历史版本
    hf_df = _read_hf_sentiment_history()
    part, selected = _slice_sentiment(hf_df, date_str, trend_days)
    if selected is not None:
        return _pack(part, selected, "HF 情绪总表历史版本")

    # 仍缺：用 HF raw 即时计算所选日期及趋势窗口
    calc_df = _compute_sentiment_from_hf(date_str, trend_days)
    part, selected = _slice_sentiment(calc_df, date_str, trend_days)
    if selected is not None:
        return _pack(part, selected, "HF raw 实时计算")
    records = part.to_dict("records") if not part.empty else []
    return {"row": None, "rows": records, "source": "未取到数据"}

def _limit_reversal_flags(mkt, exclude_st=False):
    """按价格判定地天板/天地板：
    地天板 = 最低价触及跌停价 且 收盘价等于涨停价；
    天地板 = 最高价触及涨停价 且 收盘价等于跌停价。
    返回命中股票的 股票代码/股票简称/地天板/天地板。
    """
    cols = ["股票代码", "股票简称", "价格", "涨停价", "跌停价", "最高价", "最低价"]
    if mkt is None or mkt.empty or any(c not in mkt.columns for c in cols):
        return pd.DataFrame(columns=["股票代码", "股票简称", "地天板", "天地板"])
    m = mkt.copy()
    if exclude_st and "股票简称" in m.columns:
        m = m[~m["股票简称"].astype(str).str.upper().str.contains("ST", na=False)]
    close = pd.to_numeric(m["价格"], errors="coerce")
    up = pd.to_numeric(m["涨停价"], errors="coerce")
    down = pd.to_numeric(m["跌停价"], errors="coerce")
    high = pd.to_numeric(m["最高价"], errors="coerce")
    low = pd.to_numeric(m["最低价"], errors="coerce")
    valid = (close > 0) & (up > 0) & (down > 0)
    eps = 0.005
    m["地天板"] = valid & ((low - down).abs() <= eps) & ((close - up).abs() <= eps)
    m["天地板"] = valid & ((high - up).abs() <= eps) & ((close - down).abs() <= eps)
    hit = m[m["地天板"] | m["天地板"]]
    return hit[["股票代码", "股票简称", "地天板", "天地板"]].reset_index(drop=True)


@st.cache_data(ttl=300, show_spinner=False)
def load_limit(date_str, exclude_st=False):
    data = build_limit_data(date_str, exclude_st=exclude_st)
    try:
        mkt_close = load_market(date_str, "收盘")
        # 收盘/竞价涨停明细补总市值（亿元），用于手机端市值排序与展示
        for key, stage in [("close", "收盘"), ("auction", "竞价")]:
            df = data.get(key)
            if df is None or df.empty:
                continue
            if "市值(亿)" in df.columns:
                data[key] = df.assign(**{"市值(亿)": pd.to_numeric(df["市值(亿)"], errors="coerce").fillna(0)})
                continue
            mkt = mkt_close if stage == "收盘" else load_market(date_str, stage)
            if mkt is None or mkt.empty or "总市值" not in mkt.columns or "股票代码" not in df.columns:
                continue
            cap_map = mkt.drop_duplicates("股票代码").set_index("股票代码")["总市值"]
            caps = pd.to_numeric(df["股票代码"].map(cap_map), errors="coerce").fillna(0)
            data[key] = df.assign(**{"市值(亿)": caps})
        for key in ["close_down", "auction_down"]:
            df = data.get(key)
            if df is None or df.empty:
                continue
            updates = {}
            if "市值(亿)" in df.columns:
                updates["市值(亿)"] = pd.to_numeric(df["市值(亿)"], errors="coerce").fillna(0)
            if "封单额(亿)" in df.columns:
                # 跌停封单是卖一压单，原值为负；手机端展示与排序统一用绝对值
                updates["封单额(亿)"] = pd.to_numeric(df["封单额(亿)"], errors="coerce").fillna(0).abs()
            if updates:
                data[key] = df.assign(**updates)

        # 地天板 / 天地板：价格判定后给明细打标，并在涨停页概况卡片展示
        rev = _limit_reversal_flags(mkt_close, exclude_st)
        for key in ["close", "close_down"]:
            df = data.get(key)
            if df is None or df.empty or "股票代码" not in df.columns:
                continue
            merged = df.merge(rev[["股票代码", "地天板", "天地板"]], on="股票代码", how="left")
            for c in ["地天板", "天地板"]:
                if c in merged.columns:
                    merged[c] = merged[c].eq(True)
            data[key] = merged
        ov = dict(data.get("overview") or {})
        ditian = rev[rev["地天板"]] if not rev.empty else rev
        tiandi = rev[rev["天地板"]] if not rev.empty else rev
        ov["ditian_count"] = int(len(ditian))
        ov["tiandi_count"] = int(len(tiandi))
        ov["ditian_names"] = ditian["股票简称"].astype(str).tolist() if not ditian.empty else []
        ov["tiandi_names"] = tiandi["股票简称"].astype(str).tolist() if not tiandi.empty else []
        data["overview"] = ov
    except Exception:
        pass
    return data


@st.cache_data(ttl=600, show_spinner=False)
def load_theme(date_str, window=10):
    resp = subthemes.analyze(date_str, window=window, mode="main")
    wf = subthemes.daily_wordfreq(date_str) if not resp.get("hint") else {}
    return resp, wf


@st.cache_data(ttl=600, show_spinner=False)
def load_theme_dates():
    return subthemes.available_dates(limit=250)


@st.cache_data(ttl=600, show_spinner=False)
def load_stock_market(date_str):
    m = load_market(date_str, stage="收盘")
    if m.empty:
        return m
    for c in ["价格", "昨收盘", "开盘价", "最高价", "最低价", "涨跌幅", "金额",
              "换手率", "振幅", "流通市值", "总市值", "量比"]:
        if c in m.columns:
            m[c] = pd.to_numeric(m[c], errors="coerce")
    return m


def _read_limit_reason_rows(date_str):
    """读取某交易日 raw 收盘涨跌停，按 6 位代码映射涨停/跌停原因。"""
    out = {}
    try:
        from tools.config import DATA_DIR
        from tools.utils import safe_read_csv
        df = safe_read_csv(DATA_DIR / f"{date_str}_收盘涨跌停.csv")
        if df is None or df.empty or "股票代码" not in df.columns:
            return out
        for _, r in df.iterrows():
            m = re.search(r"\d{6}", str(r.get("股票代码") or ""))
            if not m:
                continue
            reason = str(r.get("涨停原因类别") or "").strip()
            if reason.lower() == "nan":
                reason = ""
            down_reason = str(r.get("跌停原因类型") or "").strip()
            if down_reason.lower() == "nan":
                down_reason = ""
            out[m.group(0)] = {
                "status": str(r.get("涨跌停") or "").strip(),
                "reason": reason,
                "down_reason": down_reason,
            }
    except Exception:
        pass
    return out


@st.cache_data(ttl=60, show_spinner=False)
def load_stock_limit_reasons(date_str):
    """当日收盘涨跌停表：按 6 位股票代码映射涨停原因（仅涨停/跌停股有记录）。"""
    return _read_limit_reason_rows(date_str)


def _merge_reason_tokens(new_reason, old_all):
    """把当日原因放到最前，与历史全部原因按 + 去重。"""
    out = []
    seen = set()
    for text in [new_reason, old_all]:
        for tok in re.split(r"[+＋]", str(text or "")):
            tok = tok.strip()
            if tok and tok not in seen:
                seen.add(tok)
                out.append(tok)
    return "+".join(out)


@st.cache_data(ttl=60, show_spinner=False)
def load_latest_reason_payload(kind="涨停", date_str=""):
    """读取 HF metadata/{kind}原因最近.csv，返回 (映射, 状态说明)。

    收盘后流水线尚未把当日 metadata 推到 HF 时，若页面所选日期晚于表内最新日期，
    直接复用当日 raw 收盘涨跌停补足，避免个股页把当日涨停误显示成昨日历史。
    """
    filename = f"{kind}原因最近.csv"
    out = {}
    max_date = ""
    try:
        from tools.config import DATA_DIR
        from tools.hf_sync import ensure_metadata, metadata_status
        from tools.utils import safe_read_csv
        path = ensure_metadata(filename, max_age=120)
        df = None
        note = ""
        if path is None:
            note = f"未取到 HF metadata/{filename}（{metadata_status(filename) or 'download failed'}）"
        else:
            df = safe_read_csv(path)
            if df is None or df.empty or "股票代码" not in df.columns:
                try:
                    size = path.stat().st_size if path.exists() else 0
                except Exception:
                    size = -1
                note = f"CSV 读取为空或缺少股票代码（{filename}, {size}B）"
                df = None
        if df is not None:
            for _, r in df.iterrows():
                m = re.search(r"\d+", str(r.get("股票代码") or ""))
                if not m:
                    continue
                code = m.group(0).zfill(6)[-6:]
                d = str(r.get(f"最近{kind}日") or "").strip()
                if d and d > max_date:
                    max_date = d
                out[code] = {
                    "date": d,
                    "reason": str(r.get(f"最近{kind}原因") or "").strip(),
                    "count": _intval(r.get(f"{kind}次数")),
                    "all_reasons": str(r.get(f"全部{kind}原因") or "").strip(),
                }
            note = f"ok {len(out)}只"
        date_str = str(date_str or "").strip()[:10]
        if date_str and date_str > max_date:
            raw = _read_limit_reason_rows(date_str)
            added = 0
            for code, info in raw.items():
                if info.get("status") != kind:
                    continue
                prev = out.get(code) or {}
                prev_date = str(prev.get("date") or "").strip()
                reason = str(info.get("reason" if kind == "涨停" else "down_reason") or "").strip()
                prev_count = _intval(prev.get("count"))
                count = prev_count + 1 if prev_date and prev_date < date_str else max(prev_count, 1)
                all_reasons = _merge_reason_tokens(reason, prev.get("all_reasons") or "") if prev_date < date_str else reason
                out[code] = {
                    "date": date_str,
                    "reason": reason,
                    "count": count,
                    "all_reasons": all_reasons,
                }
                added += 1
            if added:
                suffix = f"用 {date_str} 当日{kind}文件补足 {added} 只"
                note = f"{note}，{suffix}" if note.startswith("ok ") else f"历史表未加载（{note}），已{suffix}"
        return out, note
    except Exception as e:
        return out, f"{type(e).__name__}: {str(e)[:80]}"


def load_latest_reason_map(kind="涨停", date_str=""):
    return load_latest_reason_payload(kind, date_str)[0]


@st.cache_data(ttl=120, show_spinner=False)
def load_limit_reason_history():
    """读取 HF metadata/涨停原因历史.csv（逐日涨停原因总表）。"""
    from modules.limit_research import HIST_COLS, clean_history
    try:
        from tools.hf_sync import ensure_metadata, metadata_status
        from tools.utils import safe_read_csv
        path = ensure_metadata("涨停原因历史.csv", max_age=120)
        if path is None:
            return clean_history(None), f"未加载（{metadata_status('涨停原因历史.csv') or 'download failed'}）"
        df = safe_read_csv(path)
        if df is None or df.empty or "股票代码" not in df.columns:
            return clean_history(None), "CSV 为空或缺少股票代码"
        return clean_history(df), f"ok {len(df)}行"
    except Exception as e:
        return clean_history(None), f"{type(e).__name__}: {str(e)[:80]}"


@st.cache_data(ttl=120, show_spinner=False)
def load_limit_research(date_str, exclude_st=False):
    """涨停页研究数据：原因结构/扩散、分市场、连板高度、涨停基因。"""
    from modules.limit_research import build_research
    history, hist_status = load_limit_reason_history()
    data = load_limit(date_str, exclude_st)
    close_df = data.get("close")
    if close_df is None:
        close_df = pd.DataFrame()
    res = build_research(history, close_df, date_str, exclude_st=exclude_st)
    res["history_status"] = hist_status
    return res


# ==================== 总览 ====================

def _row_value(row, key):
    if not row:
        return None
    return row.get(key)


def _prev_value(prev, key):
    if not prev:
        return None
    return prev.get(key)


def _signed_span(diff, digits=1, unit="", invert=False):
    """invert=True 用于跌停/极弱等负向指标：增加显绿(坏)、减少显红(好)。"""
    if _is_na(diff):
        return '<span class="flat">—</span>'
    try:
        v = float(diff)
    except Exception:
        return '<span class="flat">—</span>'
    if v == 0:
        cls = "flat"
    elif invert:
        cls = "down" if v > 0 else "up"
    else:
        cls = "up" if v > 0 else "down"
    return f'<span class="{cls}">{v:+.{digits}f}{unit}</span>'


def _pct_meta(pct):
    if _is_na(pct):
        return None
    try:
        v = float(pct)
    except Exception:
        return None
    if v >= 80:
        return "m-pct-hot", f"{v:.0f}% 强势"
    if v <= 20:
        return "m-pct-cold", f"{v:.0f}% 冰点"
    if v >= 60:
        return "m-pct-warm", f"{v:.0f}% 偏强"
    if v <= 40:
        return "m-pct-cool", f"{v:.0f}% 偏弱"
    return "m-pct-mid", f"{v:.0f}% 中性"


def _single_pct_row(pct):
    meta = _pct_meta(pct)
    if not meta:
        return ""
    cls, text = meta
    return (
        '<div class="m-pct-row"><span class="m-pct-label">滚动水位</span>'
        f'<span class="m-pct-pill {cls}">{_e(text)}</span></div>'
    )


def _dual_pct_row(pcts, labels):
    badges = []
    for i, pct in enumerate(pcts):
        meta = _pct_meta(pct)
        if not meta:
            continue
        cls, text = meta
        prefix = labels[i] if i < len(labels) else ""
        if prefix and text.endswith(prefix):
            text = text[:-len(prefix)].strip()
        label_text = f"{prefix} {text}".strip()
        badges.append(f'<span class="m-pct-pill {cls}">{_e(label_text)}</span>')
    if not badges:
        return ""
    return '<div class="m-dual-pcts">' + "".join(badges) + "</div>"


def _ov_card(title, value_html, delta_html="", sub_html="", tone="", pct=None,
             pcts=None, pct_labels=None, extra_cls=""):
    pct_html = ""
    if pct is not None:
        pct_html = _single_pct_row(pct)
    elif pcts:
        pct_html = _dual_pct_row(pcts, pct_labels or ("", ""))
    sub = f'<div class="m-card-sub">{sub_html}</div>' if sub_html else ""
    delta = f'<div class="m-delta">{delta_html}</div>' if delta_html else ""
    return (
        f'<div class="m-card {extra_cls}">'
        f'<div class="m-card-title">{_e(title)}</div>'
        f'<div class="m-card-value {tone}">{value_html}</div>'
        f'{delta}{sub}{pct_html}'
        '</div>'
    )


def _ov_wide_card(title, inner_html, sub_html=""):
    sub = f'<div class="m-card-sub">{sub_html}</div>' if sub_html else ""
    return (
        '<div class="m-card m-card-wide">'
        f'<div class="m-card-title">{_e(title)}</div>'
        f'{inner_html}{sub}'
        '</div>'
    )


def _fund_cards(row, prev, stage):
    total = row.get(f"{stage}_总额")
    total_prev = _prev_value(prev, f"{stage}_总额")
    diff = total - total_prev if (not _is_na(total) and not _is_na(total_prev)) else None
    chg_pct = diff / total_prev * 100 if (diff is not None and total_prev not in (None, 0)) else None
    delta = f"环比 {_signed_span(diff, 1, '亿')}"
    if chg_pct is not None:
        delta += f"（{_signed_span(chg_pct, 1, '%')}）"
    amount_bits = []
    for label, col in [("沪", f"{stage}_上海额"), ("创", f"{stage}_创业额"), ("科", f"{stage}_科创额")]:
        v = row.get(col)
        if not _is_na(v):
            amount_bits.append(f"{label} {_num(v, 0, '亿')}")
    cards = [
        _ov_card(
            "成交额", _num(total, 1, "亿"), delta,
            " · ".join(amount_bits), pct=row.get(f"{stage}_成交额百分位"),
        ),
    ]

    top = row.get(f"{stage}_前15占比")
    top_prev = _prev_value(prev, f"{stage}_前15占比")
    top_diff = top - top_prev if (not _is_na(top) and not _is_na(top_prev)) else None
    cards.append(_ov_card(
        "前15成交占比", _pct(top, 1),
        f"较昨日 {_signed_span(top_diff, 2, 'pp')}",
        "成交额 Top15 / 全市场", pct=row.get(f"{stage}_前15占比_pct"),
    ))
    return cards


def _dual_overview_card(title, v1, v2, d1, d2, sub, pcts, labels, invert_second=False):
    value_html = (
        f'<span class="up">{_num(v1, 0)}</span><span class="m-slash">/</span>'
        f'<span class="down">{_num(v2, 0)}</span>'
    )
    delta_html = (
        f'<span class="m-dt-label">{_e(labels[0])}</span> {_signed_span(d1, 0, "家")}'
        f'&nbsp;&nbsp;<span class="m-dt-label">{_e(labels[1])}</span> '
        f'{_signed_span(d2, 0, "家", invert=invert_second)}'
    )
    return _ov_card(title, value_html, delta_html, sub, pcts=pcts, pct_labels=labels)


def _market_split_card(row, prev, stage):
    rows_html = []
    for label, ratio_key, amount_key, diff_key in [
        ("上海", "上海涨跌比", "上海额", "上海额_diff"),
        ("创业", "创业涨跌比", "创业额", "创业额_diff"),
        ("科创", "科创涨跌比", "科创额", "科创额_diff"),
    ]:
        ratio = row.get(f"{stage}_{ratio_key}")
        ratio_prev = _prev_value(prev, f"{stage}_{ratio_key}")
        ratio_diff = ratio - ratio_prev if (not _is_na(ratio) and not _is_na(ratio_prev)) else None
        tone = "up" if (not _is_na(ratio) and float(ratio) >= 1) else "down"
        amount = row.get(f"{stage}_{amount_key}")
        amount_diff = _prev_value(prev, f"{stage}_{amount_key}")
        amount_diff = (amount - amount_diff) if (not _is_na(amount) and not _is_na(amount_diff)) else row.get(f"{stage}_{diff_key}")
        sub = f"额 {_num(amount, 0, '亿')}"
        if not _is_na(amount_diff):
            sub += f" · 较昨 {float(amount_diff):+.0f}亿"
        rows_html.append(
            '<div class="m-mini-row">'
            f'<div class="m-mini-top"><span>{_e(label)}</span>'
            f'<span><b class="{tone}">{_num(ratio, 2)}</b> '
            f'<i class="m-mini-delta">{_signed_span(ratio_diff, 2)}</i></span></div>'
            f'<div class="m-mini-sub">{_e(sub)}</div>'
            '</div>'
        )
    inner = '<div class="m-mini-rows">' + "".join(rows_html) + "</div>"
    return (
        '<div class="m-card">'
        '<div class="m-card-title">分市场涨跌比</div>'
        f'{inner}'
        '</div>'
    )


def _index_card_html(row, prev, stage):
    items = []
    for label, key in [
        ("上证", "上证涨跌幅"), ("深证", "深证涨跌幅"),
        ("创业板", "创业涨跌幅"), ("科创50", "科创涨跌幅"),
    ]:
        val = row.get(f"{stage}_{key}")
        prev_val = _prev_value(prev, f"{stage}_{key}")
        d = val - prev_val if (not _is_na(val) and not _is_na(prev_val)) else None
        items.append(
            '<div class="m-index-item">'
            f'<span class="lab">{_e(label)}</span>'
            f'<b class="val {_tone(val)}">{_pct(val, 2, signed=True)}</b>'
            f'<span class="chg">较昨 {_signed_span(d, 2, "pp")}</span>'
            '</div>'
        )
    inner = '<div class="m-index-grid">' + "".join(items) + "</div>"
    return _ov_wide_card(
        f"{stage}指数表现", inner,
        "指数涨跌幅（%）· 较昨为涨跌幅差（pp）",
    )


def _breadth_cards(row, prev, stage):
    ratio = row.get(f"{stage}_全场涨跌比")
    ratio_prev = _prev_value(prev, f"{stage}_全场涨跌比")
    ratio_diff = ratio - ratio_prev if (not _is_na(ratio) and not _is_na(ratio_prev)) else None
    ratio_tone = "up" if (not _is_na(ratio) and float(ratio) >= 1) else "down"
    ratio_card = _ov_card(
        "全场涨跌比", _num(ratio, 2),
        f"较昨日 {_signed_span(ratio_diff, 2)}",
        f"上涨 {_num(row.get(f'{stage}_上涨'), 0)} 家 / 下跌 {_num(row.get(f'{stage}_下跌'), 0)} 家",
        ratio_tone, pct=row.get(f"{stage}_涨跌比_pct"), extra_cls="m-card-hl",
    )

    up_n, down_n = row.get(f"{stage}_涨停"), row.get(f"{stage}_跌停")
    up_d = row.get(f"{stage}_涨停_diff")
    down_d = row.get(f"{stage}_跌停_diff")
    limit_card = _dual_overview_card(
        "涨停 / 跌停", up_n, down_n, up_d, down_d, "涨停家数 / 跌停家数",
        [row.get(f"{stage}_涨停数百分位"), row.get(f"{stage}_跌停数百分位")],
        ("涨停", "跌停"), invert_second=True,
    )

    strong, weak = row.get(f"{stage}_强力"), row.get(f"{stage}_极弱")
    strong_d, weak_d = row.get(f"{stage}_强力_diff"), row.get(f"{stage}_极弱_diff")
    strong_card = _dual_overview_card(
        "强势 / 弱势", strong, weak, strong_d, weak_d, "涨跌幅 ≥7% / ≤-7%",
        [row.get(f"{stage}_强力数百分位"), row.get(f"{stage}_极弱数百分位")],
        ("强势", "弱势"), invert_second=True,
    )
    return [ratio_card, limit_card, strong_card, _market_split_card(row, prev, stage)]


def _yangjia_html(row, prev, stage):
    def metric(label, key):
        val = row.get(key) if row else None
        d = None
        if prev and not _is_na(val) and not _is_na(prev.get(key)):
            try:
                d = float(val) - float(prev.get(key))
            except Exception:
                d = None
        sub = (f'<span class="m-kv-delta {_tone(d)}">{_num(d, 2, "pp", signed=True)}</span>'
               if d is not None else "")
        return (
            f'<div class="m-kv"><span class="m-kv-label">{_e(label)}</span>'
            f'<span class="m-kv-right"><b class="{_tone(val)}">{_pct(val, 2, signed=True)}</b>{sub}</span></div>'
        )

    core_prefix = f"{stage}_核心"
    monster_prefix = f"{stage}_妖股"
    if stage == "收盘":
        core_inner = (
            metric("赚钱", f"{core_prefix}赚钱")
            + metric("承接", f"{core_prefix}承接")
            + metric("溢价", f"{core_prefix}溢价")
        )
        monster_inner = (
            metric("赚钱", f"{monster_prefix}赚钱")
            + metric("承接", f"{monster_prefix}承接")
            + metric("溢价", f"{monster_prefix}溢价")
        )
    else:
        core_inner = metric("溢价", f"{core_prefix}溢价")
        monster_inner = metric("溢价", f"{monster_prefix}溢价")
    return (
        '<div class="m-grid">'
        f'<div class="m-card"><div class="m-card-title">核心 · 成交额Top15</div>{core_inner}</div>'
        f'<div class="m-card"><div class="m-card-title">妖股 · 涨幅Top20</div>{monster_inner}</div>'
        '</div>'
    )


def _base_chart_figure(fig, height=195, showlegend=False):
    fig.update_layout(
        height=height,
        margin=dict(l=2, r=4, t=10, b=2),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        hovermode="x unified",
        showlegend=showlegend,
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0, font=dict(size=9)),
        xaxis=dict(type="category", showgrid=False, tickfont=dict(size=9), nticks=6, fixedrange=True),
        yaxis=dict(gridcolor="#eef2f7", tickfont=dict(size=9), zeroline=False, fixedrange=True),
        font=dict(size=10, color="#475569"),
    )
    return fig


def _chart_block(key, title, fig):
    with st.container(key=f"mob_chart_{key}"):
        st.markdown(f'<div class="m-chart-title">{_e(title)}</div>', unsafe_allow_html=True)
        st.plotly_chart(
            fig, width="stretch",
            config={"displayModeBar": False, "displaylogo": False, "responsive": True},
        )


def _render_overview_charts(rows, stage):
    df = pd.DataFrame(rows)
    if df.empty:
        _empty("暂无趋势数据")
        return
    df["日期"] = df["日期"].astype(str).str[:10]
    x = [_short_date(d) for d in df["日期"]]

    def series(col):
        if col not in df.columns:
            return pd.Series([np.nan] * len(df), dtype="float64")
        return pd.to_numeric(df[col], errors="coerce")

    amount = series(f"{stage}_总额")
    ratio = series(f"{stage}_全场涨跌比")
    up_n = series(f"{stage}_涨停")
    down_n = series(f"{stage}_跌停")
    top15 = series(f"{stage}_前15占比")

    if amount.notna().any():
        fig = go.Figure(go.Bar(
            x=x, y=amount, marker_color="#2563eb",
            hovertemplate="%{x}<br>成交额：%{y:.1f}亿<extra></extra>",
        ))
        _base_chart_figure(fig)
        fig.update_yaxes(tickformat=",d")
        _chart_block("amount", f"{stage}成交额（亿元）", fig)

    if ratio.notna().any():
        colors = ["#d92020" if (not _is_na(v) and float(v) >= 1) else "#12924a" for v in ratio]
        fig = go.Figure(go.Bar(
            x=x, y=ratio, marker_color=colors,
            hovertemplate="%{x}<br>涨跌比：%{y:.2f}<extra></extra>",
        ))
        fig.add_hline(y=1, line_dash="dot", line_color="#94a3b8", line_width=1)
        _base_chart_figure(fig)
        _chart_block("ratio", f"{stage}全场涨跌比（红 ≥1 / 绿 <1）", fig)

    if up_n.notna().any() or down_n.notna().any():
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=x, y=up_n, name="涨停", mode="lines",
            line=dict(color="#d92020", width=2),
            hovertemplate="涨停：%{y:.0f}家<extra></extra>",
        ))
        fig.add_trace(go.Scatter(
            x=x, y=down_n, name="跌停", mode="lines",
            line=dict(color="#12924a", width=2),
            hovertemplate="跌停：%{y:.0f}家<extra></extra>",
        ))
        _base_chart_figure(fig, showlegend=True)
        _chart_block("limit", f"{stage}涨停 / 跌停家数", fig)

    if top15.notna().any() and amount.notna().any():
        from plotly.subplots import make_subplots
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        fig.add_trace(go.Bar(
            x=x, y=amount, name="成交额",
            marker_color="#93c5fd", opacity=0.55,
            hovertemplate="成交额：%{y:.1f}亿<extra></extra>",
        ), secondary_y=True)
        fig.add_trace(go.Scatter(
            x=x, y=top15, name="前15占比", mode="lines",
            line=dict(color="#7c3aed", width=2.2),
            hovertemplate="前15占比：%{y:.1f}%<extra></extra>",
        ), secondary_y=False)
        _base_chart_figure(fig, height=205, showlegend=True)
        fig.update_yaxes(gridcolor="#eef2f7", tickfont=dict(size=9), zeroline=False,
                         fixedrange=True, secondary_y=False)
        fig.update_yaxes(gridcolor="rgba(0,0,0,0)", tickfont=dict(size=9), zeroline=False,
                         fixedrange=True, secondary_y=True, tickformat=",d")
        _chart_block("top15", f"{stage}前15成交占比（%）+ 成交额（亿元·副轴）", fig)


def render_overview(date_str):
    with st.spinner("正在加载情绪总表..."):
        data = load_overview(date_str)
    rows = data.get("rows") or []
    row = data.get("row")
    if not row:
        _empty(f"{date_str} 暂无行情数据（可能非交易日或行情尚未更新）")
        return

    idx = next((i for i, r in enumerate(rows) if str(r.get("日期")) == date_str), len(rows) - 1)
    prev = rows[idx - 1] if idx > 0 else None
    st.caption(f"数据源：{data.get('source', 'GitHub 情绪总表')} · 近 {len(rows)} 个交易日")

    stage = st.segmented_control(
        "阶段", ["收盘", "竞价"], default="收盘", key="mob_ov_stage",
        label_visibility="collapsed",
    ) or "收盘"

    _section("资金面", f"{stage}口径 · 环比=较上一交易日 · 滚动水位：收盘60日 / 竞价20日")
    _grid(_fund_cards(row, prev, stage))

    _section("市场广度", f"{stage}口径 · 涨跌比、涨跌停、强弱与分市场")
    _grid(_breadth_cards(row, prev, stage))
    st.markdown(_index_card_html(row, prev, stage), unsafe_allow_html=True)

    _section(
        "养家心法",
        "赚钱=收盘/昨收 · 承接=收盘/开盘 · 溢价=开盘/昨收；环比为日度差值（pp）"
        if stage == "收盘" else "竞价阶段展示核心/妖股溢价（开盘/昨收）；环比为日度差值（pp）",
    )
    st.markdown(_yangjia_html(row, prev, stage), unsafe_allow_html=True)

    _section(f"{stage}趋势", f"近 {len(rows)} 个交易日 · 图表口径与桌面版一致（GitHub 情绪总表）")
    _render_overview_charts(rows, stage)


# ==================== 涨停 ====================

def _cap_span(cap):
    if _is_na(cap):
        return ""
    try:
        v = float(cap)
    except Exception:
        return ""
    if v <= 0:
        return ""
    cls = "m-cap-hl" if v > 300 else ""
    return f'<span class="{cls}">市值 {_num(v, 1)}亿</span>'


def _limit_overview_cards(ov):
    ov = ov or {}
    up, down = ov.get("up_count"), ov.get("down_count")
    cards = [
        _card(
            "收盘涨停", _num(up, 0, "只"),
            f"较昨日 {_num(ov.get('up_delta'), 0, signed=True)} 只",
            "up" if (not _is_na(up)) else "flat",
        ),
        _card(
            "收盘跌停", _num(down, 0, "只"),
            f"较昨日 {_num(ov.get('down_delta'), 0, signed=True)} 只",
            "down" if (not _is_na(down)) else "flat",
        ),
        _card(
            "最高板 / 连板", f'{_num(ov.get("max_board"), 0)}<span class="m-unit">板</span> / {_num(ov.get("multi_board"), 0)}',
            f"首板 {_num(ov.get('first_board'), 0)} 只 · 一字 {_num(ov.get('one_word'), 0)} 只",
        ),
        _card(
            "涨跌停比", _num(ov.get("ratio"), 2),
            f"昨日涨停 {_num(ov.get('up_prev'), 0)} · 跌停 {_num(ov.get('down_prev'), 0)}",
        ),
    ]

    ditian_names = ov.get("ditian_names") or []
    tiandi_names = ov.get("tiandi_names") or []
    ditian_sub = "最低=跌停 → 收盘=涨停"
    if ditian_names:
        shown = "、".join(ditian_names[:3]) + ("…" if len(ditian_names) > 3 else "")
        ditian_sub += f"<br>{_e(shown)}"
    tiandi_sub = "最高=涨停 → 收盘=跌停"
    if tiandi_names:
        shown = "、".join(tiandi_names[:3]) + ("…" if len(tiandi_names) > 3 else "")
        tiandi_sub += f"<br>{_e(shown)}"
    cards.extend([
        _card("地天板", _num(ov.get("ditian_count"), 0, "只"), ditian_sub, "up"),
        _card("天地板", _num(ov.get("tiandi_count"), 0, "只"), tiandi_sub, "down"),
    ])
    return cards


def _close_stock_cards(df):
    if df.empty:
        return '<div class="m-empty">没有符合条件的涨停股</div>'
    out = ['<div class="m-list">']
    for _, r in df.iterrows():
        name = re.sub(r"\s+", "", str(r.get("股票简称") or ""))
        code = str(r.get("股票代码") or "").replace("sh", "").replace("sz", "")
        board = _intval(r.get("连续涨停天数"))
        tag = "首板" if board <= 1 else f"{board}连板"
        if _is_na(r.get("连续涨停天数")):
            tag = "涨停"
        chg = pd.to_numeric(r.get("收盘涨幅"), errors="coerce")
        lock = pd.to_numeric(r.get("封单额(亿)"), errors="coerce")
        amount = pd.to_numeric(r.get("金额(亿)"), errors="coerce")
        cap = pd.to_numeric(r.get("市值(亿)"), errors="coerce")
        first_t = str(r.get("首次涨停时间") or "—")[:5]
        cap_html = _cap_span(cap)
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{_e(name)}</span><span class="m-code">{_e(code)}</span>'
            f'<span class="m-tag m-tag-red">{_e(tag)}</span>'
            + ('<span class="m-tag m-tag-red">地天板</span>' if _flag(r, "地天板") else '')
            + '</div>'
            f'<div class="m-lock">封单 {_num(lock, 2)}亿</div>'
            '</div>'
            '<div class="m-stock-mid">'
            f'<span class="up">{_pct(chg, 2, signed=True)}</span>'
            f'<span>成交 {_num(amount, 2)}亿</span>{cap_html}<span>首封 {_e(first_t)}</span>'
            '</div>'
            f'<div class="m-reason">{_e(r.get("涨停原因类别") or "—")}</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def _auction_cards(df):
    if df.empty:
        return '<div class="m-empty">暂无竞价涨停数据</div>'
    out = ['<div class="m-list">']
    for _, r in df.iterrows():
        name = re.sub(r"\s+", "", str(r.get("股票简称") or ""))
        code = str(r.get("股票代码") or "").replace("sh", "").replace("sz", "")
        board = pd.to_numeric(r.get("连续涨停天数"), errors="coerce")
        tag = "竞价涨停" if _is_na(board) or float(board) <= 1 else f"{_intval(board)}连板"
        chg = pd.to_numeric(r.get("竞价涨幅"), errors="coerce")
        lock = pd.to_numeric(r.get("封单额(亿)"), errors="coerce")
        amount = pd.to_numeric(r.get("金额(亿)"), errors="coerce")
        cap = pd.to_numeric(r.get("市值(亿)"), errors="coerce")
        cap_html = _cap_span(cap)
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{_e(name)}</span><span class="m-code">{_e(code)}</span>'
            f'<span class="m-tag m-tag-red">{_e(tag)}</span></div>'
            f'<div class="m-lock">封单 {_num(lock, 2)}亿</div>'
            '</div>'
            '<div class="m-stock-mid">'
            f'<span class="up">{_pct(chg, 2, signed=True)}</span>'
            f'<span>成交 {_num(amount, 2)}亿</span>{cap_html}'
            '</div>'
            f'<div class="m-reason">{_e(r.get("涨停原因类别") or "—")}</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def _down_cards(df):
    if df.empty:
        return '<div class="m-empty">暂无跌停数据</div>'
    out = ['<div class="m-list">']
    for _, r in df.iterrows():
        name = re.sub(r"\s+", "", str(r.get("股票简称") or ""))
        code = str(r.get("股票代码") or "").replace("sh", "").replace("sz", "")
        days = pd.to_numeric(r.get("连续跌停天数"), errors="coerce")
        tag = f"{_intval(days)}连跌停" if not _is_na(days) and float(days) >= 2 else "跌停"
        cap = pd.to_numeric(r.get("市值(亿)"), errors="coerce")
        cap_html = _cap_span(cap)
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{_e(name)}</span><span class="m-code">{_e(code)}</span>'
            f'<span class="m-tag m-tag-green">{_e(tag)}</span>'
            + ('<span class="m-tag m-tag-green">天地板</span>' if _flag(r, "天地板") else '')
            + '</div>'
            f'<div class="m-lock m-lock-down">封单 {_num(pd.to_numeric(r.get("封单额(亿)"), errors="coerce"), 2)}亿</div>'
            '</div>'
            '<div class="m-stock-mid">'
            f'<span class="down">{_pct(pd.to_numeric(r.get("收盘跌幅"), errors="coerce"), 2, signed=True)}</span>'
            f'{cap_html}'
            '</div>'
            f'<div class="m-reason">{_e(r.get("跌停原因类型") or "—")}</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def _sort_limit_df(df, sort_mode):
    if df is None or df.empty:
        return df
    d = df.copy()
    if "连板高度" in str(sort_mode) and "连续涨停天数" in d.columns:
        d["_board"] = pd.to_numeric(d["连续涨停天数"], errors="coerce").fillna(0)
        if "封单额(亿)" in d.columns:
            d["_tie"] = pd.to_numeric(d["封单额(亿)"], errors="coerce").fillna(0).abs()
        else:
            d["_tie"] = 0
        return d.sort_values(["_board", "_tie"], ascending=[False, False]).drop(columns=["_board", "_tie"])
    if "市值" in str(sort_mode) and "市值(亿)" in d.columns:
        d["_sort_key"] = pd.to_numeric(d["市值(亿)"], errors="coerce").fillna(-1)
    elif "封单额(亿)" in d.columns:
        d["_sort_key"] = pd.to_numeric(d["封单额(亿)"], errors="coerce").fillna(0).abs()
    else:
        return d
    return d.sort_values("_sort_key", ascending=False).drop(columns=["_sort_key"])


def _paged_stock_list(df, render_fn, sig, state_prefix, empty_text, batch=20):
    if df is None or df.empty:
        _empty(empty_text)
        return
    sig_key = f"{state_prefix}_sig"
    limit_key = f"{state_prefix}_limit"
    if st.session_state.get(sig_key) != sig:
        st.session_state[sig_key] = sig
        st.session_state[limit_key] = batch
    limit_n = int(st.session_state.get(limit_key, batch))
    shown = df.head(limit_n)
    st.markdown(render_fn(shown), unsafe_allow_html=True)
    remain = max(len(df) - len(shown), 0)
    if remain > 0:
        if st.button(f"显示更多（剩余 {remain} 只）", key=f"{state_prefix}_more", width="stretch"):
            st.session_state[limit_key] = limit_n + batch
            st.rerun()
    else:
        st.caption(f"已显示全部 {len(df)} 只")


def _limit_height_chart_html(rows):
    """原生 HTML/CSS 交互柱图：近60日最高连板，点击柱子看当日梯队（无缩放控件）。"""
    data_json = json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")
    tpl = r"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;color:#0f172a}
.hl-wrap{background:#fff;border:1px solid #e8edf5;border-radius:16px;padding:8px 8px 7px;box-shadow:0 2px 8px rgba(15,23,42,.04)}
.hl-head{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:10px;color:#94a3b8;padding:0 2px 4px}
.hl-head b{font-size:11px;color:#475569;font-weight:700}
.hl-scroll{overflow-x:auto;overflow-y:hidden;-webkit-overflow-scrolling:touch;padding:0 0 2px}
.hl-bars{display:flex;align-items:flex-end;gap:4px;height:118px;padding:2px 2px 0;min-width:max-content}
.hl-col{flex:0 0 14px;width:14px;height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;cursor:pointer;position:relative;border-radius:5px 5px 0 0}
.hl-num{font-size:9px;line-height:11px;color:#64748b;margin-bottom:1px;font-weight:600}
.hl-bar{width:10px;border-radius:4px 4px 0 0;background:#fca5a5;min-height:4px;transition:background .15s}
.hl-col.mid .hl-bar{background:#f87171}
.hl-col.hot .hl-bar{background:#ef4444}
.hl-col.sel .hl-num{color:#b91c1c;font-weight:800}
.hl-col.sel .hl-bar{background:#b91c1c;box-shadow:0 0 0 2px rgba(185,28,28,.15)}
.hl-col .hl-tick{font-size:8px;color:#94a3b8;height:10px;line-height:10px;white-space:nowrap;visibility:hidden}
.hl-col.show-tick .hl-tick{visibility:visible}
.hl-detail{margin-top:6px;background:#f8fafc;border-radius:10px;padding:7px 9px}
.hl-d-top{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.hl-d-date{font-size:11px;font-weight:800;color:#334155}
.hl-d-board{font-size:11px;color:#b91c1c;font-weight:800;white-space:nowrap}
.hl-d-mid{display:flex;flex-wrap:wrap;gap:3px 9px;font-size:10px;color:#64748b;margin-top:3px}
.hl-d-bot{font-size:10px;color:#475569;margin-top:4px;line-height:1.45;word-break:break-word}
.hl-d-bot b{color:#0f172a}
.hl-top-title{font-size:10px;font-weight:700;color:#475569;margin-bottom:2px}
.hl-top-item{font-size:10px;color:#475569;line-height:1.5;padding:3px 0;border-bottom:1px dashed #e2e8f0;word-break:break-word}
.hl-top-item:last-child{border-bottom:none}
.hl-top-item b{color:#0f172a}
.hl-top-item .hl-st{color:#b91c1c;font-weight:700}
</style></head>
<body><div class="hl-wrap">
  <div class="hl-head"><b>近60日最高连板高度</b><span>点击柱子看当日梯队 · 左右滑动</span></div>
  <div class="hl-scroll" id="hl-scroll"><div class="hl-bars" id="hl-bars"></div></div>
  <div class="hl-detail" id="hl-detail"></div>
</div>
<script>
const DATA = __DATA__;
const barsEl = document.getElementById('hl-bars');
const detailEl = document.getElementById('hl-detail');
const scrollEl = document.getElementById('hl-scroll');
const maxV = Math.max.apply(null, DATA.map(d => d.max_board).concat([1]));
const SHOW_TICKS = 6;
DATA.forEach((d, i) => {
  const col = document.createElement('div');
  let cls = 'hl-col';
  if (d.max_board >= 5) cls += ' hot';
  else if (d.max_board >= 3) cls += ' mid';
  if (i % Math.max(1, Math.ceil(DATA.length / SHOW_TICKS)) === 0 || i === DATA.length - 1) cls += ' show-tick';
  col.className = cls;
  col.title = d.date + ' · 最高' + d.max_board + '板 · 涨停' + d.total + '只';
  const h = Math.max(6, Math.round(92 * d.max_board / maxV));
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
    '<div class="hl-d-bot"><div class="hl-top-title">最高 ' + d.max_board + ' 板身位（共 ' + tops.length + ' 只）</div>' + topHtml + '</div>';
}
if (DATA.length) {
  selectBar(DATA.length - 1);
  requestAnimationFrame(() => { try { scrollEl.scrollLeft = scrollEl.scrollWidth; } catch(e) {} });
}
</script></body></html>"""
    return tpl.replace("__DATA__", data_json)


def _render_limit_height(research):
    rows = research.get("height") or []
    if not rows:
        return
    _section("连板高度趋势", "近60个交易日 · 最高连板高度 · 点击柱子看当日梯队")
    st.iframe(_limit_height_chart_html(rows))


def _render_limit_reason(research, date_str):
    struct = research.get("reason_struct") or {}
    if not struct:
        _section("涨停原因结构", "当日涨停原因拆分标签")
        _empty("暂无当日涨停原因数据")
        return
    _section("涨停原因结构", f"当日涨停 {struct.get('total', 0)} 只 · 原因按 + 拆标签去重")
    cards = [
        _card(
            "原因集中度 CR3", _pct(struct.get("cr3", 0) * 100, 1),
            f"CR1 {_pct(struct.get('cr1', 0) * 100, 1)} · 前3标签覆盖股数/涨停股",
        ),
        _card(
            "原因标签数", _num(struct.get("n_tags", 0), 0, "个"),
            "当日涨停原因拆分去重",
        ),
        _card(
            "30日新标签", _num(struct.get("new_count", 0), 0, "个"),
            "前30个交易日未出现",
        ),
        _card(
            "主线标签", _e(struct.get("main_tag") or "—"),
            f"{_num(struct.get('main_count', 0), 0, '只')} · 覆盖 {_pct(struct.get('main_share', 0) * 100, 1)}",
        ),
    ]
    _grid(cards)
    tags = struct.get("tags") or []
    if tags:
        cls_map = {"新": "m-chip-red", "持续": "m-chip-muted", "收缩": "m-chip-green", "间歇": ""}

        def chips_html(items):
            out = []
            for t in items:
                css = cls_map.get(t.get("status"), "m-chip-muted")
                status = t.get("status") if t.get("status") not in ("", "—", None) else ""
                suffix = f" · {status}" if status else ""
                out.append(
                    f'<span class="m-chip {css}">{_e(t.get("tag"))} '
                    f'<b>{_intval(t.get("count"))}只</b>{_e(suffix)}</span>'
                )
            return '<div class="m-chips">' + ''.join(out) + '</div>'

        st.markdown(chips_html(tags[:8]), unsafe_allow_html=True)
        if len(tags) > 8:
            with st.expander(f"全部原因标签（{len(tags)} 个）"):
                st.markdown(chips_html(tags[8:]), unsafe_allow_html=True)
        st.markdown(
            '<div class="m-note"><b>标签状态说明：</b>新=前30个交易日首次出现；'
            '持续=前30日出现≥3日且今日家数≥前5日均值60%；'
            '收缩=前30日出现≥3日且今日家数<前5日均值60%；间歇=前30日仅出现1-2日。</div>',
            unsafe_allow_html=True,
        )

    win_label = st.segmented_control(
        "扩散窗口", ["5日", "10日", "20日"], default="5日",
        key="mob_zt_diff_win", label_visibility="collapsed",
    ) or "5日"
    win = win_label.replace("日", "")
    rows = (research.get("diffusion") or {}).get(win) or []
    _section("原因扩散榜", f"当日家数 vs 前{win}个交易日均值 · Top8")
    if not rows:
        _empty("暂无原因扩散统计（需要历史涨停表）")
        return

    max_cnt = max([_intval(x.get("count")) for x in rows] or [1])

    def diff_row_html(r):
        cnt = _intval(r.get("count"))
        width = max(4, int(cnt / max_cnt * 100)) if max_cnt else 0
        delta = r.get("delta")
        delta_txt = "新出现" if delta is None else f"{delta:+.0f}%"
        stage = str(r.get("stage") or "")
        stage_cls = "m-tag-red" if stage in ("扩散", "新") else ("m-tag-green" if stage == "收缩" else "")
        first = r.get("first_ratio")
        first_txt = f"{first * 100:.0f}%" if first is not None else "—"
        return (
            '<div class="m-bar-row">'
            '<div class="m-bar-label">'
            f'<span>{_e(r.get("tag"))} <span class="m-tag {stage_cls}">{_e(stage)}</span></span>'
            f'<span class="m-bar-num">{cnt}只 · {_e(delta_txt)}</span>'
            '</div>'
            f'<div class="m-bar-track"><div class="m-bar-fill" style="width:{width}%;background:linear-gradient(90deg,#fca5a5,#dc2626)"></div></div>'
            f'<div class="m-bar-sub">前{win}日均值 {_num(r.get("avg"), 1)}只 · 首板占比 {_e(first_txt)} · 最高 {_intval(r.get("max_board"))} 板</div>'
            '</div>'
        )

    st.markdown('<div class="m-bars">' + ''.join(diff_row_html(r) for r in rows[:8]) + '</div>',
                unsafe_allow_html=True)
    st.caption(f"扩散=今日家数≥前{win}日均值1.5倍且至少2只；收缩=低于前{win}日均值60%；其余平稳；无历史均值为新出现")
    if len(rows) > 8:
        with st.expander(f"查看全部原因扩散（{len(rows)} 个）"):
            st.markdown('<div class="m-bars">' + ''.join(diff_row_html(r) for r in rows[8:]) + '</div>',
                        unsafe_allow_html=True)


def _render_limit_market(research, date_str):
    mkt = research.get("market") or {}
    rows = mkt.get("rows") or []
    if not rows:
        return
    _section("分市场结构", "按代码划分 · 今日涨停数与近5日占比变化")
    head = (
        '<div class="m-mkt-row m-mkt-head">'
        '<span>市场</span><span>涨停</span><span>最高</span><span>首板</span>'
        '<span>今日占比 / 5日Δ</span></div>'
    )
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
            '<div class="m-mkt-row">'
            f'<span class="m-mkt-name">{_e(r.get("market"))}</span>'
            f'<span>{_intval(r.get("count"))}</span>'
            f'<span>{_intval(r.get("max_board"))}板</span>'
            f'<span>{_e(first_txt)}</span>'
            f'<span class="m-mkt-share"><b>{_num(r.get("today_share"), 1)}%</b>'
            f'<i class="{d_cls}">{_e(d_txt)}</i></span>'
            '</div>'
        )
    st.markdown('<div class="m-info-card">' + head + ''.join(body) + '</div>', unsafe_allow_html=True)
    if mkt.get("stage_note"):
        st.caption(mkt.get("stage_note"))
    trend = mkt.get("trend") or []
    if not trend:
        return
    colors = {"主板": "#60a5fa", "创业板": "#f97316", "科创板": "#a78bfa", "北交所": "#2dd4bf"}
    legend = ''.join(
        f'<span><i class="m-mkt-dot" style="background:{colors[m]}"></i>{m}</span>'
        for m in ("主板", "创业板", "科创板", "北交所")
    )
    cols = []
    n = len(trend)
    for i, d in enumerate(trend):
        shares = d.get("shares") or {}
        counts = d.get("counts") or {}
        segs = ''.join(
            f'<span class="m-share-seg" style="height:{max(0.0, float(shares.get(m, 0))):.1f}%;background:{colors[m]}"></span>'
            for m in ("主板", "创业板", "科创板", "北交所")
        )
        tip = f"{d.get('date')} 涨停{d.get('total', 0)}只 · " + " / ".join(
            f"{m}{(_intval(counts.get(m)))}只" for m in ("主板", "创业板", "科创板", "北交所")
        )
        label = str(d.get("date") or "")[5:] if (i % 5 == 0 or i == n - 1) else ""
        cols.append(
            f'<div class="m-share-col" title="{_e(tip)}">'
            f'<div class="m-share-stack">{segs}</div>'
            f'<div class="m-share-date">{_e(label)}</div></div>'
        )
    st.markdown(
        '<div class="m-sub-label">近20日市场占比</div>'
        f'<div class="m-share-legend">{legend}</div>'
        '<div class="m-share-chart">' + ''.join(cols) + '</div>',
        unsafe_allow_html=True,
    )


def _gene_stock_cards(df):
    if df is None or df.empty:
        return '<div class="m-empty">暂无涨停记录</div>'
    out = ['<div class="m-list">']
    for _, r in df.iterrows():
        name = re.sub(r"\s+", "", str(r.get("股票简称") or ""))
        code = str(r.get("股票代码") or "")
        latest = str(r.get("涨停日期") or "")[:10]
        short = _short_date(latest) if latest else "—"
        all_cnt = _intval(r.get("全部次数"))
        n60 = _intval(r.get("近60日次数"))
        maxb = _intval(r.get("最高板"))
        reason = str(r.get("涨停原因") or "—")
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{_e(name)}</span><span class="m-code">{_e(code)}</span></div>'
            f'<div class="m-lock">全部 {all_cnt} 次</div>'
            '</div>'
            '<div class="m-stock-mid">'
            f'<span>近60日 {n60} 次</span><span>最高 {maxb} 板</span><span>最近涨停 {_e(latest)}</span>'
            '</div>'
            f'<div class="m-reason m-reason-muted"><span class="m-tag m-tag-amber">最近涨停 {_e(short)}</span> {_e(reason)}</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def _gene_reason_cards(df):
    if df is None or df.empty:
        return '<div class="m-empty">该原因暂无关联股票</div>'
    out = ['<div class="m-list">']
    for _, r in df.iterrows():
        name = re.sub(r"\s+", "", str(r.get("股票简称") or ""))
        code = str(r.get("股票代码") or "")
        latest = str(r.get("最近涨停日") or "")[:10]
        short = _short_date(latest) if latest else "—"
        cnt = _intval(r.get("该原因次数"))
        n60 = _intval(r.get("近60日次数"))
        board = _intval(r.get("最近板数"))
        reason = str(r.get("最近原因") or "—")
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{_e(name)}</span><span class="m-code">{_e(code)}</span></div>'
            f'<div class="m-lock">该原因 {cnt} 次</div>'
            '</div>'
            '<div class="m-stock-mid">'
            f'<span>近60日 {n60} 次</span><span>最近涨停 {_e(latest)}</span><span>当日 {board} 板</span>'
            '</div>'
            f'<div class="m-reason m-reason-muted"><span class="m-tag m-tag-amber">最近涨停 {_e(short)}</span> {_e(reason)}</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def _render_limit_gene(research, date_str):
    mode = st.segmented_control(
        "涨停基因视角", ["按个股", "按原因"], default="按个股",
        key="mob_zt_gene_mode", label_visibility="collapsed",
    ) or "按个股"
    if mode == "按个股":
        gene = research.get("gene_stocks")
        if gene is None or gene.empty:
            _empty("暂无历史涨停数据")
            return
        sort_mode = st.segmented_control(
            "个股排序", ["涨停次数", "近60日", "最新涨停"], default="涨停次数",
            key="mob_zt_gene_sort", label_visibility="collapsed",
        ) or "涨停次数"
        d = gene.copy()
        if sort_mode == "涨停次数":
            d = d.sort_values(["全部次数", "近60日次数", "涨停日期"], ascending=[False, False, False])
        elif sort_mode == "近60日":
            d = d.sort_values(["近60日次数", "全部次数", "涨停日期"], ascending=[False, False, False])
        else:
            d = d.sort_values(["涨停日期", "全部次数"], ascending=[False, False])
        st.caption(f"共 {len(d)} 只曾涨停股 · 排序：{sort_mode}↓ · 点击卡片看最近原因")
        _paged_stock_list(
            d, _gene_stock_cards, f"{date_str}|gene_stock|{sort_mode}",
            "mob_zt_gene_stock", "暂无历史涨停数据", batch=15,
        )
    else:
        summary = research.get("reason_summary")
        tag_long = research.get("tag_long")
        if summary is None or summary.empty:
            _empty("暂无历史涨停原因数据")
            return
        st.markdown('<div class="m-sub-label">原因列表排序</div>', unsafe_allow_html=True)
        reason_sort = st.segmented_control(
            "原因列表排序", ["累计次数", "最新出现"], default="累计次数",
            key="mob_zt_reason_sort_v2", label_visibility="collapsed",
        ) or "累计次数"
        pool = summary.sort_values(["涨停次数", "最近日期"], ascending=[False, False]).head(100).copy()
        if reason_sort == "最新出现":
            d = pool.sort_values(["最近日期", "涨停次数"], ascending=[False, False])
        else:
            d = pool.sort_values(["涨停次数", "最近日期"], ascending=[False, False])
        options = d["标签"].astype(str).tolist()
        today_rank = summary[summary["今日家数"] > 0].sort_values(
            ["今日家数", "涨停次数"], ascending=[False, False]
        ) if "今日家数" in summary.columns else pd.DataFrame()
        default_tag = str(today_rank.iloc[0]["标签"]) if not today_rank.empty else ""
        if default_tag not in options:
            default_tag = options[0] if options else ""
        default_idx = options.index(default_tag) if default_tag in options else 0
        st.caption(f"原因候选：历史涨停次数前 {len(options)} 个常见标签（一次性长尾已过滤）")
        sel = st.selectbox(
            "选择原因标签", options, index=default_idx, key=f"mob_zt_reason_select_v2_{date_str}",
            label_visibility="collapsed",
        )
        row = d[d["标签"].astype(str) == str(sel)].iloc[0]
        st.caption(
            f"「{sel}」历史涨停 {_intval(row.get('涨停次数'))} 次 · 涉及 {_intval(row.get('股票数'))} 只 · "
            f"今日 {_intval(row.get('今日家数'))} 只 · 最近 {row.get('最近日期') or '—'}"
        )
        dates = research.get("dates") or []
        trend_dates = dates[-20:] if dates else []
        sub = (tag_long[tag_long["标签"].astype(str) == str(sel)]
               if tag_long is not None and not tag_long.empty else pd.DataFrame())
        day_counts = sub.groupby("涨停日期")["股票代码"].nunique().to_dict() if not sub.empty else {}
        vals = [_intval(day_counts.get(x)) for x in trend_dates]
        if trend_dates:
            maxv = max(vals) if vals else 0
            bars = []
            for d0, v in zip(trend_dates, vals):
                hgt = (4 + int(34 * v / maxv)) if maxv else 3
                today_cls = " today" if d0 == date_str else ""
                bars.append(
                    f'<div class="m-trend-col{today_cls}" title="{_e(d0)} · {v}只">'
                    f'<div class="m-trend-val">{v if v else ""}</div>'
                    f'<div class="m-trend-fill" style="height:{hgt}px"></div></div>'
                )
            st.markdown('<div class="m-sub-label">近20日该原因涨停家数</div>'
                        '<div class="m-trend-bars">' + ''.join(bars) + '</div>',
                        unsafe_allow_html=True)
            st.caption(f"{trend_dates[0]} ~ {trend_dates[-1]} · 单日最高 {maxv} 只")
        from modules.limit_research import build_reason_stocks
        assoc = build_reason_stocks(tag_long, str(sel), h_dates=dates)
        if assoc is None or assoc.empty:
            _empty("该原因暂无关联股票")
            return
        st.markdown('<div class="m-sub-label">关联个股排序</div>', unsafe_allow_html=True)
        stock_sort = st.segmented_control(
            "关联个股排序", ["该原因次数", "最新涨停"], default="该原因次数",
            key="mob_zt_reason_stock_sort", label_visibility="collapsed",
        ) or "该原因次数"
        if stock_sort == "最新涨停":
            assoc = assoc.sort_values(["最近涨停日", "该原因次数"], ascending=[False, False])
        else:
            assoc = assoc.sort_values(["该原因次数", "最近涨停日"], ascending=[False, False])
        st.caption(f"关联 {len(assoc)} 只 · 按{stock_sort}↓")
        _paged_stock_list(
            assoc, _gene_reason_cards, f"{date_str}|gene_reason|{sel}|{stock_sort}",
            "mob_zt_gene_reason", "该原因暂无关联股票", batch=15,
        )


def render_limit(date_str):
    exclude_st = st.toggle("去除 ST / *ST", value=False, key="mob_zt_ex_st")
    with st.spinner("正在加载涨停数据（HF 按需拉取）..."):
        data = load_limit(date_str, exclude_st)
    if data.get("hint"):
        _empty(data["hint"])
        return
    if data.get("stage_hint"):
        st.info(data["stage_hint"])
    close_df = data.get("close")
    if close_df is None:
        close_df = pd.DataFrame()
    auction_df = data.get("auction")
    if auction_df is None:
        auction_df = pd.DataFrame()
    down_df = data.get("close_down")
    if down_df is None:
        down_df = pd.DataFrame()

    with st.spinner("正在整理涨停历史研究数据..."):
        research = load_limit_research(date_str, exclude_st)
    st.caption("数据源：HuggingFace raw · 收盘/竞价行情与涨跌停 + metadata 涨停原因历史")
    hist_status = str(research.get("history_status") or "")
    if hist_status and not hist_status.startswith("ok"):
        st.caption(f"历史涨停原因表：{hist_status}（仅展示当日可用统计）")

    _grid(_limit_overview_cards(data.get("overview")))
    _render_limit_height(research)
    _render_limit_reason(research, date_str)
    _render_limit_market(research, date_str)

    tab = st.segmented_control(
        "明细类型", ["涨停明细", "竞价涨停", "跌停明细", "涨停基因"], default="涨停明细",
        key="mob_zt_tab", label_visibility="collapsed",
    ) or "涨停明细"

    if tab == "涨停明细":
        _section("涨停明细", f"共 {len(close_df)} 只 · 3板+按连板高度，其余默认按市值")
        flt = st.segmented_control(
            "涨停筛选", ["全部", "首板", "2板", "3板+"], default="3板+",
            key="mob_zt_filter", label_visibility="collapsed",
        ) or "3板+"
        default_sort = "按连板高度" if flt == "3板+" else "按市值"
        sort_key_suffix = {"全部": "all", "首板": "first", "2板": "2b", "3板+": "3plus"}.get(flt, "other")
        sort_mode = st.segmented_control(
            "涨停排序", ["按连板高度", "按封单额", "按市值"], default=default_sort,
            key=f"mob_zt_sort_{sort_key_suffix}", label_visibility="collapsed",
        ) or default_sort
        query = st.text_input(
            "搜索涨停股", placeholder="搜索名称 / 代码", key="mob_zt_search",
            label_visibility="collapsed",
        )

        view = close_df.copy()
        if not view.empty and "连续涨停天数" in view.columns:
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
        view = _sort_limit_df(view, sort_mode)
        if not view.empty:
            sort_desc = "按连板高度↓（同高度按封单额）" if "连板高度" in sort_mode else f"{sort_mode}↓"
            st.caption(f"当前筛选：{flt} · {len(view)} 只 · 排序：{sort_desc}")
        _paged_stock_list(
            view, _close_stock_cards, f"{date_str}|limit|{flt}|{sort_mode}|{q}",
            "mob_zt", "当前筛选下没有符合条件的涨停股", batch=20,
        )

    elif tab == "竞价涨停":
        _section("竞价涨停", f"共 {len(auction_df)} 只 · 按封单额或市值排序")
        if auction_df.empty:
            _empty("暂无竞价涨停数据")
        else:
            sort_mode = st.segmented_control(
                "竞价涨停排序", ["按封单额", "按市值"], default="按封单额",
                key="mob_zt_auc_sort", label_visibility="collapsed",
            ) or "按封单额"
            view = _sort_limit_df(auction_df, sort_mode)
            st.caption(f"共 {len(view)} 只 · 排序：{sort_mode}↓")
            _paged_stock_list(
                view, _auction_cards, f"{date_str}|auction|{sort_mode}",
                "mob_zt_auc", "暂无竞价涨停数据", batch=20,
            )

    elif tab == "跌停明细":
        _section("跌停明细", f"共 {len(down_df)} 只 · 默认按市值排序")
        if down_df.empty:
            _empty("暂无跌停数据")
        else:
            sort_mode = st.segmented_control(
                "跌停排序", ["按封单额", "按市值"], default="按市值",
                key="mob_zt_down_sort", label_visibility="collapsed",
            ) or "按市值"
            view = _sort_limit_df(down_df, sort_mode)
            sort_desc = "按封单额绝对值↓" if "封单额" in sort_mode else f"{sort_mode}↓"
            st.caption(f"共 {len(view)} 只 · 排序：{sort_desc}")
            _paged_stock_list(
                view, _down_cards, f"{date_str}|down|{sort_mode}",
                "mob_zt_down", "暂无跌停数据", batch=20,
            )

    else:
        _section("涨停基因", "历史涨停原因总表 · 按个股或按原因统计")
        _render_limit_gene(research, date_str)


# ==================== 题材 ====================

def _resolve_theme_date(date_str):
    try:
        avail = load_theme_dates()
        has = {x["date"] for x in avail if x.get("has_limit")}
        if date_str in has:
            return date_str, False
        prior = [d for d in sorted(has) if d <= date_str]
        eff = prior[-1] if prior else (max(has) if has else date_str)
        return eff, eff != date_str
    except Exception:
        return date_str, False


def _today_info(s):
    stocks = s.get("today_stocks") or []
    two_plus = sum(1 for x in stocks if _intval(x.get("lbc")) >= 2)
    max_board = _intval(s.get("today_max_board"))
    if max_board <= 0:
        max_board = max([_intval(x.get("lbc")) for x in stocks] or [0])
    return int(s.get("today") or 0), float(s.get("today_share") or 0), two_plus, max_board


def _today_top_subs(resp, top_n=5):
    subs = resp.get("subs") or []
    items = [s for s in subs if _intval(s.get("today")) > 0]
    items.sort(key=lambda x: (-_intval(x.get("today")), -float(x.get("today_share") or 0), str(x.get("sub") or "")))
    return items[:top_n]


def _mainline_banner(resp):
    meta = resp.get("meta") or {}
    mainline = meta.get("mainline") or []
    window = meta.get("window")
    if mainline:
        names = "、".join(mainline)
        return (
            '<div class="m-banner m-banner-red"><b>窗口主线：</b>'
            f'{_e(names)}<div class="m-banner-note">当前 {window} 日窗口四条件同时成立：厚度居首 · 窗口全勤 · '
            f'梯队成立 · 当日占比 ≥ {_num(meta.get("share_threshold"), 0)}%；'
            '当日强弱可对照下方「当日强势题材」</div></div>'
        )
    tops = _today_top_subs(resp, top_n=1)
    extra = ""
    if tops:
        t = tops[0]
        today, share, two_plus, max_board = _today_info(t)
        extra = (f'；当日最强：{_e(t.get("sub"))}（今日 {today} 只 · 占涨停 {_pct(share, 1)} · '
                 f'今日最高 {max_board} 板）')
    return (
        f'<div class="m-banner m-banner-yellow"><b>当前 {window} 日窗口无同时满足四条件的主线</b>'
        f'<div class="m-banner-note">四条件：厚度居首 · 窗口全勤 · 梯队成立 · 当日占比 ≥ 20%'
        f'{extra}。窗口越长越偏历史累计，当日强弱看下方「当日强势题材」。</div></div>'
    )


def _daily_strip_html(days, dates, max_days=5):
    if not days or not dates:
        return ""
    n = min(len(days), len(dates), max_days)
    vals = [max(int(v or 0), 0) for v in days[-n:]]
    dts = [str(d)[:10] for d in dates[-n:]]
    mx = max(vals + [1]) or 1
    cols = []
    for i, (d, v) in enumerate(zip(dts, vals)):
        h = 2 if v <= 0 else max(6, int(round(v / mx * 24)))
        today_cls = " today" if i == len(vals) - 1 else ""
        cols.append(
            f'<div class="m-day-col{today_cls}">'
            f'<div class="m-day-count">{v}</div>'
            '<div class="m-day-track">'
            f'<div class="m-day-fill" style="height:{h}px"></div>'
            '</div>'
            f'<div class="m-day-date">{_e(str(d)[5:])}</div>'
            '</div>'
        )
    return '<div class="m-day-bars">' + "".join(cols) + '</div>'


def _today_strength_cards(resp, top_n=5):
    items = _today_top_subs(resp, top_n=top_n)
    if not items:
        return '<div class="m-empty">当日暂无涨停题材数据</div>'
    meta = resp.get("meta") or {}
    dates = meta.get("window_dates") or []
    out = ['<div class="m-list">']
    for idx, s in enumerate(items):
        today, share, two_plus, max_board = _today_info(s)
        stocks = s.get("today_stocks") or []
        today_txt = "、".join(
            f'{x.get("name")}{"(" + str(_intval(x.get("lbc"))) + "板)" if _intval(x.get("lbc")) >= 2 else ""}'
            for x in stocks[:4]
        ) or "—"
        rank_tag = ('<span class="m-tag m-tag-red">今日第1</span>' if idx == 0
                    else f'<span class="m-tag">今日第{idx + 1}</span>')
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{_e(s.get("sub"))}</span>{rank_tag}</div>'
            f'<div class="m-lock">{today} 只 · {_pct(share, 1)}</div>'
            '</div>'
            '<div class="m-stock-mid">'
            f'<span>大类 {_e(s.get("big"))}</span>'
            f'<span>今日2板+ {two_plus} 只</span>'
            f'<span>今日最高 {max_board} 板</span>'
            f'<span>窗口第 {_intval(s.get("thickness_rank"))}（{_intval(s.get("total"))}例）</span>'
            '</div>'
            + _daily_strip_html(s.get("days") or [], dates, max_days=5)
            + f'<div class="m-reason" style="margin-top:6px">今日代表：{_e(today_txt)}</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def _big_bars_html(bigs):
    if not bigs:
        return '<div class="m-empty">暂无大类汇总</div>'
    mx = max([float(b.get("count") or 0) for b in bigs] or [1]) or 1
    out = ['<div class="m-bars">']
    for b in bigs:
        cnt = float(b.get("count") or 0)
        width = max(4.0, cnt / mx * 100)
        out.append(
            '<div class="m-bar-row">'
            f'<div class="m-bar-label"><span>{_e(b.get("big"))}</span>'
            f'<span class="m-bar-num">{int(cnt)} 例 · {_pct(b.get("share"), 1)}</span></div>'
            f'<div class="m-bar-track"><div class="m-bar-fill" style="width:{width:.1f}%"></div></div>'
            f'<div class="m-bar-sub">今日 {int(b.get("today") or 0)} 只 · 2板+ {int(b.get("two_plus") or 0)} · '
            f'最高 {int(b.get("max_board") or 0)} 板 · 活跃 {int(b.get("active_days") or 0)} 日</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def _chips_html(items, prefix="", suffix="", cls=""):
    if not items:
        return '<div class="m-empty">暂无数据</div>'
    out = ['<div class="m-chips">']
    for item in items:
        out.append(
            f'<span class="m-chip {cls}">{_e(item.get("term") or item.get("label") or "")}'
            f'{prefix}{_e(item.get("count", ""))}{suffix}</span>'
        )
    out.append("</div>")
    return "".join(out)


def _subs_cards_html(subs, dates=None, window_days=None):
    if not subs:
        return '<div class="m-empty">暂无小类数据</div>'
    dates = dates or []
    window_days = int(window_days or len(dates) or 0)
    top_total = max([_intval(x.get("total")) for x in subs] or [0])
    out = ['<div class="m-list">']
    for s in subs:
        cond = s.get("conditions") or {}
        today, share, today_two, today_max = _today_info(s)
        rank = _intval(s.get("thickness_rank"))
        total = _intval(s.get("total"))
        active = _intval(s.get("active_days"))
        two_plus = _intval(s.get("two_plus"))
        max_board = _intval(s.get("max_board"))
        thickness_txt = f"第{rank}名（{total}例）" if rank == 1 else f"第{rank}名（{total}例，第1 {top_total}例）"
        cond_items = [
            ("厚度", cond.get("thickness"), thickness_txt),
            ("活跃", cond.get("activity"), f"{active}/{window_days}日"),
            ("高度", cond.get("height"), f"窗口最高{max_board}板/2板+{two_plus}"),
            ("占比", cond.get("share"), f"{_pct(share, 1)}（阈值20%）"),
        ]
        checks = "".join(
            f'<span class="m-cond-box {"ok" if ok else "no"}">'
            f'{"✓" if ok else "✗"} {_e(lbl)} {_e(val)}</span>'
            for lbl, ok, val in cond_items
        )
        today_stocks = s.get("today_stocks") or []
        today_txt = "、".join(
            f'{x.get("name")}{"(" + str(_intval(x.get("lbc"))) + "板)" if _intval(x.get("lbc")) >= 2 else ""}'
            for x in today_stocks[:10]
        ) or "—"
        leaders = s.get("leaders") or []
        leader_txt = "、".join(
            f'{x.get("name")}({_intval(x.get("lbc"))}板,{str(x.get("date"))[5:]})' for x in leaders[:4]
        ) or "—"
        main_tag = '<span class="m-tag m-tag-red">窗口主线</span>' if s.get("mainline") else ""
        pass_tag = f'<span class="m-tag">满足 {_intval(s.get("pass_count"))}/4</span>'
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{_e(s.get("sub"))}</span>{main_tag}{pass_tag}</div>'
            f'<div class="m-lock">{total} 例</div>'
            '</div>'
            '<div class="m-stock-mid">'
            f'<span>大类 {_e(s.get("big"))}</span>'
            f'<span>今日 {today} 只（{_pct(share, 1)}）</span>'
            f'<span>今日2板+ {today_two}</span>'
            f'<span>今日最高 {today_max} 板</span>'
            '</div>'
            f'<div class="m-cond-grid">{checks}</div>'
            + _daily_strip_html(s.get("days") or [], dates, max_days=5)
            + f'<div class="m-reason" style="margin-top:6px">今日：{_e(today_txt)}</div>'
            f'<div class="m-reason m-reason-muted">连板代表：{_e(leader_txt)}</div>'
            '</div>'
        )
    out.append("</div>")
    return "".join(out)


def _unclassified_html(uncl):
    terms = uncl.get("terms") or []
    if not terms:
        return '<div class="m-empty">窗口内无未归类涨停原因</div>'
    cands = uncl.get("candidates") or []
    out = []
    if cands:
        names = "、".join(
            f'{_e(x.get("term"))}（今日{_intval(x.get("today"))}只 / 窗口{_intval(x.get("window"))}例）'
            for x in cands[:5]
        )
        out.append(
            '<div class="m-banner m-banner-yellow"><b>候选新题材：</b>'
            f'{names}'
            '<div class="m-banner-note">仅提示，不进大类与主线；确认后补代码 SUBS 规则。</div></div>'
        )
    else:
        out.append(
            '<div class="m-reason m-reason-muted">当前窗口暂无候选新题材；多为单票个别原因或尚未覆盖的新词。</div>'
        )
    out.append('<div class="m-card">')
    for t in terms[:12]:
        tag = '<span class="m-tag m-tag-red">候选</span>' if t.get("candidate") else ""
        out.append(
            '<div class="m-kv">'
            f'<span class="m-kv-label">{_e(t.get("term"))} {tag}</span>'
            f'<span class="m-kv-right"><b>今日 {_intval(t.get("today"))} 只</b>'
            f'<span class="m-kv-delta">窗口 {_intval(t.get("window"))} 例 · 活跃 {_intval(t.get("days"))} 日</span></span>'
            '</div>'
        )
        stocks = t.get("today_stocks") or []
        if t.get("candidate") and stocks:
            out.append(
                f'<div class="m-reason m-reason-muted" style="margin:0 0 4px">'
                f'今日：{_e("、".join(stocks))}</div>'
            )
    out.append('</div>')
    return "".join(out)


def render_theme(date_str):
    eff, fallback = _resolve_theme_date(date_str)
    if fallback:
        st.warning(f"{date_str} 无收盘涨跌停数据，已自动使用最近有数据交易日 {eff}")

    window_label = st.segmented_control(
        "回看窗口", ["5日", "10日", "15日", "20日"], default="10日",
        key="mob_theme_window", label_visibility="collapsed",
    ) or "10日"
    try:
        window = int(window_label.replace("日", ""))
    except Exception:
        window = 10

    with st.spinner("正在计算题材结构（HF 按需拉取）..."):
        resp, wf = load_theme(eff, window)
    if not resp or resp.get("hint"):
        _empty((resp or {}).get("hint") or "暂无题材结构数据")
        return

    meta = resp.get("meta") or {}
    dates = meta.get("window_dates") or []
    st.markdown(_mainline_banner(resp), unsafe_allow_html=True)
    st.caption(
        f"数据源：HuggingFace raw · 窗口内收盘涨跌停 ｜ 统计日期 {meta.get('as_of')} · "
        f"窗口 {window} 个交易日 · 涨停例次 {meta.get('total_limit_rows')} · "
        f"去重个股 {meta.get('dedup_stocks')} · 归类覆盖率 {meta.get('coverage')}%"
    )

    _section("当日强势题材", f"{meta.get('as_of')} · 按今日涨停家数排序 · 占全场涨停比例 · 近5日走势")
    st.markdown(_today_strength_cards(resp, top_n=5), unsafe_allow_html=True)

    _section("大类汇总", f"窗口 {window} 日 · 主大类按涨停例次排序")
    st.markdown(_big_bars_html(resp.get("bigs") or []), unsafe_allow_html=True)
    cross = resp.get("cross_bigs") or []
    if cross:
        st.caption("横切标签（仅作温度读数，不参与主线判定）")
        st.markdown(_chips_html(cross, prefix=" ", suffix=" 例", cls="m-chip-muted"), unsafe_allow_html=True)

    _section("当日涨跌停词频", f"{meta.get('as_of')} · 原始词条拆分、同票同词去重")
    up_terms = (wf or {}).get("up_terms") or []
    down_terms = (wf or {}).get("down_terms") or []
    st.markdown(
        '<div class="m-sub-label">涨停原因 Top12</div>'
        + _chips_html([{"term": t.get("term"), "count": t.get("count")} for t in up_terms[:12]],
                      prefix=" ", suffix=" 只", cls="m-chip-red"),
        unsafe_allow_html=True,
    )
    with st.expander(f"跌停原因 Top8 · 当日跌停 {(wf or {}).get('down_total', 0)} 只"):
        st.markdown(
            _chips_html([{"term": t.get("term"), "count": t.get("count")} for t in down_terms[:8]],
                        prefix=" ", suffix=" 只", cls="m-chip-green"),
            unsafe_allow_html=True,
        )

    uncl = resp.get("unclassified") or {}
    _section(
        "未归类 / 候选新题材",
        "未归入现有小类 · 仅提示，不进大类汇总与主线；单日 ≥5 只，或窗口 ≥2 日且累计 ≥8 例标候选",
    )
    st.caption(
        f"今日未归类 {_intval(uncl.get('today_rows'))} 只（占 {_pct(uncl.get('today_share'), 1)}） · "
        f"窗口 {_intval(uncl.get('rows'))} 条 · 词条 {_intval(uncl.get('unique_terms'))} 个 · "
        f"覆盖率 {meta.get('coverage')}%"
    )
    st.markdown(_unclassified_html(uncl), unsafe_allow_html=True)

    subs = resp.get("subs") or []
    _section(
        "窗口主线四条件 · 小类",
        "厚度=窗口例次居首 · 活跃=窗口全勤 · 高度=窗口2板+且最高≥2板 · 占比=当日占全场涨停≥20%；"
        "窗口变化会改变结果，当日强弱看上方「当日强势题材」",
    )
    st.markdown(_subs_cards_html(subs[:8], dates=dates, window_days=len(dates)), unsafe_allow_html=True)

    thermos = resp.get("thermometers") or []
    if thermos:
        with st.expander("横切温度计"):
            rows = "".join(
                f'<div class="m-kv"><span class="m-kv-label">{_e(t.get("label"))}</span>'
                f'<span class="m-kv-right"><b>今日 {int(t.get("today") or 0)}</b>'
                f'<span class="m-kv-delta">窗口 {int(t.get("total") or 0)} 例</span></span></div>'
                for t in thermos
            )
            st.markdown(f'<div class="m-card">{rows}</div>', unsafe_allow_html=True)


# ==================== 个股 ====================

def _stock_summary_cards(df):
    total = float(pd.to_numeric(df.get("金额"), errors="coerce").sum(skipna=True) / 1e8) if "金额" in df.columns else 0.0
    chg = pd.to_numeric(df.get("涨跌幅"), errors="coerce") if "涨跌幅" in df.columns else pd.Series(dtype=float)
    up = int((chg > 0).sum())
    down = int((chg < 0).sum())
    flat = int((chg == 0).sum())
    ratio = (up / down) if down > 0 else None
    med = float(chg.median()) if not chg.dropna().empty else None
    valid = int(chg.notna().sum())
    up_share = round(up / valid * 100, 1) if valid else None
    top15_col = "金额"
    if top15_col in df.columns:
        top15_amt = float(pd.to_numeric(df[top15_col], errors="coerce").nlargest(15).sum() / 1e8)
    else:
        top15_amt = 0.0
    top15_share = round(top15_amt / total * 100, 1) if total > 0 else None
    cards = [
        _card("全市场成交额", _num(total, 0, "亿"), f"样本 {len(df)} 只 · 含 ST/北交所"),
        _card(
            "上涨 / 下跌",
            f'<span class="up">{up}</span><span class="m-slash">/</span>'
            f'<span class="down">{down}</span>',
            f"涨跌比 {_num(ratio, 2)} · 平盘 {flat}",
        ),
        _card(
            "涨跌幅中位数", _pct(med, 2, signed=True),
            f"上涨占比 {_pct(up_share, 1)}", _tone(med),
        ),
        _card(
            "前15成交占比", _pct(top15_share, 1),
            f"Top15 {_num(top15_amt, 1)}亿 / 全市场 {_num(total, 0)}亿",
        ),
    ]
    return cards


def _stock_distribution_html(df):
    chg = pd.to_numeric(df.get("涨跌幅"), errors="coerce").dropna() if "涨跌幅" in df.columns else pd.Series(dtype=float)
    if chg.empty:
        return '<div class="m-empty">暂无涨跌分布数据</div>'
    total = int(len(chg))
    buckets = [
        ("跌超5%", int((chg < -5).sum()), "down-hot"),
        ("跌0~5%", int(((chg < 0) & (chg >= -5)).sum()), "down-soft"),
        ("平盘", int((chg == 0).sum()), "flat"),
        ("涨0~5%", int(((chg > 0) & (chg <= 5)).sum()), "up-soft"),
        ("涨超5%", int((chg > 5).sum()), "up-hot"),
    ]
    segs = "".join(
        f'<div class="m-dist-seg {cls}" style="width:{n / total * 100:.2f}%"></div>'
        for _, n, cls in buckets if n > 0
    )
    legend = "".join(
        f'<span><i class="m-dist-dot {cls}"></i>{_e(label)} <b>{n}</b></span>'
        for label, n, cls in buckets
    )
    return (
        '<div class="m-card">'
        '<div class="m-card-title">涨跌分布</div>'
        f'<div class="m-dist-bar">{segs}</div>'
        f'<div class="m-dist-legend">{legend}</div>'
        '<div class="m-card-sub">全部个股（含 ST、北交所）· 按涨跌幅分档；榜单可切换排除 ST/北交所</div>'
        '</div>'
    )


_STOCK_BOARDS = {
    "成交额": ("金额", False, "成交额榜"),
    "换手率": ("换手率", False, "换手率榜"),
    "涨幅": ("涨跌幅", False, "涨幅榜"),
    "跌幅": ("涨跌幅", True, "跌幅榜"),
    "振幅": ("振幅", False, "振幅榜"),
    "市值": ("总市值", False, "市值榜"),
}


def _stock_board_view(df, board):
    col, ascending, title = _STOCK_BOARDS.get(board, _STOCK_BOARDS["成交额"])
    d = df.copy()
    if col not in d.columns:
        return d.iloc[0:0].assign(_rank=pd.Series(dtype=int)), title
    vals = pd.to_numeric(d[col], errors="coerce")
    mask = vals.notna()
    if col in ("金额", "换手率", "振幅", "总市值"):
        mask &= vals > 0
    d = d[mask].copy()
    d["_sort_val"] = vals[mask]
    d = d.sort_values("_sort_val", ascending=ascending, kind="mergesort")
    d["_rank"] = range(1, len(d) + 1)
    return d, title


def _daily_kline_svg(r):
    def fv(col):
        return pd.to_numeric(r.get(col), errors="coerce")
    o, h, l, c = fv("开盘价"), fv("最高价"), fv("最低价"), fv("价格")
    if any(_is_na(v) for v in (o, h, l, c)):
        return ""
    o, h, l, c = float(o), float(h), float(l), float(c)
    hi, lo = max(o, h, l, c), min(o, h, l, c)
    span = hi - lo
    W, H, pad = 70, 32, 3
    cx, bw = 15, 12
    def y(v):
        if span <= 0:
            return H / 2
        return pad + (hi - v) / span * (H - 2 * pad)
    color = "#dc2626" if c > o else ("#16a34a" if c < o else "#94a3b8")
    dy_w = y(h)
    dy_l = y(l)
    top = min(y(o), y(c))
    bh = max(abs(y(o) - y(c)), 2.0)
    top = min(top, H - pad - bh)
    return (
        f'<svg class="m-kline" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        f'role="img" aria-label="当日K线 开{_num(o, 2)} 高{_num(h, 2)} 低{_num(l, 2)} 收{_num(c, 2)}">'
        f'<line x1="{cx}" y1="{dy_w:.1f}" x2="{cx}" y2="{dy_l:.1f}" '
        f'stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>'
        f'<rect x="{cx - bw / 2}" y="{top:.1f}" width="{bw}" height="{bh:.1f}" rx="1" fill="{color}"/>'
        '</svg>'
    )


def _stock_cards(df, board, limit_reasons=None, history_latest=None, date_str=""):
    if df is None or df.empty:
        return '<div class="m-empty">没有符合条件的个股</div>'
    limit_reasons = limit_reasons or {}
    history_latest = history_latest or {}
    out = ['<div class="m-list">']
    for _, r in df.iterrows():
        rank = _intval(r.get("_rank"))
        name = re.sub(r"\s+", "", str(r.get("股票简称") or ""))
        raw_code = str(r.get("股票代码") or "")
        code_match = re.search(r"\d{6}", raw_code)
        code = code_match.group(0) if code_match else re.sub(r"^(sh|sz|bj)", "", raw_code, flags=re.I)
        chg = pd.to_numeric(r.get("涨跌幅"), errors="coerce")
        price = pd.to_numeric(r.get("价格"), errors="coerce")
        amt = pd.to_numeric(r.get("金额"), errors="coerce") / 1e8
        turn = pd.to_numeric(r.get("换手率"), errors="coerce")
        vol = pd.to_numeric(r.get("量比"), errors="coerce")
        amp = pd.to_numeric(r.get("振幅"), errors="coerce")
        cap = pd.to_numeric(r.get("总市值"), errors="coerce")
        open_p = r.get("开盘价")
        high = r.get("最高价")
        low = r.get("最低价")
        tone = _tone(chg)
        cap_html = _cap_span(cap)
        if board == "成交额":
            primary = f'<span class="m-lock">{_num(amt, 2)}亿</span>'
            mids = [f'<span class="{tone}">{_pct(chg, 2, signed=True)}</span>',
                    f'<span>换手 {_num(turn, 2)}%</span>', f'<span>量比 {_num(vol, 2)}</span>',
                    f'<span>振幅 {_num(amp, 2)}%</span>', cap_html]
        elif board == "换手率":
            primary = f'<span class="m-lock">{_num(turn, 2)}%</span>'
            mids = [f'<span class="{tone}">{_pct(chg, 2, signed=True)}</span>',
                    f'<span>成交 {_num(amt, 2)}亿</span>', f'<span>量比 {_num(vol, 2)}</span>',
                    f'<span>振幅 {_num(amp, 2)}%</span>', cap_html]
        elif board in ("涨幅", "跌幅"):
            primary = f'<span class="m-lock {tone}">{_pct(chg, 2, signed=True)}</span>'
            mids = [f'<span>成交 {_num(amt, 2)}亿</span>', f'<span>换手 {_num(turn, 2)}%</span>',
                    f'<span>量比 {_num(vol, 2)}</span>', f'<span>振幅 {_num(amp, 2)}%</span>', cap_html]
        elif board == "振幅":
            primary = f'<span class="m-lock">{_num(amp, 2)}%</span>'
            mids = [f'<span class="{tone}">{_pct(chg, 2, signed=True)}</span>',
                    f'<span>成交 {_num(amt, 2)}亿</span>', f'<span>换手 {_num(turn, 2)}%</span>',
                    f'<span>量比 {_num(vol, 2)}</span>', cap_html]
        else:
            primary = cap_html or '<span class="m-lock">—</span>'
            mids = [f'<span class="{tone}">{_pct(chg, 2, signed=True)}</span>',
                    f'<span>成交 {_num(amt, 2)}亿</span>', f'<span>换手 {_num(turn, 2)}%</span>',
                    f'<span>量比 {_num(vol, 2)}</span>', f'<span>振幅 {_num(amp, 2)}%</span>']
        kline = _daily_kline_svg(r)
        kline_html = ""
        if kline:
            kline_html = (
                '<div class="m-kline-row">'
                + kline
                + '<div class="m-kline-meta">'
                f'<span>开 <b>{_num(open_p, 2)}</b></span>'
                f'<span>收 <b class="{tone}">{_num(price, 2)}</b></span>'
                f'<span>高 {_num(high, 2)}</span>'
                f'<span>低 {_num(low, 2)}</span>'
                '</div></div>'
            )
        info = limit_reasons.get(code) or {}
        status = str(info.get("status") or "")
        reason = str(info.get("reason") or "")
        down_reason = str(info.get("down_reason") or "")
        if status == "涨停":
            if reason:
                reason_html = f'<div class="m-reason"><span class="m-tag m-tag-red">涨停原因</span> {_e(reason)}</div>'
            else:
                reason_html = '<div class="m-reason"><span class="m-tag m-tag-red">涨停</span> 涨停原因：—</div>'
        elif status == "跌停":
            if down_reason:
                reason_html = f'<div class="m-reason"><span class="m-tag m-tag-green">跌停原因</span> {_e(down_reason)}</div>'
            else:
                reason_html = '<div class="m-reason"><span class="m-tag m-tag-green">跌停</span> 跌停原因：—</div>'
        else:
            hist = history_latest.get(code) or {}
            hist_date = str(hist.get("date") or "").strip()
            hist_reason = str(hist.get("reason") or "").strip()
            hist_count = _intval(hist.get("count"))
            if hist_date and date_str and hist_date[:10] == str(date_str)[:10]:
                if hist_reason:
                    reason_html = f'<div class="m-reason"><span class="m-tag m-tag-red">涨停原因</span> {_e(hist_reason)}</div>'
                else:
                    reason_html = '<div class="m-reason"><span class="m-tag m-tag-red">涨停</span> 涨停原因：—</div>'
            elif hist_date:
                short_date = hist_date[5:] if len(hist_date) >= 10 else hist_date
                tag_text = f"最近涨停 {short_date}"
                if hist_count > 1:
                    tag_text += f" · {hist_count}次"
                if hist_reason:
                    reason_html = (f'<div class="m-reason m-reason-muted">'
                                   f'<span class="m-tag m-tag-amber">{_e(tag_text)}</span> {_e(hist_reason)}</div>')
                else:
                    reason_html = (f'<div class="m-reason m-reason-muted">'
                                   f'<span class="m-tag m-tag-amber">{_e(tag_text)}</span> 涨停原因：—</div>')
            else:
                reason_html = '<div class="m-reason m-reason-muted">涨停原因：—</div>'
        out.append(
            '<div class="m-stock">'
            '<div class="m-stock-top">'
            f'<div><span class="m-name">{rank}. {_e(name)}</span><span class="m-code">{_e(code)}</span></div>'
            f'<div>{primary}</div>'
            '</div>'
            f'<div class="m-stock-mid">{"".join(mids)}</div>'
            + kline_html
            + reason_html
            + '</div>'
        )
    out.append("</div>")
    return "".join(out)


def render_stock(date_str):
    with st.spinner("正在加载个股榜单（HF 按需拉取）..."):
        m = load_stock_market(date_str)
    if m.empty:
        _empty(f"{date_str} 暂无收盘行情数据")
        return

    with st.spinner("正在读取当日涨跌停原因..."):
        limit_reasons = load_stock_limit_reasons(date_str)
    with st.spinner("正在读取历史涨停原因..."):
        history_latest, hist_status = load_latest_reason_payload("涨停", date_str=date_str)
    if history_latest:
        hist_note = f"历史涨停原因表已加载 {len(history_latest)} 只曾涨停股"
        if "补足" in hist_status:
            hist_note += f" · 已用 {date_str} 当日涨跌停兜底"
    else:
        hist_note = f"历史涨停原因表未加载：{hist_status}"
    st.caption(f"数据源：HuggingFace raw · {date_str} 收盘行情/涨跌停 + metadata 历史涨停原因（{hist_note}）")
    _section("市场概况", "全市场收盘行情 · 涨跌、量能与集中度")
    _grid(_stock_summary_cards(m))
    st.markdown(_stock_distribution_html(m), unsafe_allow_html=True)

    _section("个股榜单", "排序后可按名称/代码搜索，点击底部显示更多")
    board = st.segmented_control(
        "榜单", ["成交额", "换手率", "涨幅", "跌幅", "振幅", "市值"],
        default="成交额", key="mob_stock_board", label_visibility="collapsed",
    ) or "成交额"
    q = st.text_input(
        "搜索个股", placeholder="搜索名称 / 代码", key="mob_stock_search",
        label_visibility="collapsed",
    )
    exclude_st = st.toggle("排除 ST", value=True, key="mob_stock_ex_st")
    exclude_bj = st.toggle("排除北交所", value=False, key="mob_stock_ex_bj")

    df = m.copy()
    if exclude_st and "股票简称" in df.columns:
        df = df[~df["股票简称"].astype(str).str.contains("ST", case=False, na=False)]
    if exclude_bj and "股票代码" in df.columns:
        code_lower = df["股票代码"].astype(str).str.strip().str.lower()
        df = df[~code_lower.str.startswith("bj") & ~code_lower.str.endswith(".bj")]
    if q and str(q).strip():
        qq = str(q).strip().lower()
        name_s = df.get("股票简称", pd.Series("", index=df.index)).astype(str).str.lower()
        code_s = df.get("股票代码", pd.Series("", index=df.index)).astype(str).str.lower()
        df = df[name_s.str.contains(re.escape(qq), na=False) | code_s.str.contains(re.escape(qq), na=False)]

    view, title = _stock_board_view(df, board)
    total_amt = float(pd.to_numeric(m.get("金额"), errors="coerce").sum(skipna=True) / 1e8) if "金额" in m.columns else 0.0
    if q and str(q).strip():
        sub = f"{date_str} 收盘 · 搜索命中 {len(view)} 只"
    else:
        top_amt = float(pd.to_numeric(view.head(15).get("金额"), errors="coerce").sum() / 1e8) if (not view.empty and "金额" in view.columns) else 0.0
        share = f" · 前15成交额 {_num(top_amt, 1)}亿（占全市场 {_pct(top_amt / total_amt * 100 if total_amt > 0 else None, 1)}）"
        sub = f"{date_str} 收盘 · 共 {len(view)} 只{share}"
    _section(title, sub)
    if view.empty:
        _empty("没有符合条件的个股")
        return
    sig = (f"{date_str}|stock|{board}|{'st' if exclude_st else 'all'}|"
           f"{'bj' if exclude_bj else 'all'}|{str(q or '').strip()}")
    _paged_stock_list(
        view, lambda d: _stock_cards(d, board, limit_reasons, history_latest, date_str), sig,
        "mob_stock_list", "没有符合条件的个股", batch=15,
    )


# ==================== 更多 ====================

def render_more(date_str):
    _section("数据与说明", "手机版初版 · 4+1 页面结构")
    st.markdown(
        '<div class="m-info-card">'
        '<div class="m-info-row"><span>总览数据</span><b>GitHub 情绪总表（与桌面版一致）</b></div>'
        '<div class="m-info-row"><span>涨停/题材/个股</span><b>HuggingFace 数据仓</b></div>'
        '<div class="m-info-row"><span>数据仓</span><b>GAOH17/stock-monitor-data</b></div>'
        '<div class="m-info-row"><span>代码仓库</span><b>GitHub（仅代码）</b></div>'
        '<div class="m-info-row"><span>当前日期</span><b>' + _e(date_str) + '</b></div>'
        '<div class="m-info-note">总览读取 GitHub 情绪总表，缺失时用 HF 历史表/HF raw 兜底；涨停/题材/个股按需从 HF raw 行情拉取并在本机缓存；'
        '桌面深度页、涨停峰谷、题材深度分析等低频页面暂通过桌面版进入。</div>'
        '</div>',
        unsafe_allow_html=True,
    )

    _section("深度分析入口", "需要宽屏表格与下钻时打开桌面版")
    st.link_button("打开桌面深度版（Streamlit）", DESKTOP_URL, width="stretch")
    st.link_button("GitHub Pages 看板（旧页）", PAGES_URL, width="stretch")
    st.link_button("GitHub Pages 看板（新页）", LOCAL_PAGES_URL, width="stretch")

    _section("维护", "彻底清除页面缓存、数据缓存并重载最新代码")
    if st.button("彻底清除缓存并刷新", key="mob_clear_cache", width="stretch"):
        st.cache_data.clear()
        st.cache_resource.clear()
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
        try:
            from tools.config import DATA_DIR
            md = DATA_DIR / "metadata"
            for name in ("涨停原因历史.csv", "涨停原因最近.csv", "跌停原因历史.csv", "跌停原因最近.csv"):
                fp = md / name
                if fp.exists():
                    fp.unlink()
        except Exception:
            pass
        st.session_state["mob_force_reload"] = True
        st.success("缓存已清除，正在重载最新模块并刷新...")
        st.rerun()
    st.caption("如果仍显示旧版本，请在 Streamlit Cloud 管理页对 appp888 执行一次 Reboot app（重启进程）。")

    st.caption("手机版只做少页签、单列卡片与触控友好交互；数据口径与桌面端保持一致。")
