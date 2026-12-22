# -*- coding: utf-8 -*-
"""pywencai 兼容层：底层走仓库内 wencai_toolkit/wencai_stdlib.py（纯标准库 + node 生成 hexin-v）。

背景：
    PyPI 的 pywencai 0.13.1 还在请求已废弃的 /customized/chart/get-robot-data（固定 403），
    解析返回时抛 "'NoneType' object has no attribute 'get'"，
    导致 main.py / update_concepts_daily.py 里的问财查询全部失败。

用法（调用方改动极小）：
    import wencai_compat as pywencai
    df = pywencai.get(question='昨日涨跌停', loop=True)

依赖：
    - Python 标准库（wencai_stdlib）
    - node（运行同目录 hexin-v.bundle.js 生成 token，约 0.1s）
    - pandas（仅用来把结果转 DataFrame；调用脚本本身已依赖 pandas）
"""
from __future__ import annotations

import os
import sys

import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import wencai_stdlib  # noqa: E402


def get(question=None, query=None, query_type='stock', loop=True, perpage=100,
        retry=3, strict=False, log=False, sleep=0.0, **kwargs):
    """按问句查问财，返回 DataFrame。

    - question / query 二选一（兼容旧 pywencai 的 question= 写法）
    - loop=True/ -1 全量翻页；perpage 默认 100（问财硬上限）
    - 列名保留问财原始列（如 涨停[20261203]），另补 code=6位股票代码（旧 pywencai 也有该列）
    - 失败/被风控时抛 wencai_stdlib.WencaiError，交由调用方 try/except 重试
    """
    q = query or question
    if not q:
        raise ValueError('question/query 不能为空')
    res = wencai_stdlib.fetch(q, query_type=query_type or 'stock', loop=loop,
                              perpage=perpage, retry=retry, log=log, sleep=sleep)
    cols = list(res.columns or [])
    rows = res.rows or []
    if rows:
        df = pd.DataFrame([{c: r.get(c) for c in cols} for r in rows], columns=cols)
    else:
        df = pd.DataFrame(columns=cols)
    if '股票代码' in df.columns and 'code' not in df.columns:
        df['code'] = df['股票代码'].astype(str).str.extract(r'(\d{6})')[0]
    if strict and df.empty:
        raise wencai_stdlib.WencaiError('问财返回空表: %s' % q)
    return df
