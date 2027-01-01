# -*- coding: utf-8 -*-
"""
全市场题材结构与主线判定（移植自 CNB 旧仓 v3.8 compute/subthemes.py）
对应方法论：CNB a-share-monitor/analysis/全市场题材结构与主线判定法.md

读 raw 收盘涨跌停 CSV 的东财「涨停原因类别」，按 9 大类 / 22 小类归类，输出：
大类汇总、小类按日矩阵、主线四条件、梯队厚度与代表票、横切温度计、当日涨跌停词频。

口径：
  main        主因互斥（默认，正式主表）：一票只归一类，可叫「涨停家数」
  top2_dedup  前两原因·同小类去重（校验口径）：语义为「题材命中次数」
  full_terms  全词条·每票每大类去重（仅用于验证泛催化属横切标签）

数据读取走 tools.utils.safe_read_csv（本地缺失时自动从 HF 公开仓拉取），
窗口用到的历史涨跌停文件会在首次访问时按需下载并落盘缓存。

新题材与规则维护说明：
  1. 大类汇总不需要每日人工维护：每天行情更新后，按下方 SUBS 静态规则自动归类，
     每日只需正常更新行情/涨跌停数据。
  2. 新题材发现：未命中 SUBS 的涨停原因会进入 analyze()['unclassified'] 未归类榜；
     单日 ≥ UNCLASS_TODAY_MIN 只，或窗口内活跃 ≥ UNCLASS_DAYS_MIN 日且累计
     ≥ UNCLASS_WINDOW_MIN 例，标为「候选新题材」，仅提示，不计入大类汇总和主线四条件。
  3. 确认新题材后：在 SUBS 中新增 (小类, 大类, 正则)；新规则应放在已有泛规则之前，
     避免被「化工/材料/涨价」「AI应用」等旧规则抢先匹配。新题材优先挂现有大类，
     确属独立产业线再新增大类；横切标签不参与主线判定时需同时加入 CROSS_BIGS。
  4. 改完 SUBS 后检查 analyze()['meta']['coverage'] 是否提升、四条件结果是否正常。
"""
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

import pandas as pd

from tools.config import DATA_DIR, CALENDAR_PATH
from tools.utils import safe_read_csv


def _bj_today():
    return datetime.now(timezone(timedelta(hours=8))).date()


def _raw_limit_files():
    """本地 + HF 远端 raw 目录下所有 `*_收盘涨跌停.csv` 文件名（升序）。"""
    names = set()
    try:
        if DATA_DIR.is_dir():
            for f in DATA_DIR.glob('*_收盘涨跌停.csv'):
                names.add(f.name)
    except Exception:
        pass
    try:
        from tools.hf_sync import ensure_raw_glob
        for name in ensure_raw_glob('*_收盘涨跌停.csv'):
            names.add(name)
    except Exception:
        pass
    return sorted(n for n in names if len(n) > 10 and n[4] == '-')


