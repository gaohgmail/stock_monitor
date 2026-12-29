# -*- coding: utf-8 -*-
"""
合并脚本：同花顺数据自动下载与所属概念更新
适用环境：GitHub Actions / 本地自动化任务
优化：仅保存必要列，大幅减少CSV体积
"""

import os
import sys
import time
import random
import glob
import re
import gzip
import json
import shutil
import hashlib
import argparse
import pandas as pd

# 2026-12-22: 改用仓库内问财工具（wencai_toolkit：标准库客户端+node），不再依赖 PyPI 的 pywencai
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'wencai_toolkit'))
import wencai_compat as pywencai
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor

# =====================================================================
# --- 0. 全局路径与环境配置 ---
# =====================================================================

from modules.config import CONCEPT_PATH, CALENDAR_PATH, DOWNLOAD_CONFIGS,THS_DATA_ROOT, DATA_DIR
# =====================================================================
# --- I. 下载配置部分 (新增 keep_cols) ---
# =====================================================================
# 注意：pywencai 返回的列名可能包含 "code", "股票代码", "股票名称" 等
DOWNLOAD_CONFIGS = {
    '收盘数据': {
        'backup_dir': os.path.join(THS_DATA_ROOT, '收盘'),
        'max_threads': 2,
        'question_suffix': '所属行业',  # 只需要行业，问句简化
        'data_threshold': 3000, 
        'query_delay_range': (3, 6),
        # 只保留代码、名称和行业
        'keep_cols': ['股票代码', '股票简称', 'code', '股票名称', '所属同花顺行业']
    },
    '涨跌停数据': {
        'backup_dir': os.path.join(THS_DATA_ROOT, '涨停'),
        'max_threads': 4,
        'question_suffix': '涨跌停',
        'data_threshold': 0, 
        'query_delay_range': (3, 6),
        # 只保留代码、名称和原因
        'keep_cols': ['股票代码', '股票简称', 'code', '股票名称', '涨停原因类别']
    },
    '所属概念': {
        'backup_dir': os.path.join(THS_DATA_ROOT, '所属概念'),
        'max_threads': 2,
        'question_suffix': '所属概念',
        'data_threshold': 3000,
        'query_delay_range': (3, 6),
        # 只保留代码、名称和概念
        'keep_cols': ['股票代码', '股票简称', 'code', '股票名称', '所属概念']
    }
}

SCENARIO_ORDER = ['收盘数据', '涨跌停数据', '所属概念']

# =====================================================================
# --- II. 核心工具函数 ---
# =====================================================================

def get_beijing_now():
    utc_now = datetime.utcnow()
    return utc_now + timedelta(hours=8)

def get_closest_trade_date():
    print(f"📅 正在计算目标交易日...")
    if not os.path.exists(CALENDAR_PATH):
        print(f"❌ 错误：交易日历文件未找到: {CALENDAR_PATH}")
        return None
    try:
        jyrl = pd.read_csv(CALENDAR_PATH)
        if 'date' not in jyrl.columns:
             jyrl['date'] = pd.to_datetime(jyrl['trade_date']).dt.date
    except Exception as e:
        print(f"❌ 读取交易日历失败: {e}")
        return None

    now_date = get_beijing_now().date()
    filtered_trades = jyrl[jyrl['date'] <= now_date].sort_values(by='date', ascending=False)
    
    if filtered_trades.empty:
        return None
    
    target_date_str = filtered_trades.iloc[0]['trade_date']
    print(f"✅ 选定处理日期: {target_date_str}")
    return target_date_str

def format_code(code):
    if pd.isna(code): return ""
    s = str(code)
    res = re.findall(r'\d+', s)
    return res[0].zfill(6) if res else ""

# 已停用（2026-12-26）：数据搬到 HF 后空间够用，不再清理 30 天前的概念文件；调用处已注释，代码保留
def clean_old_files(backup_dir, keep_days=30):
    if not os.path.exists(backup_dir): return
    files = glob.glob(os.path.join(backup_dir, "*.csv"))
    files.sort(reverse=True) 
    if len(files) > keep_days:
        print(f"🧹 清理 {os.path.basename(backup_dir)}: 保留最新 {keep_days} 个")
        for f in files[keep_days:]:
            try: os.remove(f)
            except: pass

# =====================================================================
# --- III. 下载逻辑 (优化：列过滤) ---
# =====================================================================

