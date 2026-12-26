#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
市场情绪总表（计算层，零依赖，纯标准库，Python 3.6+）。

与国内仓（a-share-monitor / 云效同源）的 69 列 schema 完全一致：
  竞价块 19 + 收盘块 19 + 养家心法 8 + 跨日派生 18 + 说明列 4（跨日基准/V3原来源/数据版本/质量标记）

口径对齐 GitHub stock_monitor/modules/analyzer_market_1.py + v3.8 market_sentiment.py：
  - 行情列名映射：now->价格, close->昨收盘, open->开盘价, 涨跌(%)->涨跌幅,
    成交额(万)->金额, 涨停价/跌停价, code 标准化为 sh/sz/bj + 6位
  - 竞价/收盘分开统计：总额、上海额、创业额、科创额(sh688)、涨停、跌停、强力(>=+7%)、极弱(<=-7%)、
    上涨、下跌、全场/上海/创业/科创涨跌比、前15占比
  - 指数涨跌幅：上证 sh000001 / 深证 sz399001 / 创业 sz399006 / 科创 sh000688
    （指数缺失 → 留空，不再写 0.0；对齐 V4 的空值语义）
  - 养家心法：昨日成交额 Top15（核心）/涨幅 Top20（妖股）的
    溢价(开/昨收)、赚钱(现价/昨收)、承接(现价/开盘)
  - 衍生指标：资金增减/增减幅、各子项（含科创额）diff、全场涨跌比覆盖

输入（GitHub 数据仓在 HuggingFace，clone 到 data/）：
  data/raw/YYYY-MM-DD_竞价行情.csv / _竞价指数.csv
  data/raw/YYYY-MM-DD_收盘行情.csv / _收盘指数.csv
  metadata/交易日历.csv   （交易日过滤：raw 里残留的假期空文件不算交易日）
  metadata/科创50指数_涨跌幅.csv（可选：历史日期 sh000688 指数涨跌幅兜底，
     早期行情快照没采科创50指数时用它补 竞价_科创涨跌幅 / 收盘_科创涨跌幅）
  （新仓库 a-share-monitor data 分支布局 data/auction + data/close + config/trade_calendar.csv 也兼容）

输出：
  analysis_results/market_daily/daily_sentiment_trend.csv        69 列总表（旧行原样保留）
  analysis_results/market_daily/daily_sentiment_trend_meta.json  表元数据

写回语义（增量 upsert）：
  - 默认 --mode missing：只算「raw 里有行情、总表里没有」的日期，按日期插入总表；
    旧行逐字符原样写回（不改写历史行）。
  - --mode date --date YYYY-MM-DD：只重算指定日期；该日期已在总表中时需带 --force，否则跳过。
  - --mode all --force：重算 raw 中全部日期（替换表内已有行的数值列）；表内没有
    对应 raw 的历史行（V3 保留段）不受影响。
  - 新增/重算行的跨日派生按「交易日历的前一交易日在合并总表中的行」计算；跨日基准 = 有/部分/无。
  - 旧版 57 列总表首次遇到本脚本时：缺的列（科创*、说明列）补空，旧行标注
    数据版本=旧表迁移(无原始数据)，跨日基准按该行与前一交易日行是否有 总额 判定。
  - --dry-run：只打印将发生的动作，不写文件。

用法：
  python3 scripts/compute_sentiment.py                                   # 增量补缺（流水线用）
  python3 scripts/compute_sentiment.py --mode date --date 2026-12-21 --force
  python3 scripts/compute_sentiment.py --mode all --force --dry-run