# 全市场互斥分类：产业题材优先，事件/主题标签/泛催化兜底
# (小类, 大类, 正则) —— 大类由小类绑定带出，不单独写大类规则
SUBS = [
    # ===== 科技线 =====
    ('机器人/灵巧手/人形', '科技', r'机器人|灵巧手|人形|减速器|丝杠|伺服|空心杯|关节轴承|外骨骼|具身|执行器|谐波|精密传动|关节模组|电机轴|间接持股宇树'),
    ('量子/网安/密码/信创', '科技', r'量子|网络安全|数据安全|AI安全|密码|信创|数据要素|国产操作系统|EDR|数据确权|数字货币|数字身份'),
    ('算力/AI硬件', '科技', r'算力|数据中心|液冷|昇腾|英伟达|智算|IDC|光模块|光通信|CPO|服务器|海缆|HVDC|PCB|空间数智化'),
    ('半导体/芯片', '科技', r'芯片|半导体|存储|晶圆|硅片|先进封装|EDA|光刻|HBM|碳化硅|功率半导体'),
    ('AI端侧/应用', '科技', r'DeepSeek|AI医疗|AI应用|端侧AI|AI眼镜|AI金融|AI营销|AI智能体|AI大模型|多模态|智能体|AI玩具|AIPC|AI PC|AI手机|大模型投资|JEPA|星闪|鸿蒙'),
    ('智驾/汽车电子', '科技', r'智能驾驶|汽车电子|汽车零部件|汽车整车|自动驾驶|车路协同|毫米波|域控制器|特斯拉|氢能汽车|车路云'),
    ('商业航天/卫星', '科技', r'商业航天|卫星|北斗|火箭|珠海航展|航空发动机|军工'),
    ('消费电子/果链', '科技', r'消费电子|果链|折叠屏|苹果概念|AR眼镜|VR|MR|智能音箱'),
    ('低空经济', '科技', r'低空|无人机|eVTOL'),
    # ===== 消费线 =====
    ('食品饮料/餐饮', '消费', r'"羊"字辈|羊字辈|中华老字号|复合调味品|乳业|休闲食品|水产加工|烘焙食品|沙县小吃|餐饮|调味|预制菜|白酒|啤酒|食品|饮料|豆制品|鳗鱼|生猪养殖|卷烟纸|新型烟草|烟标|烟草'),
    ('零售/百货/消费', '消费', r'大消费|百货零售|零售|小家电|户外用品|跨境电商|免税|电商|潮玩'),
    ('文旅/海南/体育', '消费', r'冰雪旅游|文旅产业|体育产业|海南自贸|旅游|酒店|影视|综艺|IP经济|IP文创|盲盒|短剧|传媒|游戏|数字营销|教育|职业教育|喜羊羊|羊年IP'),
    # ===== 医药线 =====
    ('医药/生物/合成生物', '医药', r'创新药|合成生物|大健康|医药|生物|中药|医疗器械|疫苗|CXO|仿制药|脑机接口|CRO|基因修饰|AI制药|流感用药|医疗服务'),
    # ===== 周期/能源/材料 =====
    ('光伏/锂电/固态/氢能', '周期能源', r'固态电池|光伏|氢能|锂电|钠离子|钙钛矿|多晶硅|负极|粘结剂|储能|风电|BIPV|盐湖提锂|锂矿'),
    ('化工/材料/涨价', '周期能源', r'吡啶碱|鱼粉涨价|化工|涨价|材料|玻璃|纯碱|煤炭|有色|稀土|钢铁|油气|磷化工|氟化工|焦炭|烯烃|石油树脂|聚丙烯|锑银矿|水电|高空风能'),
    ('电力/公用/电网', '周期能源', r'热电联产|电力|水务|固废处理|电网设备|燃气|环保|供水|核电|地下管网|塑料管道'),
    # ===== 制造/装备 =====
    ('专用设备/精密制造', '制造装备', r'精密结构件|冶金装备|专业照明|海洋工程照明|海洋工程|低温储藏玻璃门体|装备|机械|机床|工程机械|仪器|仪表|船舶|家居五金|造纸|产能扩张|输送带'),
    # ===== 地产/基建/交通 =====
    ('房地产/基建/交通', '地产基建', r'房地产开发|房地产|工程施工|基建|机场通航|机场|建筑|水泥|装修|装饰|建材|交通|瓷砖卫浴|物业|汽车物流'),
    # ===== 主题标签 / 事件 / 泛催化（兜底） =====
    ('羊字辈/生肖IP', '主题标签', r'"羊"字辈|羊字辈|羊年IP|喜羊羊'),
    ('并购重组/实控人/ST摘帽', '事件驱动', r'拟收购|注资|实控人|控股权变更|并购重组|股权转让|协议转让|债务豁免|摘帽|重整投资|股权收购|资产出售|收购|公司债融资|可转债|司法拍卖|资金占用'),
    ('国企改革/地方国资', '泛催化', r'国企改革|央企|北京国资|青岛国资|大连国资|佛山国资|深圳国资|湖南国资|金华国资|国资|国企'),
    ('回购/增持/业绩/次新', '泛催化', r'回购|股权激励|控股股东增持|三季报|政府补助|次新股|分红|高股息|外销|海外基地|海外拓展|董事会换届'),
]

SMAP = {n: (n, b) for n, b, _ in SUBS}
SPLIT = re.compile(r'[+＋、,，;；/|]')
THERMOMETERS = [
    ('羊字辈', r'羊'),
    ('国企/央企/地方国资', r'国资|国企|央企'),
    ('回购/增持', r'回购|增持'),
    ('三季报/业绩', r'三季报|业绩|扭亏|增长'),
    ('并购/股权', r'收购|重组|股权|转让|注资|实控人|债务豁免'),
    ('ST/*ST', r'ST'),
]

