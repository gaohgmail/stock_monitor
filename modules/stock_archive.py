# -*- coding: utf-8 -*-
"""个股档案数据层（PC 个股档案与后续页面共用）。

集中放置个股相关的 HF 数据加载与缓存，避免页面直接依赖 ui/mobile_pages.py 的私有函数：
  - load_market_snapshot: 当日收盘行情快照
  - load_today_limit_reasons: 当日收盘涨跌停原因映射
  - load_latest_reason_payload: 最近涨跌停原因汇总表（当日 raw 兜底）
  - load_reason_history: 历史涨停/跌停原因总表
  - load_concepts: 所属概念/行业表
  - load_stock_kline: 个股日线紧凑分片
"""
import re

import pandas as pd
import streamlit as st

from modules.limit_structure import load_market

EMPTY_HIST_COLS = [
    "code", "name", "date", "reason", "streak", "first_time", "last_time", "is_st", "kind",
]
EMPTY_CONCEPT_COLS = ["code", "name", "concepts", "industry", "hist_reason"]


def norm_code(value):
    m = re.search(r"\d{6}", str(value or ""))
    if m:
        return m.group(0)
    return re.sub(r"^(sh|sz|bj)", "", str(value or "").strip(), flags=re.I)


def _intval(value, default=0):
    try:
        if value is None or pd.isna(value):
            return default
        return int(float(value))
    except Exception:
        return default


def _merge_reason_tokens(new_reason, old_all):
    out, seen = [], set()
    for text in [new_reason, old_all]:
        for tok in re.split(r"[+＋]", str(text or "")):
            tok = tok.strip()
            if tok and tok not in seen:
                seen.add(tok)
                out.append(tok)
    return "+".join(out)


@st.cache_data(ttl=600, show_spinner=False)
def load_market_snapshot(date_str):
    """当日收盘行情快照，补 _code（6 位）并去重。"""
    try:
        m = load_market(date_str, stage="收盘")
    except Exception:
        return pd.DataFrame()
    if m is None or m.empty:
        return pd.DataFrame()
    out = m.copy()
    for c in ["价格", "昨收盘", "开盘价", "最高价", "最低价", "涨跌幅", "金额",
              "换手率", "振幅", "流通市值", "总市值", "量比", "涨停价", "跌停价"]:
        if c in out.columns:
            out[c] = pd.to_numeric(out[c], errors="coerce")
    code_src = out.get("股票代码", pd.Series("", index=out.index)).astype(str)
    out["_code"] = code_src.str.extract(r"(\d{6})")[0]
    out = out[out["_code"].notna()].drop_duplicates("_code", keep="first")
    return out.reset_index(drop=True)


def _read_limit_reason_rows(date_str):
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
def load_today_limit_reasons(date_str):
    return _read_limit_reason_rows(date_str)


@st.cache_data(ttl=60, show_spinner=False)
def load_latest_reason_payload(kind="涨停", date_str=""):
    """读取 HF metadata/{kind}原因最近.csv；当日 raw 可补足所选日期（与手机端口径一致）。"""
    filename = f"{kind}原因最近.csv"
    out = {}
    max_date = ""
    try:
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
                note = f"CSV 读取为空或缺少股票代码（{filename}）"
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
                all_reasons = (_merge_reason_tokens(reason, prev.get("all_reasons") or "")
                               if prev_date < date_str else reason)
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


