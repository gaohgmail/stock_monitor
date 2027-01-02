# -*- coding: utf-8 -*-
"""PC 端通用格式化与 HTML 小组件。"""
import html

import numpy as np
import pandas as pd
import streamlit as st


def esc(value):
    return html.escape(str(value if value is not None else ""))


def is_na(value):
    try:
        return value is None or (isinstance(value, float) and np.isnan(value)) or pd.isna(value)
    except Exception:
        return value is None


def num(value, digits=1, unit="", signed=False):
    if is_na(value):
        return "—"
    try:
        v = float(value)
    except Exception:
        return "—"
    fmt = f"{{:{'+' if signed else ''}.{digits}f}}"
    return fmt.format(v) + unit


def pct(value, digits=2, signed=False):
    if is_na(value):
        return "—"
    return num(value, digits=digits, unit="%", signed=signed)


def intval(value, default=0):
    try:
        if is_na(value):
            return default
        return int(float(value))
    except Exception:
        return default


def to_num(value):
    try:
        if is_na(value):
            return np.nan
        return float(value)
    except Exception:
        return np.nan


def tone(value):
    v = to_num(value)
    if np.isnan(v):
        return "flat"
    if v > 0:
        return "up"
    if v < 0:
        return "down"
    return "flat"


def signed_span(diff, digits=1, unit="", invert=False):
    """invert=True 用于跌停/弱势等负向指标：增加显绿、减少显红。"""
    if is_na(diff):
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


def pct_meta(pct_value):
    if is_na(pct_value):
        return None
    try:
        v = float(pct_value)
    except Exception:
        return None
    if v >= 80:
        return "pc-pct-hot", "强势"
    if v <= 20:
        return "pc-pct-cold", "冰点"
    if v >= 60:
        return "pc-pct-warm", "偏强"
    if v <= 40:
        return "pc-pct-cool", "偏弱"
    return "pc-pct-mid", "中性"


def pct_pill(pct_value, prefix=""):
    meta = pct_meta(pct_value)
    if not meta:
        return ""
    cls, label = meta
    text = f"{float(pct_value):.0f}% {label}"
    if prefix:
        text = f"{prefix} {text}"
    return f'<span class="pc-pct-pill {cls}">{esc(text)}</span>'


def pct_bar(pct_value, label="滚动水位"):
    meta = pct_meta(pct_value)
    if not meta:
        return ""
    cls, meta_label = meta
    v = max(0.0, min(100.0, float(pct_value)))
    return (
        f'<div class="pc-pct-row"><span class="pc-pct-label">{esc(label)}</span>'
        f'{pct_pill(pct_value)}</div>'
        f'<div class="pc-pct-track"><div class="pc-pct-fill {cls}" style="width:{v:.0f}%"></div></div>'
    )


def section(title, sub=""):
    sub_html = f'<div class="pc-section-sub">{esc(sub)}</div>' if sub else ""
    st.markdown(
        f'<div class="pc-section"><div class="pc-section-title">{esc(title)}</div>{sub_html}</div>',
        unsafe_allow_html=True,
    )


def empty(text):
    st.markdown(f'<div class="pc-empty">{esc(text)}</div>', unsafe_allow_html=True)


def note(text):
    st.markdown(f'<div class="pc-note">{text}</div>', unsafe_allow_html=True)


def kpi_card(title, value_html, delta_html="", sub_html="", tone_cls="", pct_value=None,
             pct_label="滚动水位", extra_html="", extra_cls=""):
    delta = f'<div class="pc-kpi-delta">{delta_html}</div>' if delta_html else ""
    sub = f'<div class="pc-kpi-sub">{sub_html}</div>' if sub_html else ""
    pct_html = pct_bar(pct_value, pct_label) if pct_value is not None else ""
    return (
        f'<div class="pc-kpi {extra_cls}">'
        f'<div class="pc-kpi-title">{esc(title)}</div>'
        f'<div class="pc-kpi-value {tone_cls}">{value_html}</div>'
        f'{delta}{sub}{extra_html}{pct_html}'
        '</div>'
    )


def kpi_grid(cards):
    st.markdown('<div class="pc-kpi-grid">' + "".join(cards) + "</div>", unsafe_allow_html=True)