# 展示时拆成 7 个主大类（产业+事件）+ 2 个横切标签（不参与主线判定）
CROSS_BIGS = {'泛催化', '主题标签'}

# 主线四条件阈值：当日该小类占全场涨停比例不低于 20%
MAIN_SHARE_MIN = 20.0

# 未归类 / 候选新题材提示阈值（只做提示，不改变分类结果和主线判定）
UNCLASS_TODAY_MIN = 5     # 单日某未归类词条出现 ≥5 只
UNCLASS_WINDOW_MIN = 8    # 或窗口内累计 ≥8 例
UNCLASS_DAYS_MIN = 2      # 且窗口内活跃 ≥2 个交易日

DEFAULT_WINDOW = 10

_MODES = {
    'main': '主口径·主因互斥',
    'top2_dedup': '校验口径·前两原因去重',
    'full_terms': '全词条·每票每类去重',
}


def classify_main(s):
    """主因互斥：第一段命中即返回；否则整条原因兜底；仍无命中返回空。"""
    s = str(s or '')
    first = SPLIT.split(s)[0].strip()
    for name, big, pat in SUBS:
        if re.search(pat, first, re.I):
            return name, big
    for name, big, pat in SUBS:
        if re.search(pat, s, re.I):
            return name, big
    return None, None


def classify_terms(s, max_terms=None, dedup_sub=True):
    """返回 [(小类, 大类, 词条)]；max_terms 限制词条数，dedup_sub 同票同小类去重。"""
    terms = [t.strip() for t in SPLIT.split(str(s or '')) if t.strip()]
    if max_terms:
        terms = terms[:max_terms]
    hits, seen = [], set()
    for t in terms:
        for name, big, pat in SUBS:
            if re.search(pat, t, re.I):
                if not (dedup_sub and name in seen):
                    seen.add(name)
                    hits.append((name, big, t))
                break  # 每个词条按规则优先级取首条命中
    return hits


def available_dates(limit=250):
    """交易日历中 <= 今天 的日期（倒序，截取最近 limit 个），标记是否有收盘涨跌停数据。
    起始不早于 raw 最早的收盘涨跌停文件日期，避免列出无数据的历史年份。"""
    today = _bj_today().strftime('%Y-%m-%d')
    cal_dates = []
    cal_df = safe_read_csv(CALENDAR_PATH)
    if not cal_df.empty:
        col = cal_df.columns[0]
        for s in cal_df[col].astype(str):
            s = s.strip()[:10]
            if len(s) == 10 and s[4] == '-' and s <= today:
                cal_dates.append(s)
    files = set(n[:10] for n in _raw_limit_files())
    if files:
        earliest = min(files)
        cal_dates = [d for d in cal_dates if d >= earliest]
    merged = sorted(set(cal_dates) | files, reverse=True)[:limit]
    return [{'date': d, 'has_limit': d in files} for d in merged]


def _load_base(dates):
    """读取窗口内每日涨停行，返回长表（date/c6/name/lbc/reason）。"""
    frames = []
    for d in dates:
        df = safe_read_csv(DATA_DIR / f'{d}_收盘涨跌停.csv')
        if df is None or df.empty:
            continue
        df = df.copy()
        df.columns = [str(c).strip() for c in df.columns]
        if '涨跌停' not in df.columns or '涨停原因类别' not in df.columns:
            continue
        zt = df[df['涨跌停'].astype(str).str.strip() == '涨停'].copy()
        if zt.empty:
            continue
        if '股票代码' in zt.columns:
            zt['c6'] = zt['股票代码'].astype(str).str.extract(r'(\d{6})')[0].fillna('')
        else:
            zt['c6'] = ''
        if '连续涨停天数' in zt.columns:
            zt['lbc'] = pd.to_numeric(zt['连续涨停天数'], errors='coerce').fillna(1)
        else:
            zt['lbc'] = 1.0
        if '股票简称' not in zt.columns:
            zt['股票简称'] = ''
        zt['涨停原因类别'] = zt['涨停原因类别'].fillna('').astype(str)
        zt['股票简称'] = zt['股票简称'].fillna('').astype(str).str.strip()
        zt['date'] = d
        frames.append(zt[['date', 'c6', '股票简称', 'lbc', '涨停原因类别']])
    if not frames:
        return pd.DataFrame(columns=['date', 'c6', '股票简称', 'lbc', '涨停原因类别'])
    return pd.concat(frames, ignore_index=True)


