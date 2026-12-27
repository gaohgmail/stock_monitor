# -*- coding: utf-8 -*-
"""
涨停原因峰谷 / 题材温度（词频口径）
移植自 CNB 旧仓 v3.8 compute/limit_peaks.py，读数据改为：
- HF 公开仓 raw 文件并发预拉取到本地 data/raw（缺失才下载，之后走本地缓存）
- 与「题材结构」(modules/subthemes.py) 的区别：
  题材结构：9 大类 / 22 小类、main 主因互斥，一票一类，可叫「涨停家数」；
  涨停峰谷：原始「涨停原因类别」按 +＋; 拆词，多标签、不做同义合并，
  语义是「题材词频 / 命中次数」，用于看热度峰谷、拥挤度与生命周期阶段。

口径约定（避免后视镜）：
- 历史峰值、峰值 75% 线、峰日全部只统计到所选日期（as_of）为止；
- 峰前/峰后指数收益只使用 as_of 之前的数据，未走完的窗口返回 None；
- 阶段标签为可操作化 v0.1 规则（启动/加速/高潮/退潮/冰点/常态），仅作研究参考。
"""
import os
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from tools.config import DATA_DIR

SPLIT = re.compile(r'[+＋;；]')

STAGE_ORDER = ['高潮', '加速', '启动', '常态', '退潮', '冰点']

# 纳入监测的词条门槛：近 5 日出现，或历史累计 >= MIN_TOTAL
MIN_TOTAL = 20
TOP_REVIEW = 20
INDEX_NAME = '创业板指'

_BASE_CACHE = {'key': None, 'data': None}

_HF_DATASET = os.environ.get('HF_DATASET', 'GAOH17/stock-monitor-data')
_HF_ENDPOINT = (os.environ.get('HF_ENDPOINT') or 'https://huggingface.co').rstrip('/')


# =============================================================================
# 文件清单与并发拉取
# =============================================================================

def _local_names(suffix):
    names = set()
    try:
        if DATA_DIR.is_dir():
            for f in DATA_DIR.glob(f'*{suffix}'):
                names.add(f.name)
    except Exception:
        pass
    return names


def _list_files(suffix):
    """本地 + HF 远端 raw 目录下所有 `*suffix` 文件名（升序）。"""
    names = _local_names(suffix)
    try:
        from tools.hf_sync import ensure_raw_glob
        for name in ensure_raw_glob(f'*{suffix}'):
            names.add(name)
    except Exception:
        pass
    return sorted(n for n in names if len(n) > 10 and n[4] == '-')


def _headers():
    h = {'User-Agent': 'stock-monitor-streamlit/1.0'}
    tok = os.environ.get('HF_TOKEN')
    if tok:
        h['Authorization'] = 'Bearer ' + tok
    return h


def _prefetch(names, max_workers=40):
    """把缺失的 raw 文件并发从 HF 公开仓拉到本地 data/raw（已存在则跳过）。"""
    missing = []
    for n in names:
        p = DATA_DIR / n
        try:
            if not p.exists() or p.stat().st_size == 0:
                missing.append(n)
        except OSError:
            missing.append(n)
    if not missing:
        return 0
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    def fetch(name):
        url = f'{_HF_ENDPOINT}/datasets/{_HF_DATASET}/resolve/main/' + urllib.parse.quote('raw/' + name, safe='/')
        dest = DATA_DIR / name
        tmp = dest.with_name(dest.name + '.part')
        for attempt in range(2):
            try:
                req = urllib.request.Request(url, headers=_headers())
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = r.read()
                if not data:
                    continue
                tmp.write_bytes(data)
                os.replace(tmp, dest)
                return True
            except Exception:
                time.sleep(0.4 * (attempt + 1))
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass
        return False

    ok = 0
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        for res in ex.map(fetch, missing):
            if res:
                ok += 1
    return ok


def _read_csv_local(path):
    try:
        df = pd.read_csv(path, encoding='utf-8-sig', dtype=str)
    except UnicodeDecodeError:
        try:
            df = pd.read_csv(path, encoding='gbk', dtype=str)
        except Exception:
            return None
    except Exception:
        return None
    if df is None or df.empty:
        return None
    df.columns = [str(c).strip() for c in df.columns]
    return df


# =============================================================================
# 指标计算（与 v3.8 一致）
# =============================================================================