def download_task(date, config_name, config):
    max_retries = 3 
    backup_dir = config['backup_dir']
    question_suffix = config['question_suffix']
    data_threshold = config['data_threshold']
    keep_cols = config.get('keep_cols', [])
    
    os.makedirs(backup_dir, exist_ok=True)
    date_chinese = f"{date[:4]}年{int(date[5:7])}月{int(date[8:10])}日"
    question = f'{date_chinese}{question_suffix}'
    save_path = os.path.join(backup_dir, f'{date}.csv')
    
    for retry in range(max_retries):
        try:
            time.sleep(random.uniform(*config['query_delay_range']))
            res = pywencai.get(question=question, loop=True)

            if res is None:
                print(f"  ⚠️ [{config_name}] 返回空，重试 {retry+1}")
                continue

            if len(res) < data_threshold:
                print(f"  ⚠️ [{config_name}] 数据少 ({len(res)})，重试 {retry+1}")
                continue

            # --- 关键修改：只保留需要的列 ---
            if keep_cols:
                # 找出 DataFrame 中存在的、且在保留列表中的列
                existing_cols = [c for c in keep_cols if c in res.columns]
                
                # 有时候 pywencai 返回的列名会有细微差别（比如"涨停原因类别"变成"涨停原因类别[20250101]"）
                # 这里做一个模糊匹配补充
                for col in res.columns:
                    for target in keep_cols:
                        if target in col and col not in existing_cols:
                            # 避免把 unrelated column 比如 '股票代码.1' 加进来
                            if len(col) < len(target) + 15: 
                                existing_cols.append(col)
                
                # 去重
                existing_cols = list(set(existing_cols))
                
                if existing_cols:
                    res = res[existing_cols]

            # 保存
            res.to_csv(save_path, index=False, encoding='utf-8-sig')
            print(f"  ✅ [{config_name}] 下载成功: {len(res)} 条")
            # 2026-12-26 起停用 30 天清理：数据仓搬到 HuggingFace（GAOH17/stock-monitor-data），空间充足，
            # 概念文件不再按 30 天删除、全部保留（函数 clean_old_files 保留，需要时取消注释即可恢复）
            # clean_old_files(backup_dir)
            return True

        except Exception as e:
            print(f"  ❌ [{config_name}] 异常: {str(e)[:50]}")
            time.sleep(5) 

    return False

def run_downloads(target_date):
    print(f"\n🚀 [第一步] 下载数据 ({target_date})...")
    success_count = 0
    with ThreadPoolExecutor(max_workers=1) as executor:
        futures = {}
        for name in SCENARIO_ORDER:
            config = DOWNLOAD_CONFIGS[name]
            futures[executor.submit(download_task, target_date, name, config)] = name
        for future in futures:
            if future.result(): success_count += 1
    return success_count > 0 

# =====================================================================
# --- III-B. 所属概念：单次触发内三趟下载 + 增量合表（2026-12-29） ---
# =====================================================================
# 背景：问财所属概念傍晚仍在变化，单趟可能缺股/缺概念/返回空。
# GitHub Actions 不能一天触发三次，所以一次 workflow 内：
#   第 1 趟下载 -> 等待 wait_minutes -> 第 2 趟 -> 等待 -> 第 3 趟
# 合表规则（对齐 CNB concepts.v3）：
#   - 按 code 取并集，只补不丢：旧有新缺 -> 保留旧值
#   - 都有：比较「概念非空 > 概念条数多 > 概念字符串更长」，取更优的一行；打平保留旧值
#   - 同条数但概念内容不同 -> 记冲突（保留旧值），写入 meta
#   - 单趟失败/行数不足 3000/异常 -> 跳过该趟，不影响之前已成功的趟
#   - 三趟全部失败 -> main 退出失败，不覆盖 HF 上已有数据
#   - 每趟原始未合表结果 gzip 留档 45 天；每日合并 {date}.csv、{date}_meta.json、最新正式文件长期保留
#   - 当日 meta JSON 记录每趟行数/md5/合并增量/冲突

# 2026-12-29 按用户澄清恢复：仅 raw/{date}/ 下每趟原始未合表 gzip 留档 45 天自动清理；
# 每日合并文件、meta 和 metadata/所属概念.csv 不在清理范围内，长期保留。
CONCEPT_RAW_KEEP_DAYS = 45
CONCEPT_RAW_DIR = 'raw'


def _md5_text(text):
    return hashlib.md5(text.encode('utf-8')).hexdigest()[:12]


def _clean_concept_value(v):
    if v is None:
        return ''
    s = str(v)
    if s.lower() in ('nan', 'none', 'null'):
        return ''
    return s.strip()