@st.cache_data(ttl=300, show_spinner=False)
def load_reason_history(kind="涨停"):
    """读取 HF metadata/{kind}原因历史.csv，统一字段名。"""
    filename = f"{kind}原因历史.csv"
    empty_df = pd.DataFrame(columns=EMPTY_HIST_COLS)
    try:
        from tools.hf_sync import ensure_metadata, metadata_status
        from tools.utils import safe_read_csv
        path = ensure_metadata(filename, max_age=120)
        if path is None:
            return empty_df, f"未加载（{metadata_status(filename) or 'download failed'}）"
        df = safe_read_csv(path)
        if df is None or df.empty or "股票代码" not in df.columns:
            return empty_df, "CSV 为空或缺少股票代码"
        date_col = f"{kind}日期"
        reason_col = f"{kind}原因"
        streak_col = f"连续{kind}天数"
        first_col = f"首次{kind}时间"
        last_col = f"最终{kind}时间"
        streak_series = df.get(streak_col, pd.Series(1, index=df.index))
        out = pd.DataFrame({
            "code": df["股票代码"].map(norm_code),
            "name": df.get("股票简称", pd.Series("", index=df.index)).fillna("").astype(str).map(
                lambda v: re.sub(r"\s+", "", v)),
            "date": df.get(date_col, pd.Series("", index=df.index)).fillna("").astype(str).str.strip().str[:10],
            "reason": df.get(reason_col, pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
            "streak": pd.to_numeric(streak_series, errors="coerce").fillna(1).astype(int),
            "first_time": df.get(first_col, pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
            "last_time": df.get(last_col, pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
            "is_st": df.get("是否ST", pd.Series("否", index=df.index)).fillna("否").astype(str).str.strip(),
            "kind": kind,
        })
        out["reason"] = out["reason"].map(lambda v: "" if v.lower() in ("nan", "none", "null") else v)
        out = out[out["date"].str.match(r"^\d{4}-\d{2}-\d{2}$", na=False)]
        out = out[out["code"].str.len() == 6]
        out = out.drop_duplicates(subset=["code", "date"], keep="last")
        out = out.sort_values(["date", "code"], ascending=[False, True]).reset_index(drop=True)
        return out, f"ok {len(out)}行"
    except Exception as e:
        return empty_df, f"{type(e).__name__}: {str(e)[:80]}"


@st.cache_data(ttl=3600, show_spinner=False)
def load_concepts():
    try:
        from tools.hf_sync import ensure_concept
        from tools.utils import safe_read_csv
        path = ensure_concept()
        if path is None:
            return pd.DataFrame(columns=EMPTY_CONCEPT_COLS)
        df = safe_read_csv(path)
        if df is None or df.empty or "股票代码" not in df.columns:
            return pd.DataFrame(columns=EMPTY_CONCEPT_COLS)
        out = pd.DataFrame({
            "code": df["股票代码"].map(norm_code),
            "name": df.get("股票简称", pd.Series("", index=df.index)).fillna("").astype(str).map(
                lambda v: re.sub(r"\s+", "", v)),
            "concepts": df.get("所属概念", pd.Series("", index=df.index)).fillna("").astype(str),
            "industry": df.get("所属行业", pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
            "hist_reason": df.get("历史涨停原因类别", pd.Series("", index=df.index)).fillna("").astype(str),
        })
        out = out[out["code"].str.len() == 6].drop_duplicates("code", keep="first")
        return out.reset_index(drop=True)
    except Exception:
        return pd.DataFrame(columns=EMPTY_CONCEPT_COLS)


@st.cache_data(ttl=600, show_spinner=False)
def load_kline_shard(prefix):
    try:
        from tools.hf_sync import ensure_metadata_file
        path = ensure_metadata_file(f"stock_daily/{prefix}.parquet", max_age=300)
        if path is None:
            return pd.DataFrame()
        return pd.read_parquet(path)
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=600, show_spinner=False)
def load_stock_kline(code, date_str):
    prefix = str(code or "")[:3]
    shard = load_kline_shard(prefix)
    if shard is None or shard.empty or "code" not in shard.columns:
        return pd.DataFrame(), "missing"
    d = shard[shard["code"].astype(str) == str(code)].copy()
    if d.empty:
        return pd.DataFrame(), "no_data"
    d = d[d["date"].astype(str) <= date_str].sort_values("date").reset_index(drop=True)
    if d.empty:
        return pd.DataFrame(), "before"
    return d, "ok"
