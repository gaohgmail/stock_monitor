#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
市场情绪总表（计算层，零依赖，纯标准库，Python 3.6+）。

口径对齐 GitHub stock_monitor/modules/analyzer_market_1.py：
  - 行情列名映射：now->价格, close->昨收盘, open->开盘价, 涨跌(%)->涨跌幅,
    成交额(万)->金额, 涨停价/跌停价, code 标准化为 sh/sz/bj + 6位
  - 竞价/收盘分开统计：总额、上海额、创业额、涨停、跌停、强力(>=+7%)、极弱(<=-7%)、
    上涨、下跌、全场/上海/创业涨跌比、前15占比
  - 三大指数涨跌幅（上证 sh000001 / 深证 sz399001 / 创业 sz399006）
  - 养家心法：昨日成交额 Top15（核心）/涨幅 Top20（妖股）的
    溢价(开/昨收)、赚钱(现价/昨收)、承接(现价/开盘)
  - 衍生指标：资金增减/增减幅、各子项 diff、全场涨跌比覆盖

输入（新仓库 data 分支布局）：
  data/auction/YYYY-MM-DD_竞价行情.csv
  data/auction/YYYY-MM-DD_竞价指数.csv
  data/close/YYYY-MM-DD_收盘行情.csv
  data/close/YYYY-MM-DD_收盘指数.csv
  config/trade_calendar.csv

输出：
  analysis_results/market_daily/daily_sentiment_trend.csv
  （UTF-8 BOM，57 列，与 GitHub 旧趋势表列名/顺序一致）

用法：
  python3 scripts/compute_sentiment.py                 # 新仓库布局
  python3 scripts/compute_sentiment.py --merge-existing  # GitHub 布局，保留已有历史日期
