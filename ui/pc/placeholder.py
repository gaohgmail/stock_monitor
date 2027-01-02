# -*- coding: utf-8 -*-
"""PC 研究台 · 迁移中页面的占位说明。"""
import streamlit as st

from ui.pc.common import esc

PLACEHOLDERS = {
    "题材结构": {
        "title": "题材结构",
        "desc": "按题材主线四条件、窗口对比与扩散结构，重建 PC 宽屏研究视图；数据复用 modules.subthemes.py 与 HF 涨跌停/概念数据。",
        "items": [
            "题材主线四条件与近 5/10/20 日窗口对比，区分当日强度与窗口主线",
            "题材扩散榜、涨停家数趋势、分市场占比与大小盘风格轮动",
            "单题材关联个股、历史涨停次数与最新涨停原因",
        ],
    },
    "个股档案": {
        "title": "个股档案",
        "desc": "面向单只股票的研究页，从涨停表/涨停基因直接跳转，展示 K 线、历史原因与连板记录。",
        "items": [
            "日 K + 成交量 + 涨停/跌停标记，支持区间切换",
            "历史涨停/跌停原因时间线、连板记录、地天板/天地板记录",
            "所属概念、近期题材标签与历史涨停次数统计",
        ],
    },
    "情绪与广度": {
        "title": "情绪与广度",
        "desc": "承接旧版情绪总表与情绪深度分析，改为 PC 宽屏图表联动与历史区间对比。",
        "items": [
            "情绪指标历史趋势、20/60 日滚动分位与环比变化",
            "涨跌停、炸板率、连板晋级率、封单、成交额环比等可验证指标",
            "旧版 Top15 与情绪深度页面迁移入口",
        ],
    },
}


def render(page_name):
    info = PLACEHOLDERS.get(page_name, {"title": page_name, "desc": "", "items": []})
    items = "".join(f"<li>{esc(x)}</li>" for x in info.get("items") or [])
    st.markdown(
        '<div class="pc-placeholder">'
        '<span class="pc-plan-badge">框架已就位 · 下一阶段迁移</span>'
        f'<h3>{esc(info.get("title"))}</h3>'
        f'<p>{esc(info.get("desc"))}</p>'
        f'<ul>{items}</ul>'
        '</div>',
        unsafe_allow_html=True,
    )