def _split_concepts(v):
    return [x.strip() for x in _clean_concept_value(v).split(';') if x.strip()]


def _concept_score(row):
    cs = _split_concepts(row.get('所属概念', ''))
    return (1 if cs else 0, len(cs), sum(len(x) for x in cs))


def _normalize_concept_df(res):
    """把问财返回的原始 DataFrame 规整为固定列，按 code 去重（同 code 取概念更全的一行）。"""
    if res is None or len(res) == 0:
        return pd.DataFrame(columns=['股票代码', '股票简称', '所属概念'])
    df = res.copy()
    if '代码' in df.columns and '股票代码' not in df.columns:
        df.rename(columns={'代码': '股票代码'}, inplace=True)
    if '股票名称' in df.columns and '股票简称' not in df.columns:
        df.rename(columns={'股票名称': '股票简称'}, inplace=True)
    concept_col = next((c for c in df.columns if c == '所属概念'), None)
    if concept_col is None:
        return pd.DataFrame(columns=['股票代码', '股票简称', '所属概念'])
    if '股票代码' not in df.columns:
        if 'code' not in df.columns:
            return pd.DataFrame(columns=['股票代码', '股票简称', '所属概念'])
        df['股票代码'] = df['code']
    if '股票简称' not in df.columns:
        df['股票简称'] = ''
    out = pd.DataFrame({
        '股票代码': df['股票代码'].apply(format_code),
        '股票简称': df['股票简称'].fillna('').astype(str).str.strip(),
        '所属概念': df[concept_col].apply(lambda x: ';'.join(_split_concepts(x))),
    })
    out = out[out['股票代码'] != ''].copy()
    if out.empty:
        return out
    out['_score'] = out.apply(lambda r: _concept_score(r), axis=1)
    out['_i'] = range(len(out))
    out = out.sort_values(['股票代码', '_score', '_i'], ascending=[True, False, True])
    out = out.drop_duplicates('股票代码', keep='first').drop(columns=['_score', '_i'])
    return out.reset_index(drop=True)


def download_concept_pass(target_date, pass_no=1):
    """单趟下载所属概念；内部最多重试 3 次，不足阈值/空/异常返回 None（不抛异常）。"""
    cfg = DOWNLOAD_CONFIGS['所属概念']
    backup_dir = cfg['backup_dir']
    threshold = cfg.get('data_threshold', 3000)
    delay_range = cfg.get('query_delay_range', (3, 6))
    date_chinese = f"{target_date[:4]}年{int(target_date[5:7])}月{int(target_date[8:10])}日"
    question = f'{date_chinese}所属概念'
    os.makedirs(backup_dir, exist_ok=True)
    last_err = ''
    for retry in range(1, 4):
        try:
            time.sleep(random.uniform(*delay_range))
            t0 = time.time()
            res = pywencai.get(question=question, loop=True)
            if res is None or len(res) == 0:
                last_err = '返回空'
                print(f"  ⚠️ [所属概念 第{pass_no}趟] 返回空，重试 {retry}/3")
                continue
            df = _normalize_concept_df(res)
            n = len(df)
            non_empty = int((df['所属概念'].str.len() > 0).sum()) if n else 0
            print(f"  [所属概念 第{pass_no}趟] 原始 {len(res)} 行 -> 规整 {n} 只 / 概念非空 {non_empty} / {time.time() - t0:.1f}s")
            if n < threshold:
                last_err = f'行数不足 {threshold}: {n}'
                print(f"  ⚠️ [所属概念 第{pass_no}趟] 数据少 ({n}<{threshold})，重试 {retry}/3")
                continue
            return df
        except Exception as e:
            last_err = f'{type(e).__name__}: {str(e)[:160]}'
            print(f"  ⚠️ [所属概念 第{pass_no}趟] 异常: {last_err}，重试 {retry}/3")
            time.sleep(5)
    print(f"  ❌ [所属概念 第{pass_no}趟] 3 次尝试均失败: {last_err}")
    return None


