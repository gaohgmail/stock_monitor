# -*- coding: utf-8 -*-
"""
涨停结构 / 涨跌停概览数据层
移植自 CNB 旧仓 v3.8（compute/stock_limit.py + app/services/limit_service.py），
数据读取改走本仓 tools.utils.safe_read_csv / tools.data_loader.read_market_data，
因此 Streamlit 云上缺 data/raw 时会自动从 HuggingFace 公开仓按需拉取。

口径说明：
- 收盘涨停/跌停名单以 raw `{date}_收盘涨跌停.csv` 的「涨跌停」状态为准（含 ST，页面可切换去 ST）；
  行情文件用于补金额、放量倍数、封单额、总市值。
- 竞价涨停沿用 modules.analyzer_limit_tags 的判定（竞价价触及涨停价），与旧版涨停分析页一致。
- 封单额（亿）smart 口径：有卖一量取 -卖一价×卖一量，否则 买一价×买一量。
- 一字板 = 首次涨停时间 ≤ 09:25:59；尾盘板 = 首次涨停时间 ≥ 14:30:00。
"""
import logging
logger = logging.getLogger(__name__)
import re
from collections import Counter

import numpy as np
import pandas as pd

from tools.config import DATA_DIR, CALENDAR_PATH
from tools.utils import safe_read_csv
from tools.data_loader import read_market_data

_SPLIT_RE = re.compile(r'[+＋;；]')


# =============================================================================
# 基础工具
# =============================================================================

def to_date_str(d):
    if hasattr(d, 'strftime'):
        return d.strftime('%Y-%m-%d')
    return str(d)[:10]


def _to_dt(date_str):
    return pd.Timestamp(date_str).to_pydatetime()


def _std_code(series):
    """标准化股票代码为 sz/sh/bj + 6 位（与 read_market_data 输出一致）。"""
    s = series.astype(str).str.replace(r'\D', '', regex=True)
    s = s.str.zfill(6)
    pre = np.where(s.str[0] == '6', 'sh', np.where(s.str[0].isin(['4', '8', '9']), 'bj', 'sz'))
    return pd.Series(pre, index=series.index) + s