def _load_index_closes(raw_dir=None):
    """读 raw 每日收盘指数，取创业板指收盘价 {date: close}。
    兼容两种表头：新格式 (name/code/close/now) 与旧格式 (股票代码/股票简称/价格)。"""
    files = _list_files('_收盘指数.csv')
    _prefetch(files)
    closes = {}
    for f in files:
        d = f[:10]
        path = (os.path.join(raw_dir, f) if raw_dir else str(DATA_DIR / f))
        df = _read_csv_local(path)
        if df is None:
            continue
        row = None
        if 'name' in df.columns or 'code' in df.columns:
            mask = pd.Series(False, index=df.index)
            if 'name' in df.columns:
                mask |= df['name'].astype(str).str.strip() == INDEX_NAME
            if 'code' in df.columns:
                mask |= df['code'].astype(str).str.strip() == 'sz399006'
            if mask.any():
                row = df[mask].iloc[0]
        if row is None and ('股票简称' in df.columns or '股票代码' in df.columns):
            mask = pd.Series(False, index=df.index)
            if '股票简称' in df.columns:
                mask |= df['股票简称'].astype(str).str.strip() == INDEX_NAME
            if '股票代码' in df.columns:
                mask |= df['股票代码'].astype(str).str.strip() == 'sz399006'
            if mask.any():
                row = df[mask].iloc[0]
        if row is None:
            continue
        val = None
        for col in ('close', 'now', '价格', '最新价'):
            if col in row.index:
                v = row.get(col)
                if v is not None and str(v).strip() not in ('', 'nan', 'None'):
                    val = v
                    break
        try:
            closes[d] = float(val)
        except (TypeError, ValueError):
            continue
    return closes


def _load_base(raw_dir=None):
    """读取截至当前的每日涨停原因词频。按文件列表+总大小缓存，新增/更新文件自动失效。"""
    files = _list_files('_收盘涨跌停.csv')
    _prefetch(files)
    try:
        size = sum(os.path.getsize(os.path.join(raw_dir, f) if raw_dir else str(DATA_DIR / f)) for f in files)
    except OSError:
        size = 0
    key = (raw_dir or str(DATA_DIR), len(files), files[-1] if files else '', size)
    if _BASE_CACHE['key'] == key and _BASE_CACHE['data'] is not None:
        return _BASE_CACHE['data']

    dates = []
    day_counts = {}
    day_total = {}
    day_max_board = {}
    day_max_leaders = {}
    for f in files:
        d = f[:10]
        path = os.path.join(raw_dir, f) if raw_dir else str(DATA_DIR / f)
        z = _read_csv_local(path)
        if z is None or '涨跌停' not in z.columns or '涨停原因类别' not in z.columns:
            continue
        zt = z[z['涨跌停'].astype(str).str.strip() == '涨停']
        c = Counter()
        for s in zt['涨停原因类别'].fillna(''):
            terms = set(t.strip() for t in SPLIT.split(str(s)) if t.strip())
            for t in terms:
                c[t] += 1
        dates.append(d)
        day_counts[d] = c
        day_total[d] = int(len(zt))
        mb = 0
        leaders = []
        if '连续涨停天数' in zt.columns and not zt.empty:
            vals = pd.to_numeric(zt['连续涨停天数'], errors='coerce').fillna(0)
            if len(vals):
                mb = int(vals.max())
            if mb > 0:
                seen = set()
                for _, row in zt[vals == mb].iterrows():
                    raw_code = str(row.get('股票代码') or '')
                    digits = re.sub(r'\D', '', raw_code)
                    code = digits[-6:] if len(digits) >= 6 else digits
                    name = str(row.get('股票简称') or '').strip()
                    if name.lower() == 'nan':
                        name = ''
                    reason = str(row.get('涨停原因类别') or '').strip()
                    if reason.lower() == 'nan':
                        reason = ''
                    k = (code, name)
                    if (name or code) and k not in seen:
                        seen.add(k)
                        leaders.append({'code': code, 'name': name, 'reason': reason})
        day_max_board[d] = mb
        day_max_leaders[d] = leaders

    closes = _load_index_closes(raw_dir)
    data = (dates, day_counts, day_total, closes, day_max_board, day_max_leaders)
    _BASE_CACHE['key'] = key
    _BASE_CACHE['data'] = data
    return data


def _index_ret(closes, dates, i0, i1):
    """dates[i0] -> dates[i1] 创业板指涨跌幅(%)；数据缺失或区间未走完返回 None。"""
    if i0 < 0 or i1 < 0 or i0 >= len(dates) or i1 >= len(dates) or i1 <= i0:
        return None
    c0 = closes.get(dates[i0])
    c1 = closes.get(dates[i1])
    if not c0 or not c1:
        return None
    return round((c1 / c0 - 1) * 100, 2)