def merge_concept_df(old_df, new_df):
    """按 code 增量合表：只补不丢。返回 (merged_df, stats)。"""
    cols = ['股票代码', '股票简称', '所属概念']
    old_map = {}
    if old_df is not None and len(old_df):
        for _, r in old_df.iterrows():
            code = format_code(r.get('股票代码'))
            if code:
                old_map[code] = {
                    '股票代码': code,
                    '股票简称': _clean_concept_value(r.get('股票简称')),
                    '所属概念': ';'.join(_split_concepts(r.get('所属概念'))),
                }
    new_map = {}
    if new_df is not None and len(new_df):
        for _, r in new_df.iterrows():
            code = format_code(r.get('股票代码'))
            if code:
                new_map[code] = {
                    '股票代码': code,
                    '股票简称': _clean_concept_value(r.get('股票简称')),
                    '所属概念': ';'.join(_split_concepts(r.get('所属概念'))),
                }
    st = {
        'new_codes': 0, 'kept_old_missing_in_pass': 0, 'pass_empty_concepts': 0,
        'filled': 0, 'improved': 0, 'kept_old_better': 0, 'conflicts': 0,
        'conflict_codes': [], 'missing_codes': [],
    }
    merged = {}
    for code in sorted(set(old_map) | set(new_map)):
        a, b = old_map.get(code), new_map.get(code)
        if a is None:
            merged[code] = dict(b)
            st['new_codes'] += 1
            continue
        if b is None:
            merged[code] = dict(a)
            st['kept_old_missing_in_pass'] += 1
            if len(st['missing_codes']) < 20:
                st['missing_codes'].append(code)
            continue
        if not _split_concepts(b.get('所属概念', '')):
            st['pass_empty_concepts'] += 1
        sa, sb = _concept_score(a), _concept_score(b)
        if sa == sb:
            chosen = dict(a)
            if a.get('所属概念', '') != b.get('所属概念', '') and _split_concepts(a.get('所属概念', '')) and _split_concepts(b.get('所属概念', '')):
                st['conflicts'] += 1
                if len(st['conflict_codes']) < 20:
                    st['conflict_codes'].append(code)
            if not chosen.get('股票简称'):
                chosen['股票简称'] = b.get('股票简称', '')
        elif sb > sa:
            chosen = dict(b)
            if not chosen.get('股票简称'):
                chosen['股票简称'] = a.get('股票简称', '')
            if not _split_concepts(a.get('所属概念', '')):
                st['filled'] += 1
            st['improved'] += 1
        else:
            chosen = dict(a)
            if not chosen.get('股票简称'):
                chosen['股票简称'] = b.get('股票简称', '')
            st['kept_old_better'] += 1
        merged[code] = chosen
    rows = [merged[k] for k in sorted(merged)]
    return pd.DataFrame(rows, columns=cols), st


def _save_concept_raw(backup_dir, target_date, pass_no, now, df):
    day_dir = os.path.join(backup_dir, CONCEPT_RAW_DIR, target_date)
    os.makedirs(day_dir, exist_ok=True)
    fp = os.path.join(day_dir, f'{now.strftime("%H%M%S")}_{pass_no}.csv.gz')
    with gzip.open(fp, 'wt', encoding='utf-8-sig', newline='') as f:
        df.to_csv(f, index=False, columns=['股票代码', '股票简称', '所属概念'])
    return fp


def _cleanup_concept_raw(backup_dir, target_date):
    raw_root = os.path.join(backup_dir, CONCEPT_RAW_DIR)
    if not os.path.isdir(raw_root):
        return []
    try:
        cutoff = (datetime.strptime(target_date, '%Y-%m-%d') - timedelta(days=CONCEPT_RAW_KEEP_DAYS)).strftime('%Y-%m-%d')
    except Exception:
        return []
    removed = []
    for d in sorted(os.listdir(raw_root)):
        if len(d) == 10 and d < cutoff and d != target_date:
            shutil.rmtree(os.path.join(raw_root, d), ignore_errors=True)
            removed.append(d)
    return removed


def _wait_between_passes(minutes, pass_done, total_passes):
    if minutes is None or minutes <= 0 or pass_done >= total_passes:
        return
    sec = int(minutes * 60)
    end = time.time() + sec
    print(f"  ⏳ 第{pass_done}趟完成，等待 {minutes} 分钟后进行第{pass_done + 1}趟（自旋等待，期间正常输出心跳）", flush=True)
    while True:
        remain = end - time.time()
        if remain <= 0:
            break
        chunk = min(300, max(1, int(remain)))
        time.sleep(chunk)
        remain = int(end - time.time())
        if remain > 0:
            print(f"  ⏳ 等待中... 距第{pass_done + 1}趟还剩约 {remain // 60} 分 {remain % 60} 秒", flush=True)
    print(f"  ⏰ 等待结束，开始第{pass_done + 1}趟", flush=True)