def _build_rows(base, mode):
    """按口径把涨停行展开为归类行列表。"""
    rows = []
    recs = base.to_dict('records')
    if mode == 'main':
        for r in recs:
            sub, big = classify_main(r['涨停原因类别'])
            rows.append({
                'date': r['date'], 'c6': r['c6'], 'name': r['股票简称'],
                'lbc': int(r['lbc']), 'sub': sub, 'big': big,
                'reason': r['涨停原因类别'],
            })
        return rows
    if mode == 'top2_dedup':
        for r in recs:
            hs = classify_terms(r['涨停原因类别'], max_terms=2, dedup_sub=True)
            for n, b, _t in hs:
                rows.append({
                    'date': r['date'], 'c6': r['c6'], 'name': r['股票简称'],
                    'lbc': int(r['lbc']), 'sub': n, 'big': b,
                    'reason': r['涨停原因类别'],
                })
        return rows
    if mode == 'full_terms':
        for r in recs:
            for b in set(b for n, b, _t in classify_terms(r['涨停原因类别'], dedup_sub=True)):
                rows.append({
                    'date': r['date'], 'c6': r['c6'], 'name': r['股票简称'],
                    'lbc': int(r['lbc']), 'sub': None, 'big': b,
                    'reason': r['涨停原因类别'],
                })
        return rows
    raise ValueError(f'unknown mode: {mode}')