"""
import os
import re
import csv
import sys
import math
import glob
import heapq
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 目录布局自适应：
#   新仓库(a-share-monitor data 分支): data/auction + data/close + config/trade_calendar.csv
#   GitHub(stock_monitor):            data/raw 平铺 + metadata/交易日历.csv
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
    _alt = os.path.join(ROOT, "metadata", "交易日历.csv")
    if os.path.exists(_alt):
        CALENDAR_PATH = _alt
OUT_DIR = os.path.join(ROOT, "analysis_results", "market_daily")
OUT = os.path.join(OUT_DIR, "daily_sentiment_trend.csv")

# 输出列（与 GitHub analysis_results/market_daily/daily_sentiment_trend.csv 完全一致）
COLUMNS = [
    "日期",
    "竞价_总额", "竞价_上海额", "竞价_创业额",
    "竞价_涨停", "竞价_跌停", "竞价_强力", "竞价_极弱",
    "竞价_上涨", "竞价_下跌",
    "竞价_全场涨跌比", "竞价_上海涨跌比", "竞价_创业涨跌比", "竞价_前15占比",
    "竞价_上证涨跌幅", "竞价_深证涨跌幅", "竞价_创业涨跌幅",
    "竞价_核心溢价", "竞价_妖股溢价",
    "收盘_总额", "收盘_上海额", "收盘_创业额",
    "收盘_涨停", "收盘_跌停", "收盘_强力", "收盘_极弱",
    "收盘_上涨", "收盘_下跌",
    "收盘_全场涨跌比", "收盘_上海涨跌比", "收盘_创业涨跌比", "收盘_前15占比",
    "收盘_上证涨跌幅", "收盘_深证涨跌幅", "收盘_创业涨跌幅",
    "收盘_核心溢价", "收盘_核心赚钱", "收盘_核心承接",
    "收盘_妖股溢价", "收盘_妖股赚钱", "收盘_妖股承接",
    "竞价_资金增减", "竞价_增减幅",
    "竞价_上海额_diff", "竞价_创业额_diff",
    "竞价_涨停_diff", "竞价_跌停_diff", "竞价_强力_diff", "竞价_极弱_diff",
    "收盘_资金增减", "收盘_增减幅",
    "收盘_上海额_diff", "收盘_创业额_diff",
    "收盘_涨停_diff", "收盘_跌停_diff", "收盘_强力_diff", "收盘_极弱_diff",
]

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
    """对齐 _calc_daily_sentiment（pandas/numpy 向量版）。"""
    if not rows:
        return {}
    total_amt_sum = 0.0
    sh_amt_sum = 0.0
    cyb_amt_sum = 0.0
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
    sh_amt_sum = 0.0
    cyb_amt_sum = 0.0
    total_amt_sum = 0.0

    for i in range(len(rows)):
        code = codes[i]
        name_lower = names[i].lower()
        not_st = ("st" not in name_lower)
        is_sh = code.startswith("sh")
        is_cyb = code.startswith("sz3")
        price = prices[i]
        lu = limit_ups[i]
        ld = limit_downs[i]
        chg = chgs[i]
        amt = amts[i]

        if is_sh:
            sh_amt_sum += amt
        if is_cyb:
            cyb_amt_sum += amt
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

    total_amt = total_amt_sum / 1e8
    sh_amt = sh_amt_sum / 1e8
    cyb_amt = cyb_amt_sum / 1e8

    if len(amts) > 15:
        top15_total = sum(heapq.nlargest(15, amts)) / 1e8
    else:
        top15_total = total_amt
    top15_ratio = (top15_total / total_amt * 100) if total_amt > 0 else 0.0

    sh_ratio = (sh_up / sh_down) if sh_down > 0 else float("inf")
    cyb_ratio = (cyb_up / cyb_down) if cyb_down > 0 else float("inf")
    total_ratio = (count_up / count_down) if count_down > 0 else float("inf")

    def r2(v):
        return nround(v, 2)

    return {
        prefix + "_总额": r2(total_amt),
        prefix + "_上海额": r2(sh_amt),
        prefix + "_创业额": r2(cyb_amt),
        prefix + "_涨停": int(count_limit_up),
        prefix + "_跌停": int(count_limit_down),
        prefix + "_强力": int(count_strong),
        prefix + "_极弱": int(count_weak),
        prefix + "_上涨": int(count_up),
        prefix + "_下跌": int(count_down),
        prefix + "_全场涨跌比": 99.99 if total_ratio == float("inf") else r2(total_ratio),
        prefix + "_上海涨跌比": 99.99 if sh_ratio == float("inf") else r2(sh_ratio),
        prefix + "_创业涨跌比": 99.99 if cyb_ratio == float("inf") else r2(cyb_ratio),
        prefix + "_前15占比": r2(top15_ratio),
    }


def load_index_pct(date_str, phase):
    """对齐 _get_index_data：phase 为 '竞价' 或 '收盘'。"""
    kind_dir = AUCTION_DIR if phase == "竞价" else CLOSE_DIR
    path = os.path.join(kind_dir, "%s_%s指数.csv" % (date_str, phase))
    res = {
        phase + "_上证涨跌幅": 0.0,
        phase + "_深证涨跌幅": 0.0,
        phase + "_创业涨跌幅": 0.0,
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
    res[phase + "_上证涨跌幅"] = float(lookup.get("sh000001", 0.0))
    res[phase + "_深证涨跌幅"] = float(lookup.get("sz399001", 0.0))
    res[phase + "_创业涨跌幅"] = float(lookup.get("sz399006", 0.0))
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
    """对齐 calculate_derivatives（在已按日期排序的 rows 上原地补列）。"""
    def _num(v):
        # None（如某日只有竞价没收盘导致收盘指标缺失）不可参与减法，
        # 统一转 0.0；NaN 保持 NaN（NaN 参与运算返回 NaN，不会抛异常）。
        return 0.0 if v is None else v

    for r in rows:
        for p in ("竞价", "收盘"):
            for key in (
                p + "_资金增减", p + "_增减幅",
                p + "_上海额_diff", p + "_创业额_diff",
                p + "_涨停_diff", p + "_跌停_diff",
                p + "_强力_diff", p + "_极弱_diff",
            ):
                r.setdefault(key, float("nan"))

    for p in ("竞价", "收盘"):
        total_col = p + "_总额"
        # 列是否存在：只要有任一行有该键（DataFrame 列存在语义）
        if any(total_col in r for r in rows):
            vals = [_num(r.get(total_col)) for r in rows]
            diff = [0.0] * len(rows)
            pct = [0.0] * len(rows)
            for i in range(1, len(rows)):
                diff[i] = vals[i] - vals[i - 1]
                if vals[i - 1] != 0:
                    pct[i] = (vals[i] - vals[i - 1]) / vals[i - 1]
            for i, r in enumerate(rows):
                r[p + "_资金增减"] = diff[i]
                r[p + "_增减幅"] = pct[i]

        for sub in ("上海额", "创业额", "涨停", "跌停", "强力", "极弱"):
            col = p + "_" + sub
            if not any(col in r for r in rows):
                continue
            vals = [_num(r.get(col)) for r in rows]
            d = [0] * len(rows)
            for i in range(1, len(rows)):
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


def fmt_value(col, v):
    if v is None:
        return ""
    if isinstance(v, float) and math.isnan(v):
        return ""
    if col in INT_COLS:
        try:
            return str(int(round(float(v))))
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
    return "%.2f" % f


def compute_all():
    dates = collect_dates()
    if not dates:
        log("没有找到行情文件（data/auction, data/close），跳过")
        return []
    calendar = load_calendar()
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
            if ref15 is not None:
                row.update(calc_yangjia(df_jj, ref15, "竞价", "核心"))
                row.update(calc_yangjia(df_jj, ref20, "竞价", "妖股"))

        if df_close:
            has_data = True
            row.update(calc_daily_sentiment(df_close, "收盘"))
            row.update(load_index_pct(date_str, "收盘"))
            if ref15 is not None:
                row.update(calc_yangjia(df_close, ref15, "收盘", "核心"))
                row.update(calc_yangjia(df_close, ref20, "收盘", "妖股"))

        if has_data:
            rows.append(row)

    if not rows:
        log("没有可计算的情绪数据")
        return []
    rows.sort(key=lambda r: r["日期"])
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


def merge_existing(rows):
    """保留既有结果中未被本次重算覆盖的历史日期（如 GitHub 上 2025-06~2026-02 的旧记录）。"""
    if not os.path.exists(OUT):
        return rows
    try:
        with open(OUT, encoding="utf-8-sig", newline="") as fh:
            rdr = csv.reader(fh)
            try:
                header = next(rdr)
            except StopIteration:
                return rows
            if header != COLUMNS:
                log("已有结果列结构不一致，跳过合并")
                return rows
            old_rows = {}
            for raw in rdr:
                if raw and raw[0]:
                    old_rows[raw[0]] = raw
    except Exception as e:
        log("读取既有结果失败，跳过合并: %s" % e)
        return rows
    new_dates = set(r["日期"] for r in rows)
    merged = []
    kept = 0
    for d in sorted(old_rows.keys()):
        if d in new_dates:
            continue
        merged.append({"日期": d, "_raw": old_rows[d]})
        kept += 1
    merged.extend(rows)
    merged.sort(key=lambda x: x["日期"])
    log("合并既有结果：保留历史 %d 天，重算 %d 天" % (kept, len(rows)))
    return merged


def write_output(rows):
    os.makedirs(OUT_DIR, exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(COLUMNS)
        for r in rows:
            if "_raw" in r:
                w.writerow(r["_raw"])
            else:
                w.writerow([fmt_value(c, r.get(c)) for c in COLUMNS])
    os.replace(tmp, OUT)


def main():
    rows = compute_all()
    if not rows:
        return 0
    if "--merge-existing" in sys.argv:
        rows = merge_existing(rows)
    write_output(rows)
    log("计算完成：%d 个交易日 → %s" % (len(rows), OUT))
    for r in rows[-3:]:
        log("  %s 竞价总额=%s 收盘总额=%s 收盘涨=%s 跌=%s 涨停=%s" % (
            r.get("日期"), fmt_value("竞价_总额", r.get("竞价_总额")),
            fmt_value("收盘_总额", r.get("收盘_总额")),
            fmt_value("收盘_上涨", r.get("收盘_上涨")),
            fmt_value("收盘_下跌", r.get("收盘_下跌")),
            fmt_value("收盘_涨停", r.get("收盘_涨停")),
        ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