def run_concept_passes(target_date, passes=3, wait_minutes=30):
    """一次触发内执行多趟所属概念下载 + 合表。返回 (成功趟数, 总趟数)。"""
    cfg = DOWNLOAD_CONFIGS['所属概念']
    backup_dir = cfg['backup_dir']
    os.makedirs(backup_dir, exist_ok=True)
    merged_path = os.path.join(backup_dir, f'{target_date}.csv')
    meta_path = os.path.join(backup_dir, f'{target_date}_meta.json')
    cols = ['股票代码', '股票简称', '所属概念']

    merged_df = pd.DataFrame(columns=cols)
    if os.path.isfile(merged_path):
        try:
            try:
                old = pd.read_csv(merged_path, encoding='gbk', dtype=str)
            except Exception:
                old = pd.read_csv(merged_path, encoding='utf-8-sig', dtype=str)
            if '代码' in old.columns and '股票代码' not in old.columns:
                old.rename(columns={'代码': '股票代码'}, inplace=True)
            if '股票名称' in old.columns and '股票简称' not in old.columns:
                old.rename(columns={'股票名称': '股票简称'}, inplace=True)
            if '所属概念' in old.columns:
                old['股票代码'] = old['股票代码'].apply(format_code)
                old['所属概念'] = old['所属概念'].fillna('').apply(lambda x: ';'.join(_split_concepts(x)))
                old['股票简称'] = old.get('股票简称', '').fillna('').astype(str)
                merged_df = old[cols].copy()
                print(f"  [所属概念] 读取当日已有合表 {len(merged_df)} 只作为底稿")
        except Exception as e:
            print(f"  ⚠️ 读取已有当日合表失败（忽略，从空底稿开始）: {e}")

    meta = {}
    if os.path.isfile(meta_path):
        try:
            meta = json.load(open(meta_path, encoding='utf-8'))
        except Exception:
            meta = {}
    meta.setdefault('date', target_date)
    meta['schema'] = 'concepts.github.v1'
    meta['cols'] = cols
    meta['query'] = f"{target_date[:4]}年{int(target_date[5:7])}月{int(target_date[8:10])}日所属概念"
    meta['rule'] = '同一次触发内多趟下载；按code并集，旧有新缺留旧；都有取 概念非空>条数多>概念更长；打平留旧并记冲突；单趟失败跳过；全失败不覆盖'
    meta['passes'] = meta.get('passes', [])

    valid = 0
    for i in range(1, passes + 1):
        now = get_beijing_now()
        print(f"\n🚀 [所属概念] 第 {i}/{passes} 趟开始 {now.strftime('%Y-%m-%d %H:%M:%S')}", flush=True)
        pass_start = time.time()
        df_pass = download_concept_pass(target_date, pass_no=i)
        if df_pass is None or len(df_pass) == 0:
            meta['passes'].append({
                'run_at': now.strftime('%Y-%m-%d %H:%M:%S'), 'pass': i, 'success': False,
                'elapsed_sec': round(time.time() - pass_start, 1), 'error': 'download_failed_or_empty',
            })
            with open(meta_path, 'w', encoding='utf-8') as f:
                json.dump(meta, f, ensure_ascii=False, indent=1)
            if i < passes:
                _wait_between_passes(wait_minutes, i, passes)
            continue

        raw_fp = None
        try:
            raw_fp = _save_concept_raw(backup_dir, target_date, i, now, df_pass)
        except Exception as e:
            print(f"  ⚠️ 保存第{i}趟原始留档失败（不影响合表）: {e}")
        pass_md5 = _md5_text(df_pass.to_csv(index=False))
        merged_df, st = merge_concept_df(merged_df, df_pass)
        merged_df.to_csv(merged_path, index=False, encoding='utf-8-sig')
        # 2026-12-29 恢复：仅清理 raw/<旧日期>/ 下超过 45 天的每趟原始 gzip；
        # 每日合并 {date}.csv、{date}_meta.json、metadata/所属概念.csv 长期保留，不在此函数清理范围内。
        try:
            old_raw = _cleanup_concept_raw(backup_dir, target_date)
            if old_raw:
                print(f"  🧹 清理超过 {CONCEPT_RAW_KEEP_DAYS} 天的原始留档: {', '.join(old_raw)}")
        except Exception as e:
            print(f"  ⚠️ 清理旧原始留档失败（忽略）: {e}")

        valid += 1
        with_concept = int((merged_df['所属概念'].str.len() > 0).sum())
        pass_non_empty = int((df_pass['所属概念'].str.len() > 0).sum())
        print(f"  ✅ [所属概念] 第{i}趟成功: {len(df_pass)} 只/概念非空 {pass_non_empty} md5={pass_md5}")
        print(f"  📦 合表后: {len(merged_df)} 只/概念非空 {with_concept} | 新增 {st['new_codes']} 补空 {st['filled']} "
              f"取更全 {st['improved']} 保留旧(本趟缺) {st['kept_old_missing_in_pass']} 保留旧(旧更全) {st['kept_old_better']} "
              f"本趟空概念 {st['pass_empty_concepts']} 冲突 {st['conflicts']}")
        meta['passes'].append({
            'run_at': now.strftime('%Y-%m-%d %H:%M:%S'), 'pass': i, 'success': True,
            'raw_file': os.path.relpath(raw_fp, backup_dir).replace('\\', '/') if raw_fp else '',
            'rows': len(df_pass), 'with_concepts': pass_non_empty, 'md5_pass': pass_md5,
            'elapsed_sec': round(time.time() - pass_start, 1), 'delta': st,
        })
        meta['merged'] = {
            'rows': len(merged_df), 'with_concepts': with_concept,
            'md5': _md5_text(merged_df.to_csv(index=False)),
        }
        meta['updated_at'] = get_beijing_now().strftime('%Y-%m-%d %H:%M:%S')
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
        if i < passes:
            _wait_between_passes(wait_minutes, i, passes)

    print(f"\n[所属概念] {passes} 趟结束：成功 {valid}/{passes} 趟；合表文件 {merged_path}")
    return valid, passes