def analyze(target_date=None, window=DEFAULT_WINDOW, mode='main'):
    """对截至 target_date 的最近 window 个有数据交易日做题材结构与主线判定，返回纯 JSON 可序列化 dict。"""
    files = _raw_limit_files()
    all_dates = [f[:10] for f in files]
    if not all_dates:
        return {'hint': '无收盘涨跌停数据（需先行情更新或从云效恢复）'}

    target_date = str(target_date)[:10] if target_date else None
    if target_date:
        if target_date not in all_dates:
            return {'hint': f'{target_date} 无收盘涨跌停数据（请先行情更新或从云效恢复）'}
        dates = [d for d in all_dates if d <= target_date][-window:]
    else:
        dates = all_dates[-window:]

    lastd = dates[-1]
    base = _load_base(dates)
    if base.empty:
        return {'hint': f'{lastd} 窗口内无涨停数据'}

    rows = _build_rows(base, mode)
    base_total = int(len(base))
    today_total = int((base['date'] == lastd).sum())
    dedup_stocks = int(base['c6'].nunique())
    hit = [r for r in rows if r['big']]
    classified_rows = len(hit)

    # ---------- 未归类 / 候选新题材 ----------
    unclassified = {
        'rows': 0, 'today_rows': 0, 'today_share': 0.0,
        'unique_terms': 0, 'terms': [], 'candidates': [],
        'rules': {
            'today_min': UNCLASS_TODAY_MIN,
            'window_min': UNCLASS_WINDOW_MIN,
            'days_min': UNCLASS_DAYS_MIN,
        },
    }
    if mode == 'main':
        un_rows = [r for r in rows if not r['big']]
        term_stats = {}
        for r in un_rows:
            terms = []
            for t in SPLIT.split(str(r['reason'] or '')):
                t = t.strip()
                if t and t not in terms:
                    terms.append(t)
            for t in terms:
                st = term_stats.setdefault(t, {
                    'term': t, 'today': 0, 'window': 0,
                    'days': set(), 'today_stocks': [],
                })
                st['window'] += 1
                st['days'].add(r['date'])
                if r['date'] == lastd:
                    st['today'] += 1
                    if r['name'] not in st['today_stocks']:
                        st['today_stocks'].append(r['name'])
        terms_out = []
        for st in term_stats.values():
            days = len(st['days'])
            by_today = st['today'] >= UNCLASS_TODAY_MIN
            by_persist = days >= UNCLASS_DAYS_MIN and st['window'] >= UNCLASS_WINDOW_MIN
            candidate = bool(by_today or by_persist)
            if by_today:
                flag = f'今日{st["today"]}只≥{UNCLASS_TODAY_MIN}'
            elif by_persist:
                flag = f'窗口{st["window"]}例·活跃{days}日'
            else:
                flag = ''
            terms_out.append({
                'term': st['term'],
                'today': int(st['today']),
                'window': int(st['window']),
                'days': int(days),
                'candidate': candidate,
                'flag': flag,
                'today_stocks': st['today_stocks'][:5],
            })
        terms_out.sort(key=lambda x: (
            not x['candidate'], -x['today'], -x['window'], -x['days'], x['term'],
        ))
        today_un_rows = sum(1 for r in un_rows if r['date'] == lastd)
        unclassified = {
            'rows': int(len(un_rows)),
            'today_rows': int(today_un_rows),
            'today_share': round(today_un_rows / today_total * 100, 1) if today_total else 0.0,
            'unique_terms': int(len(term_stats)),
            'terms': terms_out[:50],
            'candidates': [x for x in terms_out if x['candidate']][:10],
            'rules': {
                'today_min': UNCLASS_TODAY_MIN,
                'window_min': UNCLASS_WINDOW_MIN,
                'days_min': UNCLASS_DAYS_MIN,
            },
        }

    # ---------- 大类汇总 ----------
    big_stats = {}
    for r in hit:
        b = r['big']
        st = big_stats.setdefault(b, {'count': 0, 'two_plus': 0, 'max_board': 0, 'days': set(), 'today': 0})
        st['count'] += 1
        if r['lbc'] >= 2:
            st['two_plus'] += 1
        if r['lbc'] > st['max_board']:
            st['max_board'] = r['lbc']
        st['days'].add(r['date'])
        if r['date'] == lastd:
            st['today'] += 1

    bigs_all = []
    for b, st in big_stats.items():
        bigs_all.append({
            'big': b,
            'count': st['count'],
            'share': round(st['count'] / base_total * 100, 1) if base_total else 0.0,
            'two_plus': st['two_plus'],
            'max_board': st['max_board'],
            'active_days': len(st['days']),
            'today': st['today'],
            'cross': b in CROSS_BIGS,
        })
    bigs_all.sort(key=lambda x: (-x['count'], x['big']))
    bigs = [x for x in bigs_all if not x['cross']]
    cross_bigs = [x for x in bigs_all if x['cross']]

    # ---------- 小类按日矩阵 / 主线四条件 / 梯队厚度 ----------
    subs_out = []
    mainline_names = []
    if mode != 'full_terms':
        sub_stats = {}
        for r in hit:
            sub = r['sub']
            if not sub:
                continue
            st = sub_stats.setdefault(sub, {
                'sub': sub, 'big': r['big'], 'total': 0, 'two_plus': 0, 'max_board': 0,
                'day_map': {d: 0 for d in dates}, 'date_max_board': {},
                'leaders': [], 'today_stocks': [],
            })
            st['total'] += 1
            st['day_map'][r['date']] = st['day_map'].get(r['date'], 0) + 1
            if r['lbc'] >= 2:
                st['two_plus'] += 1
                st['leaders'].append({'name': r['name'], 'lbc': r['lbc'], 'date': r['date']})
            if r['lbc'] > st['max_board']:
                st['max_board'] = r['lbc']
            if r['lbc'] > st['date_max_board'].get(r['date'], 0):
                st['date_max_board'][r['date']] = r['lbc']
            if r['date'] == lastd:
                st['today_stocks'].append({'name': r['name'], 'lbc': r['lbc'], 'code': r['c6']})

        subs_sorted = sorted(
            sub_stats.values(),
            key=lambda x: (-x['total'], -x['day_map'].get(lastd, 0), x['sub']),
        )
        for st in subs_sorted:
            day_counts = [int(st['day_map'].get(d, 0)) for d in dates]
            active_days = sum(1 for c in day_counts if c > 0)
            today_count = int(st['day_map'].get(lastd, 0))
            today_share = round(today_count / today_total * 100, 1) if today_total else 0.0
            today_max_board = int(st['date_max_board'].get(lastd, 0))
            item = {
                'sub': st['sub'],
                'big': st['big'],
                'total': int(st['total']),
                'two_plus': int(st['two_plus']),
                'max_board': int(st['max_board']),
                'today_max_board': today_max_board,
                'active_days': int(active_days),
                'today': today_count,
                'today_share': today_share,
                'days': day_counts,
            }
            if mode == 'main':
                thickness_rank = 1 + sum(1 for o in subs_sorted if o['total'] > st['total'])
                cond = {
                    'thickness': thickness_rank == 1,
                    'activity': active_days == len(dates),
                    'height': st['two_plus'] >= 1 and st['max_board'] >= 2,
                    'share': today_share >= MAIN_SHARE_MIN,
                }
                is_main = all(cond.values())
                leaders = sorted(st['leaders'], key=lambda x: (-x['lbc'], x['date']))[:10]
                # 当日最高板代表若未进前 10，也补进连板代表，确保「当日最高」可见
                if today_max_board >= 2:
                    for x in st['leaders']:
                        if x['date'] == lastd and x['lbc'] == today_max_board and x not in leaders:
                            leaders.append(x)
                item.update({
                    'thickness_rank': int(thickness_rank),
                    'conditions': cond,
                    'pass_count': int(sum(1 for v in cond.values() if v)),
                    'mainline': bool(is_main),
                    'leaders': leaders,
                    'today_stocks': sorted(st['today_stocks'], key=lambda x: (-x['lbc'], x['name'])),
                })
                if is_main:
                    mainline_names.append(st['sub'])
            else:
                # 校验口径不参与主线排序，仅给矩阵/命中数
                item['leaders'] = []
                item['today_stocks'] = []
            subs_out.append(item)

    # ---------- 横切温度计 ----------
    base_recs = base.to_dict('records')
    thermos = []
    for label, pat in THERMOMETERS:
        col = '股票简称' if label.startswith('ST') else '涨停原因类别'
        day_map = {d: 0 for d in dates}
        total = 0
        today_n = 0
        for rec in base_recs:
            txt = str(rec.get(col) or '')
            if txt and re.search(pat, txt, re.I):
                d = rec['date']
                total += 1
                day_map[d] = day_map.get(d, 0) + 1
                if d == lastd:
                    today_n += 1
        thermos.append({
            'label': label,
            'total': int(total),
            'today': int(today_n),
            'days': [int(day_map.get(d, 0)) for d in dates],
        })

    return {
        'meta': {
            'as_of': lastd,
            'window_dates': dates,
            'window': len(dates),
            'mode': mode,
            'total_limit_rows': base_total,
            'classified_rows': int(classified_rows),
            'coverage': round(classified_rows / base_total * 100, 1) if base_total else 0.0,
            'dedup_stocks': dedup_stocks,
            'today_total_limit': today_total,
            'share_threshold': MAIN_SHARE_MIN,
            'mainline': mainline_names if mode == 'main' else [],
        },
        'bigs': bigs,
        'cross_bigs': cross_bigs,
        'subs': subs_out,
        'thermometers': thermos,
        'unclassified': unclassified,
    }