def _clean_text(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ''
    s = str(v).strip()
    return '' if s.lower() in ('nan', 'none', 'null') else s


def _num(v, default=0.0):
    try:
        if v is None or pd.isna(v):
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def _to_num(series):
    return pd.to_numeric(series, errors='coerce').fillna(0)


def _calendar_dates():
    df = safe_read_csv(CALENDAR_PATH)
    if df.empty:
        return []
    col = df.columns[0]
    vals = pd.to_datetime(df[col], errors='coerce').dropna()
    return sorted(set(v.strftime('%Y-%m-%d') for v in vals))


def get_prev_trade_date(date_str):
    """前一个交易日（优先日历；若 raw 无涨跌停文件则逐个往前找，最多 5 个）。"""
    cal = _calendar_dates()
    candidates = [d for d in cal if d < date_str][::-1] or [date_str]
    checked = 0
    for d in candidates:
        if checked >= 4:
            break
        p = DATA_DIR / f'{d}_收盘涨跌停.csv'
        if not p.exists():
            try:
                from tools.hf_sync import ensure as _ensure
                _ensure(p)
            except Exception:
                pass
        if p.exists():
            return d
        checked += 1
    return candidates[0] if candidates else date_str


# =============================================================================
# 原始数据读取
# =============================================================================

def load_raw_limit(date_str, stage='收盘'):
    """读取 raw 涨跌停 CSV（收盘/竞价），代码标准化、文本清洗。"""
    p = DATA_DIR / f'{date_str}_{stage}涨跌停.csv'
    df = safe_read_csv(p)
    if df.empty:
        return pd.DataFrame(columns=['股票代码', '股票简称', '涨跌停', '最新涨跌幅',
                                     '连续涨停天数', '连续跌停天数', '首次涨停时间',
                                     '最终涨停时间', '涨停原因类别', '首次跌停时间',
                                     '最终跌停时间', '跌停原因类型'])
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    if '股票代码' in df.columns:
        df['股票代码'] = _std_code(df['股票代码'])
    df = df.loc[:, ~df.columns.duplicated()]
    for c in ['股票简称', '涨跌停', '首次涨停时间', '最终涨停时间', '涨停原因类别',
              '首次跌停时间', '最终跌停时间', '跌停原因类型']:
        if c in df.columns:
            df[c] = df[c].map(_clean_text)
    for c in ['最新涨跌幅', '连续涨停天数', '连续跌停天数', '最新价']:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce')
    if '连续涨停天数' in df.columns:
        df['连续涨停天数'] = df['连续涨停天数'].fillna(0).astype(int)
    if '连续跌停天数' in df.columns:
        df['连续跌停天数'] = df['连续跌停天数'].fillna(0).astype(int)
    return df.drop_duplicates('股票代码').reset_index(drop=True) if '股票代码' in df.columns else df


def load_market(date_str, stage='收盘'):
    """读取 raw 行情并补齐数值列。"""
    m = read_market_data(_to_dt(date_str), f'{stage}行情')
    if m.empty:
        return m
    m = m.copy()
    for c in ['价格', '涨停价', '跌停价', '涨跌幅', '买一价', '买一量', '卖一价',
              '卖一量', '总市值', '金额', '开盘价', '最高价', '最低价']:
        if c in m.columns:
            m[c] = pd.to_numeric(m[c], errors='coerce').fillna(0)
    if '股票代码' in m.columns:
        m = m.drop_duplicates('股票代码')
    return m


def _lock_amount(df):
    n = len(df)
    bid_p = _to_num(df['买一价']).values if '买一价' in df.columns else np.zeros(n)
    bid_v = _to_num(df['买一量']).values if '买一量' in df.columns else np.zeros(n)
    ask_p = _to_num(df['卖一价']).values if '卖一价' in df.columns else np.zeros(n)
    ask_v = _to_num(df['卖一量']).values if '卖一量' in df.columns else np.zeros(n)
    has_ask = (ask_p > 0) & (ask_v > 0)
    return np.where(has_ask, -ask_p * ask_v / 1e8, bid_p * bid_v / 1e8)


def _attach_market(base, mkt, prev_mkt):
    """给涨跌停名单补 金额(亿)/放量倍数/封单额(亿)/总市值/涨跌幅/价格。"""
    if base.empty:
        return base
    cols = ['股票代码']
    for c in ['金额', '买一价', '买一量', '卖一价', '卖一量', '总市值', '涨跌幅', '价格']:
        if c in mkt.columns:
            cols.append(c)
    out = base.merge(mkt[cols].copy(), on='股票代码', how='left') if cols else base.copy()
    if '金额' in out.columns:
        out['金额'] = pd.to_numeric(out['金额'], errors='coerce').fillna(0)
    else:
        out['金额'] = 0.0
    # 昨日成交额（元）
    if prev_mkt is not None and not prev_mkt.empty and '金额' in prev_mkt.columns and '股票代码' in prev_mkt.columns:
        prev_amt = prev_mkt[['股票代码', '金额']].rename(columns={'金额': '昨金额'})
        out = out.merge(prev_amt, on='股票代码', how='left')
    else:
        out['昨金额'] = np.nan
    out['昨金额'] = pd.to_numeric(out['昨金额'], errors='coerce').fillna(0)
    out['昨金额'] = out['昨金额'].where(out['昨金额'] >= 1e6, 9.9e5)
    out['放量倍数'] = out['金额'] / out['昨金额']
    out['金额(亿)'] = out['金额'] / 1e8
    out['封单额(亿)'] = _lock_amount(out)
    out['市值(亿)'] = pd.to_numeric(out.get('总市值', 0), errors='coerce').fillna(0)
    return out


# =============================================================================
# 涨停 / 跌停明细（v3.8 列结构）
# =============================================================================

def analyze_close_limit_up(date_str, _cache=None):
    """收盘涨停明细：股票代码/简称/收盘涨幅/连续涨停天数/昨日连板天数/涨停原因类别/首末封时间/金额(亿)/放量倍数/封单额(亿)。"""
    date_str = to_date_str(date_str)
    raw = load_raw_limit(date_str, '收盘')
    if raw.empty:
        return pd.DataFrame()
    up = raw[raw['涨跌停'] == '涨停'].copy()
    if up.empty:
        return pd.DataFrame()
    prev_str = get_prev_trade_date(date_str)
    mkt = load_market(date_str, '收盘')
    prev_mkt = load_market(prev_str, '收盘')
    out = _attach_market(up, mkt, prev_mkt)

    # 昨日连板天数（来自前一交易日收盘涨跌停表）
    prev_raw = load_raw_limit(prev_str, '收盘')
    if not prev_raw.empty and '连续涨停天数' in prev_raw.columns:
        prev_map = prev_raw.set_index('股票代码')['连续涨停天数'].to_dict()
    else:
        prev_map = {}
    out['昨日连板天数'] = out['股票代码'].map(prev_map).fillna(0).astype(int)

    # 涨幅：优先行情涨跌幅，缺失时退回涨跌停表最新涨跌幅
    chg = pd.to_numeric(out.get('涨跌幅'), errors='coerce') if '涨跌幅' in out.columns else pd.Series(np.nan, index=out.index)
    out['收盘涨幅'] = chg.where(chg.notna(), pd.to_numeric(out.get('最新涨跌幅'), errors='coerce')).fillna(0)
    if '连续涨停天数' not in out.columns:
        out['连续涨停天数'] = 1
    out['连续涨停天数'] = pd.to_numeric(out['连续涨停天数'], errors='coerce').fillna(1).astype(int)
    out['连续涨停天数'] = out['连续涨停天数'].where(out['连续涨停天数'] > 0, 1)

    cols = ['股票代码', '股票简称', '收盘涨幅', '连续涨停天数', '昨日连板天数',
            '涨停原因类别', '首次涨停时间', '最终涨停时间', '金额(亿)', '放量倍数', '封单额(亿)']
    for c in cols:
        if c not in out.columns:
            out[c] = ''
    return out[cols].reset_index(drop=True)


def analyze_auction_limit_up(date_str):
    """竞价涨停明细（沿用 analyzer_limit_tags 判定，并补涨停原因/首封时间）。"""
    date_str = to_date_str(date_str)
    try:
        from modules.analyzer_limit_tags import analyze_limit_up_tags
        df = analyze_limit_up_tags(_to_dt(date_str), stage='竞价')
    except Exception as e:
        logger.debug(f'[WARN] analyze_auction_limit_up {date_str}: {e}')
        df = pd.DataFrame()
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.copy()
    # 补竞价涨跌停表中的原因/时间
    raw = load_raw_limit(date_str, '竞价')
    if not raw.empty and '股票代码' in raw.columns:
        detail_cols = [c for c in ['股票代码', '涨停原因类别', '首次涨停时间', '最终涨停时间'] if c in raw.columns]
        df = df.merge(raw[detail_cols], on='股票代码', how='left')
    for c in ['涨停原因类别', '首次涨停时间', '最终涨停时间']:
        if c not in df.columns:
            df[c] = ''
        df[c] = df[c].map(_clean_text)
    df['金额(亿)'] = pd.to_numeric(df.get('金额', 0), errors='coerce').fillna(0) / 1e8
    out = pd.DataFrame({
        '股票代码': df['股票代码'],
        '股票简称': df['股票简称'],
        '竞价涨幅': pd.to_numeric(df.get('竞价涨幅'), errors='coerce').fillna(0),
        '连续涨停天数': pd.to_numeric(df.get('连续涨停天数'), errors='coerce').fillna(1).astype(int),
        '涨停原因类别': df['涨停原因类别'],
        '首次涨停时间': df['首次涨停时间'],
        '最终涨停时间': df['最终涨停时间'],
        '金额(亿)': df['金额(亿)'],
        '竞价放量倍数': pd.to_numeric(df.get('竞价放量倍数'), errors='coerce').fillna(0),
        '封单额(亿)': pd.to_numeric(df.get('封单额(亿)'), errors='coerce').fillna(0),
    })
    return out.reset_index(drop=True)


def analyze_close_limit_down(date_str):
    """收盘跌停明细：股票代码/简称/收盘跌幅/连续跌停天数/跌停原因类型/首末跌停时间/封单额(亿)/市值(亿)。"""
    date_str = to_date_str(date_str)
    raw = load_raw_limit(date_str, '收盘')
    if raw.empty:
        return pd.DataFrame()
    down = raw[raw['涨跌停'] == '跌停'].copy()
    if down.empty:
        return pd.DataFrame()
    mkt = load_market(date_str, '收盘')
    # 跌停不需要放量倍数
    out = _attach_market(down, mkt, None)
    chg = pd.to_numeric(out.get('涨跌幅'), errors='coerce') if '涨跌幅' in out.columns else pd.Series(np.nan, index=out.index)
    out['收盘跌幅'] = chg.where(chg.notna(), pd.to_numeric(out.get('最新涨跌幅'), errors='coerce')).fillna(0)
    if '连续跌停天数' not in out.columns:
        out['连续跌停天数'] = 1
    out['连续跌停天数'] = pd.to_numeric(out['连续跌停天数'], errors='coerce').fillna(0).astype(int)
    out['连续跌停天数'] = out['连续跌停天数'].where(out['连续跌停天数'] > 0, 1)
    cols = ['股票代码', '股票简称', '收盘跌幅', '连续跌停天数', '跌停原因类型',
            '首次跌停时间', '最终跌停时间', '封单额(亿)', '市值(亿)']
    for c in cols:
        if c not in out.columns:
            out[c] = ''
    return out[cols].reset_index(drop=True)


def analyze_auction_limit_down(date_str):
    """竞价跌停明细（v3.8 口径：竞价价≈跌停价且跌幅 < -9%）。"""
    date_str = to_date_str(date_str)
    mkt = load_market(date_str, '竞价')
    if mkt.empty:
        return pd.DataFrame()
    prices = _to_num(mkt['价格']).values if '价格' in mkt.columns else np.zeros(len(mkt))
    downs = _to_num(mkt['跌停价']).values if '跌停价' in mkt.columns else np.zeros(len(mkt))
    chgs = _to_num(mkt['涨跌幅']).values if '涨跌幅' in mkt.columns else np.zeros(len(mkt))
    mask = (prices > 0) & (downs > 0) & (np.abs(prices - downs) < 0.001) & (chgs < -9.0)
    if not mask.any():
        return pd.DataFrame()
    hit = mkt.loc[mask]
    out = pd.DataFrame({
        '股票代码': hit['股票代码'].values,
        '股票简称': hit['股票简称'].values,
        '竞价跌幅': chgs[mask],
        '市值(亿)': pd.to_numeric(hit.get('总市值', 0), errors='coerce').fillna(0).values,
    })
    return out.reset_index(drop=True)


# =============================================================================
# 结构拆解
# =============================================================================

def _filter_st(df, exclude_st):
    if exclude_st and df is not None and not df.empty and '股票简称' in df.columns:
        return df[~df['股票简称'].astype(str).str.upper().str.contains('ST', na=False)].reset_index(drop=True)
    return df


def _build_overview(df_close, df_close_down, prev_close, prev_close_down):
    up_cnt = int(len(df_close)) if df_close is not None else 0
    down_cnt = int(len(df_close_down)) if df_close_down is not None else 0
    boards = (pd.to_numeric(df_close['连续涨停天数'], errors='coerce').fillna(1).astype(int)
              if df_close is not None and not df_close.empty and '连续涨停天数' in df_close.columns
              else pd.Series(dtype=int))
    first_board = int((boards <= 1).sum()) if len(boards) else 0
    multi_board = int((boards >= 2).sum()) if len(boards) else 0
    max_board = int(boards.max()) if len(boards) else 0
    one_word = 0
    if df_close is not None and not df_close.empty and '首次涨停时间' in df_close.columns:
        one_word = sum(1 for t in df_close['首次涨停时间'].map(_clean_text) if t and t <= '09:25:59')

    def _prev_stat(prev_up, prev_dn):
        if prev_up is None:
            return None, None, None
        pu = int(len(prev_up))
        pdn = int(len(prev_dn)) if prev_dn is not None else 0
        pmax = int(pd.to_numeric(prev_up['连续涨停天数'], errors='coerce').fillna(0).max()) if not prev_up.empty else 0
        return pu, pdn, pmax

    prev_up = prev_down = prev_max = None
    if prev_close is not None:
        prev_up, prev_down, prev_max = _prev_stat(prev_close, prev_close_down)
    return {
        'has_close': bool(up_cnt or down_cnt),
        'up_count': up_cnt,
        'down_count': down_cnt,
        'up_prev': prev_up,
        'down_prev': prev_down,
        'up_delta': None if prev_up is None else up_cnt - prev_up,
        'down_delta': None if prev_down is None else down_cnt - prev_down,
        'ratio': round(up_cnt / down_cnt, 2) if down_cnt else None,
        'first_board': first_board,
        'multi_board': multi_board,
        'max_board': max_board,
        'max_prev': prev_max,
        'max_delta': None if prev_max is None else max_board - prev_max,
        'one_word': int(one_word),
    }


def _build_ladder(df_close):
    """连板梯队（最高板 → 首板），层内按首封时间、封单额排序。"""
    if df_close is None or df_close.empty:
        return []
    tiers = {}
    for _, r in df_close.iterrows():
        board = int(_num(r.get('连续涨停天数'), 1)) or 1
        ft = _clean_text(r.get('首次涨停时间'))
        tiers.setdefault(board, []).append({
            'code': str(r.get('股票代码', '')).replace('sz', '').replace('sh', '').replace('bj', ''),
            'name': _clean_text(r.get('股票简称')),
            'board': board,
            'reason': _clean_text(r.get('涨停原因类别')),
            'first_time': ft,
            'last_time': _clean_text(r.get('最终涨停时间')),
            'lock': round(_num(r.get('封单额(亿)'), 0), 2),
            'amount': round(_num(r.get('金额(亿)'), 0), 2),
            'one_word': bool(ft) and ft <= '09:25:59',
            'late': bool(ft) and ft >= '14:30:00',
        })
    max_board = max(tiers)
    ladder = []
    for b in sorted(tiers, reverse=True):
        stocks = sorted(tiers[b], key=lambda x: (x['first_time'] or '99:99:99', -x['lock']))
        ladder.append({
            'board': b,
            'label': '首板' if b == 1 else f'{b}板',
            'count': len(stocks),
            'is_max': b == max_board and max_board >= 2,
            'stocks': stocks,
        })
    return ladder


def _build_down_tiers(df_down):
    if df_down is None or df_down.empty:
        return []
    tiers = {}
    for _, r in df_down.iterrows():
        days = int(_num(r.get('连续跌停天数'), 1)) or 1
        tiers.setdefault(days, []).append({
            'code': str(r.get('股票代码', '')).replace('sz', '').replace('sh', '').replace('bj', ''),
            'name': _clean_text(r.get('股票简称')),
            'days': days,
            'reason': _clean_text(r.get('跌停原因类型')),
            'first_time': _clean_text(r.get('首次跌停时间')),
            'lock': round(_num(r.get('封单额(亿)'), 0), 2),
        })
    return [
        {'days': d, 'count': len(tiers[d]),
         'stocks': sorted(tiers[d], key=lambda x: (x['first_time'] or '99:99', x['name']))}
        for d in sorted(tiers, reverse=True)
    ]


def _reason_terms(df, col, topn=None):
    if df is None or df.empty or col not in df.columns:
        return []
    cnt = Counter()
    for s in df[col].fillna(''):
        seen = set(t.strip() for t in _SPLIT_RE.split(str(s)) if t.strip())
        for t in seen:
            cnt[t] += 1
    items = cnt.most_common(topn) if topn else cnt.most_common()
    return [{'term': t, 'count': int(n)} for t, n in items]


def _build_down_highlights(df_down):
    if df_down is None or df_down.empty:
        return [], []
    rows = []
    for _, r in df_down.iterrows():
        rows.append({
            'code': str(r.get('股票代码', '')).replace('sz', '').replace('sh', '').replace('bj', ''),
            'name': _clean_text(r.get('股票简称')),
            'days': int(_num(r.get('连续跌停天数'), 1)) or 1,
            'reason': _clean_text(r.get('跌停原因类型')),
            'first_time': _clean_text(r.get('首次跌停时间')),
            'last_time': _clean_text(r.get('最终跌停时间')),
            'lock': round(_num(r.get('封单额(亿)'), 0), 2),
            'mktcap': round(_num(r.get('市值(亿)'), 0), 2),
        })
    big = sorted([x for x in rows if x['mktcap'] >= 300], key=lambda x: -x['mktcap'])
    top_lock = sorted([x for x in rows if abs(x['lock']) > 0], key=lambda x: abs(x['lock']), reverse=True)[:3]
    return big, top_lock


# 首次涨停时间分段
_TIME_BUCKETS = [
    ('竞价一字(≤09:25)', lambda t: t <= '09:25:59'),
    ('早盘(09:30-10:00)', lambda t: t <= '10:00:00'),
    ('上午(10:00-11:30)', lambda t: t <= '11:30:00'),
    ('午后(13:00-14:30)', lambda t: t <= '14:30:00'),
    ('尾盘(≥14:30)', lambda t: True),
]
TIME_BUCKET_ORDER = [b[0] for b in _TIME_BUCKETS] + ['未知']


def _time_bucket(t):
    t = _clean_text(t)
    if not t or len(t) < 5:
        return '未知'
    for label, fn in _TIME_BUCKETS:
        if fn(t):
            return label
    return '尾盘(≥14:30)'


def build_time_structure(df_close):
    """按首次涨停时间分段统计。"""
    if df_close is None or df_close.empty:
        return []
    df = df_close.copy()
    df['时间段'] = df['首次涨停时间'].map(_time_bucket) if '首次涨停时间' in df.columns else '未知'
    out = []
    total = len(df)
    for label in TIME_BUCKET_ORDER:
        sub = df[df['时间段'] == label]
        if sub.empty:
            continue
        out.append({
            'bucket': label,
            'count': int(len(sub)),
            'share': round(len(sub) / total * 100, 1) if total else 0.0,
            'avg_board': round(pd.to_numeric(sub.get('连续涨停天数', 1), errors='coerce').fillna(1).mean(), 2),
            'names': '、'.join(sub['股票简称'].head(8).tolist()) + ('…' if len(sub) > 8 else ''),
        })
    return out


_LOCK_BUCKETS = [
    ('<0.5亿', 0, 0.5),
    ('0.5-1亿', 0.5, 1.0),
    ('1-3亿', 1.0, 3.0),
    ('3-5亿', 3.0, 5.0),
    ('≥5亿', 5.0, float('inf')),
]


def build_lock_structure(df_close):
    """按封单额分段统计（封单为负的归入「负封单（炸板/卖一）」，单独计数）。"""
    if df_close is None or df_close.empty or '封单额(亿)' not in df_close.columns:
        return [], 0
    lock = pd.to_numeric(df_close['封单额(亿)'], errors='coerce').fillna(0)
    total = len(lock)
    neg = int((lock < 0).sum())
    out = []
    for label, lo, hi in _LOCK_BUCKETS:
        cnt = int(((lock >= lo) & (lock < hi)).sum())
        out.append({'bucket': label, 'count': cnt, 'share': round(cnt / total * 100, 1) if total else 0.0})
    return out, neg


def build_board_stats(df_close):
    """连板分布：各板高度家数/占比/一字/尾盘/平均封单/平均涨幅。"""
    if df_close is None or df_close.empty:
        return []
    df = df_close.copy()
    df['板'] = pd.to_numeric(df.get('连续涨停天数', 1), errors='coerce').fillna(1).astype(int)
    df['板组'] = df['板'].map(lambda b: '5板+' if b >= 5 else f'{b}板')
    order = ['1板', '2板', '3板', '4板', '5板+']
    total = len(df)
    ft = df['首次涨停时间'].map(_clean_text) if '首次涨停时间' in df.columns else pd.Series('', index=df.index)
    df['一字'] = ft.map(lambda t: bool(t) and t <= '09:25:59')
    df['尾盘'] = ft.map(lambda t: bool(t) and t >= '14:30:00')
    out = []
    for g in order:
        sub = df[df['板组'] == g]
        if sub.empty:
            continue
        out.append({
            'board': g,
            'count': int(len(sub)),
            'share': round(len(sub) / total * 100, 1) if total else 0.0,
            'one_word': int(sub['一字'].sum()),
            'late': int(sub['尾盘'].sum()),
            'avg_lock': round(pd.to_numeric(sub.get('封单额(亿)', 0), errors='coerce').fillna(0).mean(), 2),
            'avg_chg': round(pd.to_numeric(sub.get('收盘涨幅', 0), errors='coerce').fillna(0).mean(), 2),
            'names': '、'.join(sub.sort_values('板', ascending=False)['股票简称'].head(12).tolist()) + ('…' if len(sub) > 12 else ''),
        })
    return out


# =============================================================================
# 汇总入口
# =============================================================================

def build_limit_data(target_date, exclude_st=False):
    """构建涨停分析/涨停结构页面所需的全部数据。"""
    date_str = to_date_str(target_date)
    df_auc = analyze_auction_limit_up(date_str)
    df_close = analyze_close_limit_up(date_str)
    df_auc_down = analyze_auction_limit_down(date_str)
    df_close_down = analyze_close_limit_down(date_str)

    df_auc = _filter_st(df_auc, exclude_st)
    df_close = _filter_st(df_close, exclude_st)
    df_auc_down = _filter_st(df_auc_down, exclude_st)
    df_close_down = _filter_st(df_close_down, exclude_st)

    prev_str = get_prev_trade_date(date_str)
    prev_close = prev_close_down = None
    if prev_str and prev_str < date_str:
        prev_close = _filter_st(analyze_close_limit_up(prev_str), exclude_st)
        prev_close_down = _filter_st(analyze_close_limit_down(prev_str), exclude_st)

    big_down, down_top_lock = _build_down_highlights(df_close_down)
    lock_struct, lock_neg = build_lock_structure(df_close)
    result = {
        'date': date_str,
        'prev_date': prev_str,
        'auction': df_auc,
        'auction_down': df_auc_down,
        'close': df_close,
        'close_down': df_close_down,
        'overview': _build_overview(df_close, df_close_down, prev_close, prev_close_down),
        'ladder': _build_ladder(df_close),
        'down_tiers': _build_down_tiers(df_close_down),
        'down_reasons': _reason_terms(df_close_down, '跌停原因类型'),
        'down_big_caps': big_down,
        'down_top_lock': down_top_lock,
        'time_structure': build_time_structure(df_close),
        'lock_structure': lock_struct,
        'lock_negative_count': lock_neg,
        'board_stats': build_board_stats(df_close),
        'exclude_st': bool(exclude_st),
    }
    if df_close.empty and not df_auc.empty:
        result['stage_hint'] = '收盘数据尚未生成（交易日 15:40 后更新），当前仅展示竞价涨停数据。'
    if df_auc.empty and df_close.empty:
        result['hint'] = f'{date_str} 暂无涨停数据（可能非交易日或行情尚未更新）'
    return result