def run_other_downloads(target_date):
    """下载所属概念以外的辅助数据（收盘行业/涨停原因）；失败不抛，沿用已有历史文件。"""
    names = [n for n in SCENARIO_ORDER if n != '所属概念']
    success = 0
    with ThreadPoolExecutor(max_workers=1) as executor:
        futs = {executor.submit(download_task, target_date, n, DOWNLOAD_CONFIGS[n]): n for n in names}
        for fut, n in futs.items():
            try:
                if fut.result():
                    success += 1
            except Exception as e:
                print(f"  ⚠️ [{n}] 下载异常（忽略，沿用历史文件）: {e}")
    return success


# =====================================================================
# --- IV. 数据合成逻辑 ---
# =====================================================================

def process_and_merge_files():
    print(f"\n🚀 [第二步] 合成 [所属概念.csv]...")
    daily_dir = DOWNLOAD_CONFIGS['所属概念']['backup_dir']
    closing_dir = DOWNLOAD_CONFIGS['收盘数据']['backup_dir']
    zt_dir = DOWNLOAD_CONFIGS['涨跌停数据']['backup_dir']

    # --- 1. 概念 ---
    # --- 1. 概念 ---
    c_list = []
    if os.path.exists(daily_dir):
        files = sorted(glob.glob(os.path.join(daily_dir, "*.csv")), reverse=True)[:10]
        for f in files:
            try:
                # 1. 读取数据
                try: df = pd.read_csv(f, encoding='gbk', dtype=str)
                except: df = pd.read_csv(f, encoding='utf-8-sig', dtype=str)
                
                # 2. 统一“股票代码”列名
                # 自动寻找包含'代码'字样的列，或者直接指定
                if '代码' in df.columns and '股票代码' not in df.columns:
                    df.rename(columns={'代码': '股票代码'}, inplace=True)
                
                # 3. 处理“股票简称” (如果不存在则填空，防止报错)
                if '股票简称' not in df.columns and '股票名称' not in df.columns:
                    df['股票简称'] = '' # 或者根据业务逻辑去其他文件找简称
                elif '股票名称' in df.columns:
                    df.rename(columns={'股票名称': '股票简称'}, inplace=True)
    
    # --- 关键修改点 3: 精确匹配“所属概念” ---
                # 排除掉“所属概念数量”，只找名字完全等于“所属概念”的列
                concept_col = next((c for c in df.columns if c == '所属概念'), None)
                
                if concept_col and '股票代码' in df.columns:
                    # 标准化列名
                    df.rename(columns={concept_col: '所属概念'}, inplace=True)
                    df['股票代码'] = df['股票代码'].apply(format_code)
                    df['file_date'] = os.path.basename(f)[:10]
                    
                    # 只选取存在的列，避免 KeyError
                    available_cols = [c for c in ['股票代码', '股票简称', '所属概念', 'file_date'] if c in df.columns]
                    c_list.append(df[available_cols])
                    
            except Exception as e:
                print(f"⚠️ 处理文件 {os.path.basename(f)} 时出错: {e}") # 建议打印错误，方便调试
                pass

    # 合并多日文件：最新文件优先；但最新文件某只股票概念为空时，用较旧文件里的非空概念兜底
    if not c_list:
        try:
            if os.path.isfile(CONCEPT_PATH):
                old = pd.read_csv(CONCEPT_PATH, encoding='utf-8-sig', dtype=str)
                old['股票代码'] = old['股票代码'].apply(format_code)
                old['file_date'] = '0000-00-00_old_final'
                c_list.append(old[['股票代码', '股票简称', '所属概念', 'file_date']])
                print("  ⚠️ 无概念日文件，兜底读取上一版 metadata/所属概念.csv")
        except Exception as e:
            print(f"  ⚠️ 读取上一版 所属概念.csv 失败: {e}")
    if not c_list:
        raise RuntimeError("没有可用的所属概念数据（当日与历史均缺失）")
    df_c_raw = pd.concat(c_list, ignore_index=True)
    df_c_raw['所属概念'] = df_c_raw['所属概念'].fillna('').astype(str)
    df_c_raw['股票简称'] = df_c_raw.get('股票简称', '').fillna('').astype(str)
    df_c_raw['_has'] = df_c_raw['所属概念'].str.strip().str.len() > 0
    df_c_raw = df_c_raw.sort_values(by=['股票代码', 'file_date'], ascending=[True, False])
    latest = df_c_raw.drop_duplicates('股票代码', keep='first').set_index('股票代码')
    non_empty_old = df_c_raw[df_c_raw['_has']].drop_duplicates('股票代码', keep='first').set_index('股票代码')
    for code, row in non_empty_old.iterrows():
        if code in latest.index and not str(latest.at[code, '所属概念']).strip():
            latest.at[code, '所属概念'] = row['所属概念']
            if not str(latest.at[code, '股票简称']).strip():
                latest.at[code, '股票简称'] = row['股票简称']
    df_c = latest.reset_index()[['股票代码', '股票简称', '所属概念']]
    
    # --- 2. 行业 ---
    df_i = pd.DataFrame()
    if os.path.exists(closing_dir):
        files = sorted(glob.glob(os.path.join(closing_dir, "*.csv")), reverse=True)[:5]
        i_list = []
        for f in files:
            try:
                try: df = pd.read_csv(f, encoding='gbk', dtype=str)
                except: df = pd.read_csv(f, encoding='utf-8-sig', dtype=str)
                
                df.rename(columns={'代码': '股票代码'}, inplace=True)
                ind_col = next((c for c in df.columns if '所属同花顺行业' in c), None)
                
                if ind_col:
                    df.rename(columns={ind_col: '所属行业'}, inplace=True)
                    df['股票代码'] = df['股票代码'].apply(format_code)
                    df['file_date'] = os.path.basename(f)[:10]
                    df['所属行业'] = df['所属行业'].fillna('').astype(str).str.strip()
                    df = df[df['所属行业'] != '']
                    i_list.append(df[['股票代码', '所属行业', 'file_date']])
            except: pass
        if i_list:
            df_i = pd.concat(i_list).sort_values(by=['file_date'], ascending=False).drop_duplicates('股票代码')

    # --- 3. 涨停原因 ---
    # 2026-12-29 改版：历史涨停原因改为从全历史 data/raw/YYYY-MM-DD_收盘涨跌停.csv 汇总（覆盖全部历史），
    # 不再仅取同花顺涨停最近 30 个文件（此前只有约 1185 只有记录，实际全历史有 3736 只）。
    # 同花顺涨停文件保留为 raw 缺失时的兜底。
    reason_dict = {}
    raw_files = sorted(glob.glob(os.path.join(str(DATA_DIR), '*_收盘涨跌停.csv')))
    for f in raw_files:
        try:
            try: df = pd.read_csv(f, encoding='utf-8-sig', dtype=str)
            except: df = pd.read_csv(f, encoding='gbk', dtype=str)
            col_code = next((c for c in ['股票代码', 'code', '代码'] if c in df.columns), None)
            if not col_code or '涨停原因类别' not in df.columns:
                continue
            if '涨跌停' in df.columns:
                df = df[df['涨跌停'].astype(str).str.strip() == '涨停']
            for _, row in df.iterrows():
                code = format_code(row[col_code])
                reason = str(row.get('涨停原因类别', ''))
                if reason and reason not in ['nan', 'None', '-']:
                    parts = [p.strip() for p in reason.replace('＋', '+').split('+') if p.strip()]
                    if code not in reason_dict:
                        reason_dict[code] = []
                    reason_dict[code].extend(parts)
        except Exception:
            pass
    if os.path.exists(zt_dir):
        files = sorted(glob.glob(os.path.join(zt_dir, "*.csv")), reverse=True)[:30]
        for f in files:
            try:
                try: df = pd.read_csv(f, encoding='gbk', dtype=str)
                except: df = pd.read_csv(f, encoding='utf-8-sig', dtype=str)
                col_code = next((c for c in ['code', '股票代码', '代码'] if c in df.columns), None)
                reason_cols = [c for c in df.columns if '涨停原因类别' in c]
                if col_code and reason_cols:
                    for _, row in df.iterrows():
                        code = format_code(row[col_code])
                        if code in reason_dict:
                            continue  # raw 全历史已有记录，不重复拼接
                        reason = str(row[reason_cols[0]])
                        if reason and reason not in ['nan', 'None', '-']:
                            parts = [p.strip() for p in reason.split('+') if p.strip()]
                            if code not in reason_dict: reason_dict[code] = []
                            reason_dict[code].extend(parts)
            except Exception: pass

    processed_reasons = {k: "+".join(list(dict.fromkeys(v))) for k, v in reason_dict.items()}

    # --- 4. 合并 ---
    print("  🔄 执行合并...")
    if not df_i.empty:
        final_df = pd.merge(df_c[['股票代码', '股票简称', '所属概念']], 
                            df_i[['股票代码', '所属行业']], 
                            on='股票代码', how='left')
    else:
        final_df = df_c[['股票代码', '股票简称', '所属概念']].copy()
        final_df['所属行业'] = ''

    final_df['历史涨停原因类别'] = final_df['股票代码'].map(processed_reasons).fillna('')
    final_df['code'] = final_df['股票代码']

    # 兜底：简称/行业为空时，用上一版正式文件补
    try:
        if os.path.isfile(CONCEPT_PATH):
            old = pd.read_csv(CONCEPT_PATH, encoding='utf-8-sig', dtype=str)
            old['股票代码'] = old['股票代码'].apply(format_code)
            old_map = old.drop_duplicates('股票代码').set_index('股票代码')
            for i, r in final_df.iterrows():
                code = r['股票代码']
                if code in old_map.index:
                    if not str(r.get('股票简称', '') or '').strip() and '股票简称' in old_map.columns:
                        v = old_map.at[code, '股票简称']
                        if isinstance(v, str):
                            final_df.at[i, '股票简称'] = v
                    if not str(r.get('所属行业', '') or '').strip() and '所属行业' in old_map.columns:
                        v = old_map.at[code, '所属行业']
                        if isinstance(v, str) and v.strip():
                            final_df.at[i, '所属行业'] = v
    except Exception as e:
        print(f"  ⚠️ 旧正式文件兜底补简称/行业失败（忽略）: {e}")

    cols = ['股票代码', '股票简称', '所属概念', '历史涨停原因类别', '所属行业', 'code']
    for c in cols:
        if c not in final_df.columns: final_df[c] = ''
    final_df = final_df[cols]

    os.makedirs(os.path.dirname(CONCEPT_PATH), exist_ok=True)
    final_df.to_csv(CONCEPT_PATH, index=False, encoding='utf-8-sig')
    print(f"✅ 更新成功: {len(final_df)} 条")

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--concept-passes', type=int, default=int(os.environ.get('CONCEPT_PASSES', '3')))
    ap.add_argument('--concept-wait-minutes', type=float, default=float(os.environ.get('CONCEPT_WAIT_MINUTES', '30')))
    args = ap.parse_args()
    passes = max(1, args.concept_passes)
    wait_minutes = max(0.0, args.concept_wait_minutes)

    target_date = get_closest_trade_date()
    if not target_date:
        print("❌ 无法确定目标交易日，退出（不覆盖已有数据）")
        sys.exit(1)

    print(f"\n🚀 [第一步] 下载辅助数据（收盘行业/涨停原因）...")
    other_ok = run_other_downloads(target_date)
    print(f"[辅助数据] 成功 {other_ok}/2（失败项沿用历史文件）")

    print(f"\n🚀 [所属概念] 本次触发内计划下载 {passes} 趟，每趟间隔 {wait_minutes:g} 分钟...")
    valid, total = run_concept_passes(target_date, passes=passes, wait_minutes=wait_minutes)
    if valid <= 0:
        print(f"❌ 所属概念 {total} 趟全部失败，保留已有数据不覆盖，退出失败以便钉钉告警")
        sys.exit(1)

    process_and_merge_files()