"""
import os
import re
import csv
import sys
import math
import glob
import json
import heapq
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 目录布局自适应：
#   GitHub(stock_monitor):            data/raw 平铺 + metadata/交易日历.csv
#   国内仓(a-share-monitor data分支):  data/auction + data/close + config/trade_calendar.csv
_AUCTION = os.path.join(ROOT, "data", "auction")
_CLOSE = os.path.join(ROOT, "data", "close")
_RAW = os.path.join(ROOT, "data", "raw")
if os.path.isdir(_AUCTION) and os.path.isdir(_CLOSE):
    AUCTION_DIR = _AUCTION
    CLOSE_DIR = _CLOSE
else:
    AUCTION_DIR = _RAW
    CLOSE_DIR = _RAW
CALENDAR_PATH = os.path.join(ROOT, "config", "trade_calendar.csv")
if not os.path.exists(CALENDAR_PATH):
    _alt_cal = os.path.join(ROOT, "metadata", "交易日历.csv")
    if os.path.exists(_alt_cal):
        CALENDAR_PATH = _alt_cal
# 历史科创50指数涨跌幅兜底表（早期 raw 指数快照只有三大指数，没有 sh000688）
KC_FALLBACK_PATH = os.path.join(ROOT, "metadata", "科创50指数_涨跌幅.csv")
OUT_DIR = os.path.join(ROOT, "analysis_results", "market_daily")
OUT = os.path.join(OUT_DIR, "daily_sentiment_trend.csv")
META_OUT = os.path.join(OUT_DIR, "daily_sentiment_trend_meta.json")

# 输出列（69 列，与 V4 融合表 schema 完全一致：64 数值 + 跨日基准 + 3 个说明列）
COLUMNS = [
    "日期",
    # ---- 竞价块 19 ----
    "竞价_总额", "竞价_上海额", "竞价_创业额", "竞价_科创额",
    "竞价_涨停", "竞价_跌停", "竞价_强力", "竞价_极弱",
    "竞价_上涨", "竞价_下跌",
    "竞价_全场涨跌比", "竞价_上海涨跌比", "竞价_创业涨跌比", "竞价_科创涨跌比",
    "竞价_前15占比",
    "竞价_上证涨跌幅", "竞价_深证涨跌幅", "竞价_创业涨跌幅", "竞价_科创涨跌幅",
    # ---- 收盘块 19 ----
    "收盘_总额", "收盘_上海额", "收盘_创业额", "收盘_科创额",
    "收盘_涨停", "收盘_跌停", "收盘_强力", "收盘_极弱",
    "收盘_上涨", "收盘_下跌",
    "收盘_全场涨跌比", "收盘_上海涨跌比", "收盘_创业涨跌比", "收盘_科创涨跌比",
    "收盘_前15占比",
    "收盘_上证涨跌幅", "收盘_深证涨跌幅", "收盘_创业涨跌幅", "收盘_科创涨跌幅",
    # ---- 养家心法 8 ----
    "竞价_核心溢价", "竞价_妖股溢价",
    "收盘_核心溢价", "收盘_核心赚钱", "收盘_核心承接",
    "收盘_妖股溢价", "收盘_妖股赚钱", "收盘_妖股承接",
    # ---- 派生 18 ----
    "竞价_资金增减", "竞价_增减幅",
    "竞价_上海额_diff", "竞价_创业额_diff", "竞价_科创额_diff",
    "竞价_涨停_diff", "竞价_跌停_diff", "竞价_强力_diff", "竞价_极弱_diff",
    "收盘_资金增减", "收盘_增减幅",
    "收盘_上海额_diff", "收盘_创业额_diff", "收盘_科创额_diff",
    "收盘_涨停_diff", "收盘_跌停_diff", "收盘_强力_diff", "收盘_极弱_diff",
    # ---- 说明 4 ----
    "跨日基准", "V3原来源", "数据版本", "质量标记",
]

TEXT_COLS = set(["日期", "跨日基准", "V3原来源", "数据版本", "质量标记"])

INT_COLS = set([
    "竞价_涨停", "竞价_跌停", "竞价_强力", "竞价_极弱", "竞价_上涨", "竞价_下跌",
    "收盘_涨停", "收盘_跌停", "收盘_强力", "收盘_极弱", "收盘_上涨", "收盘_下跌",
    "竞价_涨停_diff", "竞价_跌停_diff", "竞价_强力_diff", "竞价_极弱_diff",
    "收盘_涨停_diff", "收盘_跌停_diff", "收盘_强力_diff", "收盘_极弱_diff",
])

# CSV 原始列 -> 内部标准列
COL_MAP = {
    "code": "code",
    "name": "name",
    "now": "price",
    "close": "prev_close",
    "open": "open",
    "涨跌(%)": "chg",
    "涨跌幅": "chg",
    "成交额(万)": "amount",
    "成交额": "amount",
    "金额": "amount",
    "涨停价": "limit_up",
    "跌停价": "limit_down",
}


def log(msg):
    print("[sentiment] " + str(msg))


def to_float(v):
    """模拟 pd.to_numeric(str.replace(',', ''), errors='coerce')。"""
    if v is None:
        return float("nan")
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "")
    if s == "" or s.lower() in ("nan", "none", "null"):
        return float("nan")
    try:
        return float(s)
    except Exception:
        return float("nan")


def nround(x, nd=2):
    """模拟 numpy.round：先乘 10^nd 再按银行家舍入，避免 57.055→57.05 的边界差异。"""
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return x
    try:
        f = 10.0 ** nd
        return float(round(x * f)) / f
    except Exception:
        return x


def std_code(raw):
    """对齐 _vectorized_standardize_code：取数字补 6 位，6->sh，4/8/9->bj，其余 sz。"""
    digits = re.sub(r"\D", "", str(raw if raw is not None else ""))
    digits = digits.zfill(6)
    first = digits[0] if digits else ""
    if first == "6":
        p = "sh"
    elif first in ("4", "8", "9"):
        p = "bj"
    else:
        p = "sz"
    return p + digits


def open_text(path):
    if not os.path.exists(path):
        return None
    try:
        return open(path, "r", encoding="utf-8-sig", newline="")
    except UnicodeDecodeError:
        return open(path, "r", encoding="gbk", newline="")


def read_dict_rows(path):
    """读取 CSV，返回 (header, rows)；rows 是 dict 列表，列名 strip。"""
    fh = open_text(path)
    if fh is None:
        return None, []
    try:
        with fh:
            rdr = csv.reader(fh)
            try:
                header = [h.strip() for h in next(rdr)]
            except StopIteration:
                return [], []
            rows = []
            for raw in rdr:
                if not raw or all(x.strip() == "" for x in raw):
                    continue
                d = {}
                for i, k in enumerate(header):
                    d[k] = raw[i] if i < len(raw) else ""
                rows.append(d)
            return header, rows
    except Exception as e:
        log("读取失败 %s: %s" % (path, e))
        return None, []


def load_quotes(path):
    """读取行情 CSV，返回标准化后的行列表；文件不存在/为空返回 []。"""
    header, raw_rows = read_dict_rows(path)
    if not raw_rows:
        return []
    # 映射列名（保留首次出现）
    mapping = {}
    for k in header:
        std = COL_MAP.get(k)
        if std and std not in mapping:
            mapping[k] = std
    out = []
    for r in raw_rows:
        item = {
            "code": "",
            "name": "",
            "price": float("nan"),
            "prev_close": float("nan"),
            "open": float("nan"),
            "chg": float("nan"),
            "amount": float("nan"),
            "limit_up": float("nan"),
            "limit_down": float("nan"),
        }
        for raw_k, std in mapping.items():
            v = r.get(raw_k, "")
            if std == "code":
                item["code"] = std_code(v)
            elif std == "name":
                item["name"] = str(v)
            else:
                item[std] = to_float(v)
        out.append(item)
    return out


def calc_daily_sentiment(rows, prefix):
    """对齐 _calc_daily_sentiment（pandas/numpy 向量版，含 v3.8 科创口径）。"""
    if not rows:
        return {}
    amts = []
    chgs = []
    names = []
    codes = []
    prices = []
    limit_ups = []
    limit_downs = []

    for r in rows:
        amts.append(r["amount"])
        prices.append(r["price"])
        chgs.append(r["chg"])
        names.append(r["name"])
        codes.append(r["code"])
        lu = r["limit_up"]
        ld = r["limit_down"]
        limit_ups.append(lu if not (isinstance(lu, float) and math.isnan(lu)) else r["price"] * 1.1)
        limit_downs.append(ld if not (isinstance(ld, float) and math.isnan(ld)) else r["price"] * 0.9)

    # 逐股判定 + 汇总（顺序无关）
    count_strong = 0
    count_weak = 0
    count_limit_up = 0
    count_limit_down = 0
    count_up = 0
    count_down = 0
    sh_up = sh_down = 0
    cyb_up = cyb_down = 0
    kc_up = kc_down = 0
    sh_amt_sum = 0.0
    cyb_amt_sum = 0.0
    kc_amt_sum = 0.0
    total_amt_sum = 0.0

    for i in range(len(rows)):
        code = codes[i]
        name_lower = names[i].lower()
        not_st = ("st" not in name_lower)
        is_sh = code.startswith("sh")
        is_cyb = code.startswith("sz3")
        is_kc = code.startswith("sh688")
        price = prices[i]
        lu = limit_ups[i]
        ld = limit_downs[i]
        chg = chgs[i]
        amt = amts[i]

        if is_sh:
            sh_amt_sum += amt
        if is_cyb:
            cyb_amt_sum += amt
        if is_kc:
            kc_amt_sum += amt
        total_amt_sum += amt

        # calculate_limit_up_numpy(prices, limit_ups) 未传 chgs
        is_lu = (price > 0) and (abs(price - lu) < 0.001)
        is_ld = (abs(price - ld) < 0.01) and (chg < -9.0) and (ld > 0)

        if not_st:
            if chg >= 7.0:
                count_strong += 1
            if chg <= -7.0:
                count_weak += 1
            if is_lu:
                count_limit_up += 1
            if is_ld:
                count_limit_down += 1
            if chg > 0:
                count_up += 1
            if chg < 0:
                count_down += 1

        if is_sh:
            if chg > 0:
                sh_up += 1
            if chg < 0:
                sh_down += 1
        if is_cyb:
            if chg > 0:
                cyb_up += 1
            if chg < 0:
                cyb_down += 1
        if is_kc:
            if chg > 0:
                kc_up += 1
            if chg < 0:
                kc_down += 1

    total_amt = total_amt_sum / 1e8
    sh_amt = sh_amt_sum / 1e8
    cyb_amt = cyb_amt_sum / 1e8
    kc_amt = kc_amt_sum / 1e8

    if len(amts) > 15:
        top15_total = sum(heapq.nlargest(15, amts)) / 1e8
    else:
        top15_total = total_amt
    top15_ratio = (top15_total / total_amt * 100) if total_amt > 0 else 0.0

    sh_ratio = (sh_up / sh_down) if sh_down > 0 else float("inf")
    cyb_ratio = (cyb_up / cyb_down) if cyb_down > 0 else float("inf")
    kc_ratio = (kc_up / kc_down) if kc_down > 0 else float("inf")
    total_ratio = (count_up / count_down) if count_down > 0 else float("inf")

    def r2(v):
        return nround(v, 2)

    return {
        prefix + "_总额": r2(total_amt),
        prefix + "_上海额": r2(sh_amt),
        prefix + "_创业额": r2(cyb_amt),
        prefix + "_科创额": r2(kc_amt),
        prefix + "_涨停": int(count_limit_up),
        prefix + "_跌停": int(count_limit_down),
        prefix + "_强力": int(count_strong),
        prefix + "_极弱": int(count_weak),
        prefix + "_上涨": int(count_up),
        prefix + "_下跌": int(count_down),
        prefix + "_全场涨跌比": 99.99 if total_ratio == float("inf") else r2(total_ratio),
        prefix + "_上海涨跌比": 99.99 if sh_ratio == float("inf") else r2(sh_ratio),
        prefix + "_创业涨跌比": 99.99 if cyb_ratio == float("inf") else r2(cyb_ratio),
        prefix + "_科创涨跌比": 99.99 if kc_ratio == float("inf") else r2(kc_ratio),
        prefix + "_前15占比": r2(top15_ratio),
    }


_KC_FALLBACK = None

def load_kc_fallback():
    """历史科创50指数涨跌幅兜底表（metadata/科创50指数_涨跌幅.csv）。
    早期 raw 指数快照只采了上证/深证/创业三大指数，没有 sh000688；老日期用它补
    竞价_科创涨跌幅 / 收盘_科创涨跌幅（同源指数 sh000688，与国内仓数值一致）。"""
    global _KC_FALLBACK
    if _KC_FALLBACK is not None:
        return _KC_FALLBACK
    _KC_FALLBACK = {}
    header, rows = read_dict_rows(KC_FALLBACK_PATH)
    if not rows or "日期" not in (header or []):
        return _KC_FALLBACK
    for r in rows:
        d = str(r.get("日期", "")).strip()
        if not d:
            continue
        _KC_FALLBACK[d] = {
            "竞价": str(r.get("竞价_科创涨跌幅", "")).strip(),
            "收盘": str(r.get("收盘_科创涨跌幅", "")).strip(),
        }
    return _KC_FALLBACK


def load_index_pct(date_str, phase):
    """对齐 _get_index_data：phase 为 '竞价' 或 '收盘'。
    指数文件/指数缺失 → None（留空），不再用 0.0 兜底（0 不是真实涨幅）。"""
    kind_dir = AUCTION_DIR if phase == "竞价" else CLOSE_DIR
    path = os.path.join(kind_dir, "%s_%s指数.csv" % (date_str, phase))
    res = {
        phase + "_上证涨跌幅": None,
        phase + "_深证涨跌幅": None,
        phase + "_创业涨跌幅": None,
        phase + "_科创涨跌幅": None,
    }
    if not os.path.exists(path):
        return res
    header, rows = read_dict_rows(path)
    if not rows:
        return res
    if "code" not in header:
        return res
    pct_col = "涨跌(%)" if "涨跌(%)" in header else ("涨跌幅" if "涨跌幅" in header else None)
    if pct_col is None:
        return res
    lookup = {}
    for r in rows:
        code = str(r.get("code", "")).strip().lower()
        lookup[code] = to_float(r.get(pct_col, ""))

    def pick(code):
        v = lookup.get(code)
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return None
        return float(v)

    res[phase + "_上证涨跌幅"] = pick("sh000001")
    res[phase + "_深证涨跌幅"] = pick("sz399001")
    res[phase + "_创业涨跌幅"] = pick("sz399006")
    res[phase + "_科创涨跌幅"] = pick("sh000688")
    return res


def get_yesterday_lists(prev_date, close_rows_cache):
    """对齐 _get_yesterday_top_lists：返回 (top15金额映射, top20涨幅映射)，值为昨日 now 价。"""
    if not prev_date:
        return None, None
    path = os.path.join(CLOSE_DIR, "%s_收盘行情.csv" % prev_date)
    rows = close_rows_cache.get(prev_date)
    if rows is None:
        rows = load_quotes(path)
        close_rows_cache[prev_date] = rows
    if not rows:
        return None, None
    top15 = heapq.nlargest(15, rows, key=lambda r: r["amount"])
    top20 = heapq.nlargest(20, rows, key=lambda r: r["chg"])
    ref15 = {}
    for r in top15:
        ref15[r["code"]] = r["price"]
    ref20 = {}
    for r in top20:
        ref20[r["code"]] = r["price"]
    return ref15, ref20


def calc_yangjia(today_rows, ref_map, prefix, metric_type):
    """对齐 _calc_yangjia_metrics。"""
    if ref_map is None or not today_rows:
        return {}
    pairs = []
    for r in today_rows:
        code = r["code"]
        if code not in ref_map:
            continue
        ref_price = ref_map[code]
        open_p = r["open"]
        if not (r["amount"] > 0 and open_p > 0):
            continue
        pairs.append((ref_price, open_p, r["price"]))
    if not pairs:
        return {}

    n = len(pairs)
    prem_sum = 0.0
    for ref_price, open_p, _ in pairs:
        prem_sum += (open_p / ref_price - 1.0)
    out = {
        prefix + "_" + metric_type + "溢价": nround(prem_sum / n * 100.0, 2),
    }
    if prefix == "收盘":
        money_sum = 0.0
        sup_sum = 0.0
        for ref_price, open_p, price in pairs:
            money_sum += (price / ref_price - 1.0)
            sup_sum += (price / open_p - 1.0)
        out[prefix + "_" + metric_type + "赚钱"] = nround(money_sum / n * 100.0, 2)
        out[prefix + "_" + metric_type + "承接"] = nround(sup_sum / n * 100.0, 2)
    return out


def load_calendar():
    """读取交易日历，返回升序日期字符串列表。"""
    if not os.path.exists(CALENDAR_PATH):
        return []
    fh = open_text(CALENDAR_PATH)
    dates = []
    with fh:
        rdr = csv.reader(fh)
        try:
            header = next(rdr)
        except StopIteration:
            return []
        for raw in rdr:
            if not raw or not raw[0].strip():
                continue
            d = raw[0].strip()
            # 兼容 YYYY-MM-DD 或 YYYY/MM/DD
            d = d.replace("/", "-")[:10]
            dates.append(d)
    dates = sorted(set(dates))
    return dates


def prev_trade_date(date_str, calendar):
    """严格前一个交易日（对齐 get_date_context 的 yesterday 语义）。"""
    prev = None
    for d in calendar:
        if d < date_str:
            prev = d
        else:
            break
    return prev


def collect_dates():
    dates = set()
    for kind_dir in (AUCTION_DIR, CLOSE_DIR):
        if not os.path.isdir(kind_dir):
            continue
        for p in glob.glob(os.path.join(kind_dir, "*行情.csv")):
            f = os.path.basename(p)
            if len(f) >= 10 and f[4] == "-" and f[7] == "-":
                dates.add(f[:10])
    # 过滤非交易日：GitHub data/raw 里残留了假期空文件（五一/端午/国庆等），
    # 若被当作交易日收进来，会污染情绪表并让相邻日的 diff 因空值计算错误。
    cal = load_calendar()
    if cal:
        cal_set = set(cal)
        before = len(dates)
        dates = {d for d in dates if d in cal_set}
        dropped = before - len(dates)
        if dropped:
            log("collect_dates: 过滤非交易日 %d 个" % dropped)
    return sorted(dates)


def calc_derivatives(rows):
    """对齐 calculate_derivatives（在已按日期排序的 rows 上原地补列）——供分表全量路径使用。"""
    for r in rows:
        for p in ("竞价", "收盘"):
            for key in (
                p + "_资金增减", p + "_增减幅",
                p + "_上海额_diff", p + "_创业额_diff", p + "_科创额_diff",
                p + "_涨停_diff", p + "_跌停_diff",
                p + "_强力_diff", p + "_极弱_diff",
            ):
                r.setdefault(key, float("nan"))

    for p in ("竞价", "收盘"):
        total_col = p + "_总额"
        # 列是否存在：只要有任一行有该键（DataFrame 列存在语义）
        if any(total_col in r for r in rows):
            vals = [r.get(total_col) for r in rows]
            diff = [0.0] * len(rows)
            pct = [0.0] * len(rows)
            for i in range(1, len(rows)):
                if vals[i] is None or vals[i - 1] is None:
                    diff[i] = float("nan")
                    pct[i] = float("nan")
                    continue
                diff[i] = vals[i] - vals[i - 1]
                if vals[i - 1] != 0:
                    pct[i] = (vals[i] - vals[i - 1]) / vals[i - 1]
            for i, r in enumerate(rows):
                r[p + "_资金增减"] = diff[i]
                r[p + "_增减幅"] = pct[i]

        for sub in ("上海额", "创业额", "科创额", "涨停", "跌停", "强力", "极弱"):
            col = p + "_" + sub
            if not any(col in r for r in rows):
                continue
            vals = [r.get(col) for r in rows]
            d = [0] * len(rows)
            for i in range(1, len(rows)):
                if vals[i] is None or vals[i - 1] is None:
                    d[i] = float("nan")
                else:
                    d[i] = vals[i] - vals[i - 1]
            for i, r in enumerate(rows):
                r[col + "_diff"] = d[i]

        up_col = p + "_上涨"
        down_col = p + "_下跌"
        if any(up_col in r for r in rows) and any(down_col in r for r in rows):
            for r in rows:
                up = r.get(up_col)
                down = r.get(down_col)
                down_safe = 1 if down == 0 else down
                try:
                    r[p + "_全场涨跌比"] = nround(up / down_safe, 2)
                except Exception:
                    r[p + "_全场涨跌比"] = float("nan")
    return rows


def _num(v):
    """取数值（兼容字符串/None/NaN），缺失返回 nan。"""
    if v is None:
        return float("nan")
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s == "":
        return float("nan")
    try:
        return float(s)
    except Exception:
        return float("nan")


def derive_row(row, prev):
    """给单行（新算/被重算行）补跨日派生列 + 跨日基准，基准 = 前一交易日行（prev，可为 None）。
    与 V4 recalc 口径一致：前一交易日该 phase 总额缺失 → 该 phase 派生留空、flag=False。"""
    flags = {}
    for p in ("竞价", "收盘"):
        cur_total = _num(row.get(p + "_总额"))
        prev_total = _num(prev.get(p + "_总额")) if prev else float("nan")
        if math.isnan(cur_total) or math.isnan(prev_total):
            row[p + "_资金增减"] = None
            row[p + "_增减幅"] = None
            flags[p] = False
        else:
            diff = cur_total - prev_total
            row[p + "_资金增减"] = round(diff, 4)
            row[p + "_增减幅"] = round(diff / prev_total, 6) if prev_total != 0 else None
            flags[p] = True
        for s in ("上海额", "创业额", "科创额", "涨停", "跌停", "强力", "极弱"):
            c = p + "_" + s
            cv = _num(row.get(c))
            pv = _num(prev.get(c)) if prev else float("nan")
            row[c + "_diff"] = None if (math.isnan(cv) or math.isnan(pv)) else round(cv - pv, 4)
    row["跨日基准"] = "有" if (flags.get("竞价") and flags.get("收盘")) else (
        "部分" if (flags.get("竞价") or flags.get("收盘")) else "无")
    return row


def fmt_value(col, v):
    if v is None:
        return ""
    if isinstance(v, float) and math.isnan(v):
        return ""
    if col in TEXT_COLS:
        return str(v)
    if col in INT_COLS:
        try:
            return "%.1f" % float(round(float(v)))   # 与 V4 表写法一致（7.0）
        except Exception:
            return ""
    if isinstance(v, int):
        return str(v)
    try:
        f = float(v)
    except Exception:
        return str(v)
    if math.isnan(f):
        return ""
    if col.endswith("_增减幅"):
        # 增减幅保留到 6 位小数（V4 口径，避免 0.00921 被压成 0.01）
        s = ("%.6f" % f).rstrip("0").rstrip(".")
        return s if s not in ("", "-0") else "0"
    # 其余数值：2 位小数、去掉末尾多余的 0（22.20→22.2，7.00→7.0，与 V4 表写法一致）
    s = ("%.2f" % f).rstrip("0")
    if s.endswith("."):
        s += "0"
    return s if s != "-0.0" else "0.0"


def compute_rows(dates, calendar=None, close_rows_cache=None):
    """按给定日期集合计算情绪行（基础列 + 指数 + 养家 + 科创），不含跨日派生。"""
    if calendar is None:
        calendar = load_calendar()
    if close_rows_cache is None:
        close_rows_cache = {}
    rows = []
    for date_str in dates:
        row = {"日期": date_str}
        df_jj = load_quotes(os.path.join(AUCTION_DIR, "%s_竞价行情.csv" % date_str))
        df_close = load_quotes(os.path.join(CLOSE_DIR, "%s_收盘行情.csv" % date_str))
        has_data = False
        prev_date = prev_trade_date(date_str, calendar) if calendar else None
        ref15 = ref20 = None
        if df_jj or df_close:
            ref15, ref20 = get_yesterday_lists(prev_date, close_rows_cache)

        if df_jj:
            has_data = True
            row.update(calc_daily_sentiment(df_jj, "竞价"))
            row.update(load_index_pct(date_str, "竞价"))
            if row.get("竞价_科创涨跌幅") is None:
                fb = load_kc_fallback().get(date_str, {}).get("竞价", "")
                if fb != "":
                    row["竞价_科创涨跌幅"] = float(fb)
            if ref15 is not None:
                row.update(calc_yangjia(df_jj, ref15, "竞价", "核心"))
                row.update(calc_yangjia(df_jj, ref20, "竞价", "妖股"))

        if df_close:
            has_data = True
            row.update(calc_daily_sentiment(df_close, "收盘"))
            row.update(load_index_pct(date_str, "收盘"))
            if row.get("收盘_科创涨跌幅") is None:
                fb = load_kc_fallback().get(date_str, {}).get("收盘", "")
                if fb != "":
                    row["收盘_科创涨跌幅"] = float(fb)
            if ref15 is not None:
                row.update(calc_yangjia(df_close, ref15, "收盘", "核心"))
                row.update(calc_yangjia(df_close, ref20, "收盘", "妖股"))

        if has_data:
            rows.append(row)

    rows.sort(key=lambda r: r["日期"])
    return rows


def compute_all():
    """data 中全部日期的全量计算（供 v3.8 分表/看板脚本使用；总表写回已改为 upsert）。"""
    dates = collect_dates()
    if not dates:
        log("没有找到行情文件（data/auction, data/close），跳过")
        return []
    rows = compute_rows(dates)
    if not rows:
        log("没有可计算的情绪数据")
        return []
    calc_derivatives(rows)
    # 只保留输出列；缺失字段统一补 NaN，保证输出列结构固定、衍生指标可安全计算
    clean = []
    for r in rows:
        item = {}
        for c in COLUMNS:
            if c == "日期":
                item[c] = r.get(c)
            else:
                v = r.get(c)
                item[c] = float("nan") if v is None else v
        clean.append(item)
    return clean


def load_table():
    """读总表（保留原始字符串，旧行零改写）。不存在返回 (None, [])。"""
    if not os.path.exists(OUT):
        return None, []
    header, rows = read_dict_rows(OUT)
    if header is None:
        return None, []
    return header, rows


def legacy_basis(d, by_date, incoming, calendar):
    """旧行迁移用：按『本行与前一交易日行是否都有 竞价/收盘 总额』判定跨日基准。"""
    cur = by_date.get(d) or {}
    prev_d = prev_trade_date(d, calendar) if calendar else None
    prev = None
    if prev_d:
        prev = incoming.get(prev_d) or by_date.get(prev_d)
    flags = []
    for p in ("竞价", "收盘"):
        a = _num(cur.get(p + "_总额"))
        b = _num(prev.get(p + "_总额")) if prev else float("nan")
        flags.append((not math.isnan(a)) and (not math.isnan(b)))
    return "有" if all(flags) else ("部分" if any(flags) else "无")


def merge_table(old_header, old_rows, new_rows, mode, calendar):
    """按日期 upsert new_rows 进旧表；旧行原样输出；新/重算行补派生+说明列。
    返回 (columns, out_rows[str], added_dates, updated_dates)。"""
    old_cols = list(old_header or [])
    cols = [c for c in COLUMNS] + [c for c in old_cols if c not in COLUMNS]

    by_date = {}
    for r in old_rows:
        d = str(r.get("日期", "")).strip()
        if d:
            by_date[d] = r
    incoming = {r["日期"]: r for r in new_rows}

    added = sorted(set(incoming) - set(by_date))
    updated = sorted(set(incoming) & set(by_date))

    out = []
    for d in sorted(set(by_date) | set(incoming)):
        if d in incoming:
            cur = incoming[d]
            if d in by_date:
                prev_old = by_date[d]
                # 重算已有行：保留原来源/质量标记，数据版本标为云效重算
                cur["V3原来源"] = prev_old.get("V3原来源", "")
                cur["质量标记"] = prev_old.get("质量标记", "")
                cur["数据版本"] = "GitHub重算"
            else:
                cur["V3原来源"] = ""
                cur["质量标记"] = ""
                cur["数据版本"] = "GitHub增量" if mode == "missing" else "GitHub重算"
            prev_d = prev_trade_date(d, calendar)
            prev_row = None
            if prev_d:
                if prev_d in incoming:
                    prev_row = incoming[prev_d]
                elif prev_d in by_date:
                    prev_row = by_date[prev_d]
            derive_row(cur, prev_row)
            out.append([fmt_value(c, cur.get(c)) for c in cols])
        else:
            old = by_date[d]
            # 2026-12-26: 旧版 57 列总表首次升级到 69 列 —— 对没有 raw 可重算的历史旧行，
            # 数值列原样保留（缺的科创* 列自动为空），只补说明列：数据版本标为旧表迁移，跨日基准按相邻行判定
            if not str(old.get("数据版本", "")).strip():
                old = dict(old)
                old["数据版本"] = "旧表迁移(无原始数据)"
                old.setdefault("V3原来源", "")
                old.setdefault("质量标记", "")
                old["跨日基准"] = legacy_basis(d, by_date, incoming, calendar)
            out.append([old.get(c, "") for c in cols])
    return cols, out, added, updated


def write_table(columns, out_rows, meta=None):
    os.makedirs(OUT_DIR, exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(columns)
        w.writerows(out_rows)
    os.replace(tmp, OUT)
    if meta is not None:
        mt = META_OUT + ".tmp"
        with open(mt, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=2)
        os.replace(mt, META_OUT)


def parse_args(argv):
    args = {"mode": "missing", "date": None, "force": False, "dry": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--mode":
            if i + 1 >= len(argv):
                log("--mode 缺少取值"); return None
            args["mode"] = argv[i + 1].strip().lower(); i += 2
        elif a == "--date":
            if i + 1 >= len(argv):
                log("--date 缺少取值"); return None
            args["date"] = argv[i + 1].strip(); i += 2
        elif a == "--force":
            args["force"] = True; i += 1
        elif a == "--dry-run":
            args["dry"] = True; i += 1
        elif a in ("-h", "--help"):
            print(__doc__); sys.exit(0)
        else:
            log("未知参数: %s（可用 --mode missing|date|all / --date YYYY-MM-DD / --force / --dry-run）" % a)
            return None
    if args["mode"] not in ("missing", "date", "all"):
        log("未知 mode=%s（应为 missing / date / all）" % args["mode"]); return None
    return args


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    args = parse_args(argv)
    if args is None:
        return 2
    mode = args["mode"]
    target_date = args["date"]
    force = args["force"]
    dry = args["dry"]

    raw_dates = collect_dates()
    if not raw_dates:
        log("没有找到行情文件（data/auction, data/close），跳过")
        return 0

    old_header, old_rows = load_table()
    old_dates = set(str(r.get("日期", "")).strip() for r in old_rows)
    old_by_date = {}
    for r in old_rows:
        d = str(r.get("日期", "")).strip()
        if d:
            old_by_date[d] = r

    if mode == "missing":
        target = []
        for d in raw_dates:
            if d not in old_dates:
                target.append(d)
                continue
            # 2026-12-27: 半天行补齐——表里已有该日期但某阶段没数值（例如 15:35 定时先写了只含竞价的半行），
            # 只要该阶段行情文件已在 data/raw，就重新纳入计算。否则 --mode missing 永远跳过该日，
            # 收盘列补不上，Pages 导出（要求收盘完整）会一直停在更早日期。
            row = old_by_date.get(d) or {}
            for phase, path in (
                ("竞价", os.path.join(AUCTION_DIR, "%s_竞价行情.csv" % d)),
                ("收盘", os.path.join(CLOSE_DIR, "%s_收盘行情.csv" % d)),
            ):
                if os.path.exists(path) and not str(row.get(phase + "_总额") or "").strip():
                    target.append(d)
                    break
    elif mode == "date":
        if not target_date:
            log("--mode date 需要 --date YYYY-MM-DD")
            return 2
        if target_date not in raw_dates:
            log("指定日期 %s 在 data 分支没有行情文件，无法计算" % target_date)
            return 2
        if target_date in old_dates and not force:
            log("%s 已在总表中（如需重算请加 --force），跳过" % target_date)
            return 0
        target = [target_date]
    else:  # all
        if not force:
            log("--mode all 会重算 data 中全部日期，必须显式加 --force（建议先 --dry-run）")
            return 2
        target = list(raw_dates)

    if not target:
        log("没有需要计算的日期（mode=%s；data 行情 %d 天，总表 %d 天）" % (mode, len(raw_dates), len(old_dates)))
        return 0

    log("mode=%s 目标 %d 天：%s%s" % (mode, len(target),
        ",".join(target[:5]), " ..." if len(target) > 5 else ""))

    new_rows = compute_rows(target)
    if not new_rows:
        log("目标日期未产出数据（缺行情），不改动总表")
        return 0

    calendar = load_calendar()
    cols, out, added, updated = merge_table(old_header, old_rows, new_rows, mode, calendar)
    latest = ""
    if out:
        try:
            latest = out[-1][cols.index("日期")]
        except Exception:
            latest = ""

    log("计划写回：总行数 %d（新增 %d / 重算 %d / 旧行保留 %d）→ %s"
        % (len(out), len(added), len(updated), len(out) - len(added) - len(updated), OUT))
    if added:
        log("  新增日期：%s" % ",".join(added[:10]) + (" ..." if len(added) > 10 else ""))
    if updated:
        log("  重算日期：%s" % ",".join(updated[:10]) + (" ..." if len(updated) > 10 else ""))

    if dry:
        log("--dry-run：不写入")
        return 0

    meta = {
        "table": "daily_sentiment_trend.csv",
        "schema": "v4_融合(69列)",
        "writer": "scripts/compute_sentiment.py (GitHub upsert)",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "rows": len(out),
        "columns": len(cols),
        "latest_date": latest,
        "last_run": {"mode": mode, "added_dates": added, "updated_dates": updated},
    }
    write_table(cols, out, meta)
    log("写入完成：%d 行 × %d 列，最新日期 %s" % (len(out), len(cols), latest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