def _judge_stage(today_n, hist_peak, yest, last5, prev5, last3, prev3, prev4):
    """阶段判定 v0.1（可操作化规则，非原报告静态结论）：
    高潮：当日 >=3 且达到历史峰值 75% 以上
    加速：当日 >=2、高于昨日、创近 4 日新高且未到峰值 75%
    启动：当日 >0、热度低于峰值 50%，且从零抬头或近 3 日强于前 3 日
    退潮：当日 >0 但低于昨日且近 5 日不强于前 5 日
    冰点：当日为 0 且近 5 日累计为 0
    """
    if hist_peak <= 0:
        return '常态'
    ratio = today_n / hist_peak
    if today_n == 0:
        return '冰点' if last5 == 0 else '退潮'
    if today_n >= 3 and ratio >= 0.75:
        return '高潮'
    if today_n >= 2 and today_n > yest and today_n >= max(prev4 or [0]) and ratio < 0.75:
        return '加速'
    if ratio < 0.5 and today_n > 0 and (
        yest == 0 or (today_n > yest and last3 > prev3)
    ):
        return '启动'
    if today_n < yest and last5 <= prev5:
        return '退潮'
    return '常态'


def _limit_dates():
    return [f[:10] for f in _list_files('_收盘涨跌停.csv')]


def latest_available_date(target_date=None):
    """<= target_date 的最近一个有收盘涨跌停数据的交易日（target 为空取最新）。"""
    ds = _limit_dates()
    if not ds:
        return None
    if target_date:
        prior = [d for d in ds if d <= str(target_date)[:10]]
        return prior[-1] if prior else ds[-1]
    return ds[-1]


def focus_series(target_date, focus):
    """单题材逐日序列（复用 _load_base 内存缓存，避免切换词条时重跑 analyze）。"""
    dates_all, day_counts, _, _, _, _ = _load_base()
    if not dates_all:
        return None
    if target_date:
        if target_date not in day_counts:
            return None
        dates = [d for d in dates_all if d <= target_date]
    else:
        dates = list(dates_all)
    focus = str(focus).strip()
    fcounts = [day_counts[d].get(focus, 0) for d in dates]
    f_peak = max(fcounts) if fcounts else 0
    return {
        'term': focus,
        'dates': list(dates),
        'counts': [int(v) for v in fcounts],
        'hist_peak': int(f_peak),
        'threshold75': round(f_peak * 0.75, 1),
        'today': int(fcounts[-1]) if fcounts else 0,
        'total': int(sum(fcounts)),
        'stage': None,
    }