# =============================================================================
# 当日涨跌停词频（移植自 v3.8 compute/limit_peaks.py::daily_wordfreq）
# =============================================================================

_WF_SPLIT = re.compile(r'[+＋;；]')


def daily_wordfreq(target_date):
    """当日涨跌停原因词频统计（原始词条按 +＋;； 拆分、同票同词去重）。"""
    target_date = str(target_date)[:10]
    z = safe_read_csv(DATA_DIR / f'{target_date}_收盘涨跌停.csv')
    if z is None or z.empty:
        return {'hint': f'{target_date} 无收盘涨跌停数据（请先行情更新或从云效恢复）'}
    z = z.copy()
    z.columns = [str(c).strip() for c in z.columns]
    if '涨跌停' not in z.columns:
        return {'hint': f'{target_date} 涨跌停数据为空'}

    def _freq(df, col):
        if df.empty or col not in df.columns:
            return [], int(len(df)), 0
        cnt = Counter()
        for s in df[col].fillna(''):
            seen = set(t.strip() for t in _WF_SPLIT.split(str(s)) if t.strip())
            for t in seen:
                cnt[t] += 1
        total = int(len(df))
        items = [
            {'term': t, 'count': int(n), 'share': round(n / total * 100, 1) if total else 0.0}
            for t, n in cnt.most_common()
        ]
        return items, total, len(cnt)

    zt = z[z['涨跌停'].astype(str).str.strip() == '涨停']
    dt = z[z['涨跌停'].astype(str).str.strip() == '跌停']
    up_terms, up_total, up_term_count = _freq(zt, '涨停原因类别')
    down_terms, down_total, down_term_count = _freq(dt, '跌停原因类型')
    return {
        'date': target_date,
        'up_total': up_total,
        'down_total': down_total,
        'up_term_count': up_term_count,
        'down_term_count': down_term_count,
        'up_terms': up_terms[:40],
        'down_terms': down_terms[:30],
    }