def analyze(target_date=None, focus=None, raw_dir=None):
    """截至 target_date 的涨停原因词频峰谷分析，返回纯 JSON 可序列化 dict。"""
    dates_all, day_counts, day_total, index_closes, day_max_board, day_max_leaders = _load_base(raw_dir)
    if not dates_all:
        return {'hint': '无收盘涨跌停数据（需先行情更新或从云端恢复）'}
    target_date = str(target_date)[:10] if target_date else None
    if target_date:
        if target_date not in day_counts:
            return {'hint': f'{target_date} 无收盘涨跌停数据（请先行情更新或从云端恢复）'}
        dates = [d for d in dates_all if d <= target_date]
    else:
        dates = list(dates_all)

    today = dates[-1]
    total_days = len(dates)

    # 词条汇总：总次数、活跃日、最近出现、首次出现
    totals = Counter()
    active = Counter()
    last_seen = {}
    first_seen = {}
    for d in dates:
        for t, n in day_counts[d].items():
            totals[t] += n
            active[t] += 1
            last_seen[t] = d
            if t not in first_seen:
                first_seen[t] = d

    recent5_dates = dates[-5:]
    recent_set = set()
    for d in recent5_dates:
        recent_set.update(day_counts[d].keys())
    include = [t for t in totals if t in recent_set or totals[t] >= MIN_TOTAL]
    include_set = set(include)

    # 只对纳入词条保存逐日序列
    term_series = {t: {} for t in include}
    for d in dates:
        for t, n in day_counts[d].items():
            if t in include_set:
                term_series[t][d] = n

    today_limit = day_total.get(today, 0) or 0
    terms = []
    for t in include:
        smap = term_series[t]
        counts = [smap.get(d, 0) for d in dates]
        hist_peak = max(counts)
        peak_idx = counts.index(hist_peak)
        peak_date = dates[peak_idx]
        today_n = counts[-1]
        yest_n = counts[-2] if len(counts) >= 2 else 0
        last5 = sum(counts[-5:])
        prev5 = sum(counts[-10:-5]) if len(counts) >= 10 else sum(counts[:-5])
        last3 = sum(counts[-3:])
        prev3 = sum(counts[-6:-3]) if len(counts) >= 6 else 0
        prev4 = counts[-5:-1] if len(counts) >= 5 else counts[:-1]
        ratio = round(today_n / hist_peak * 100, 1) if hist_peak else 0.0
        stage = _judge_stage(today_n, hist_peak, yest_n, last5, prev5, last3, prev3, prev4)

        # 最长零出现（自词条首次出现至 as_of）
        try:
            first_idx = dates.index(first_seen[t])
        except ValueError:
            first_idx = 0
        longest_zero, cur_zero = 0, 0
        for c in counts[first_idx:]:
            if c == 0:
                cur_zero += 1
                if cur_zero > longest_zero:
                    longest_zero = cur_zero
            else:
                cur_zero = 0

        peak_day_total = day_total.get(peak_date, 0) or 0
        peak_share = round(hist_peak / peak_day_total * 100, 1) if peak_day_total else 0.0
        terms.append({
            'term': t,
            'stage': stage,
            'today': int(today_n),
            'today_share': round(today_n / today_limit * 100, 1) if today_limit else 0.0,
            'last5': int(last5),
            'prev5': int(prev5),
            'total': int(totals[t]),
            'active_days': int(active[t]),
            'hist_peak': int(hist_peak),
            'peak_date': peak_date,
            'peak_share': peak_share,
            'threshold75': round(hist_peak * 0.75, 1),
            'today_to_peak': ratio,
            'longest_zero': int(longest_zero),
            'last_active': last_seen[t],
            'peak_prev5': _index_ret(index_closes, dates, peak_idx - 5, peak_idx),
            'peak_after1': _index_ret(index_closes, dates, peak_idx, peak_idx + 1),
            'peak_after3': _index_ret(index_closes, dates, peak_idx, peak_idx + 3),
            'peak_after5': _index_ret(index_closes, dates, peak_idx, peak_idx + 5),
            'peak_after10': _index_ret(index_closes, dates, peak_idx, peak_idx + 10),
        })

    terms.sort(key=lambda x: (-x['last5'], -x['today'], -x['total'], x['term']))

    # 峰值复盘：历史总次数 Top20
    peak_review = sorted(terms, key=lambda x: (-x['total'], x['term']))[:TOP_REVIEW]
    peak_review = [
        {
            'term': x['term'], 'total': x['total'], 'active_days': x['active_days'],
            'hist_peak': x['hist_peak'], 'peak_date': x['peak_date'],
            'peak_share': x['peak_share'],
            'peak_prev5': x['peak_prev5'], 'peak_after1': x['peak_after1'],
            'peak_after3': x['peak_after3'], 'peak_after5': x['peak_after5'],
            'peak_after10': x['peak_after10'],
            'today': x['today'], 'today_to_peak': x['today_to_peak'],
        }
        for x in peak_review
    ]

    # 多题材共振高潮：当日 >=3 且达到历史峰值 75% 以上
    hot_terms = [
        {'term': x['term'], 'today': x['today'], 'hist_peak': x['hist_peak'],
         'today_to_peak': x['today_to_peak']}
        for x in terms if x['stage'] == '高潮'
    ]
    hot_terms.sort(key=lambda x: (-x['today'], -x['today_to_peak'], x['term']))

    stage_counts = {s: sum(1 for x in terms if x['stage'] == s) for s in STAGE_ORDER}

    # 单题材完整逐日序列（截至 as_of；前端按 60/90/120/全部 自行截取）
    focus_data = None
    if focus:
        focus = str(focus).strip()
        fcounts = [day_counts[d].get(focus, 0) for d in dates]
        f_peak = max(fcounts) if fcounts else 0
        f_stage = next((x['stage'] for x in terms if x['term'] == focus), None)
        focus_data = {
            'term': focus,
            'dates': list(dates),
            'counts': [int(v) for v in fcounts],
            'hist_peak': int(f_peak),
            'threshold75': round(f_peak * 0.75, 1),
            'today': int(fcounts[-1]) if fcounts else 0,
            'total': int(totals.get(focus, 0)),
            'stage': f_stage,
        }

    # 每日最高板（截至 as_of 全部交易日，取当日涨停股「连续涨停天数」最大值）
    mb_series = [int(day_max_board.get(d, 0)) for d in dates]
    mb_hist_max = max(mb_series) if mb_series else 0
    mb_peak_date = dates[mb_series.index(mb_hist_max)] if mb_series else ''
    max_board_data = {
        'dates': list(dates),
        'boards': mb_series,
        'leaders': [day_max_leaders.get(d, []) for d in dates],
        'today': mb_series[-1] if mb_series else 0,
        'hist_max': int(mb_hist_max),
        'peak_date': mb_peak_date,
    }

    return {
        'meta': {
            'as_of': today,
            'days': total_days,
            'date_range': [dates[0], dates[-1]],
            'today_total_limit': int(today_limit),
            'today_term_count': len(day_counts[today]),
            'included_terms': len(terms),
            'index_name': INDEX_NAME,
            'stage_order': STAGE_ORDER,
            'stage_counts': stage_counts,
            'resonance': {
                'is_resonance': len(hot_terms) >= 2,
                'hot_count': len(hot_terms),
                'hot_terms': hot_terms[:10],
            },
        },
        'terms': terms,
        'peak_review': peak_review,
        'focus': focus_data,
        'max_board': max_board_data,
    }