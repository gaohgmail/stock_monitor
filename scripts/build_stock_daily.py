#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 raw/*_收盘行情.csv 构建个股日线紧凑分片（供 PC 个股档案 K 线使用）。

输出到 data/metadata/stock_daily/{code前两位}.parquet：
  date, code, name, open, high, low, close, pre_close, pct_chg,
  amount(元), turnover_rate(%), amplitude(%), volume_ratio,
  float_mcap(亿), total_mcap(亿), limit_up_price, limit_down_price,
  is_limit_up, is_limit_down, is_ditian, is_tiandi

设计：
  * 默认增量：读取已有分片，只重读 raw 中日期 >= 已有最新日期的行情文件，
    覆盖该日期后重新分片写出；--full 全量重读所有 raw；
  * 分片按 6 位代码前两位（00~99），个股页只下载对应一个分片，避免加载全市场历史；
  * 原始行情中 now=收盘价、close=昨收盘；金额列虽名为“成交额(万)”，实际单位已是元。
"""
import argparse
import glob
import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAW_DIR = ROOT / "data" / "raw"
DEFAULT_OUT_DIR = ROOT / "data" / "metadata" / "stock_daily"

COL_MAP = {
    "name": "name",
    "code": "code",
    "now": "close",
    "close": "pre_close",
    "open": "open",
    "high": "high",
    "low": "low",
    "涨跌(%)": "pct_chg",
    "成交额(万)": "amount",
    "turnover": "turnover_rate",
    "振幅": "amplitude",
    "流通市值": "float_mcap",
    "总市值": "total_mcap",
    "涨停价": "limit_up_price",
    "跌停价": "limit_down_price",
    "量比": "volume_ratio",
}
NUM_COLS = [
    "open", "high", "low", "close", "pre_close", "pct_chg", "amount",
    "turnover_rate", "amplitude", "float_mcap", "total_mcap",
    "limit_up_price", "limit_down_price", "volume_ratio",
]
OUT_COLS = [
    "date", "code", "name", "open", "high", "low", "close", "pre_close",
    "pct_chg", "amount", "turnover_rate", "amplitude", "volume_ratio",
    "float_mcap", "total_mcap", "limit_up_price", "limit_down_price",
    "is_limit_up", "is_limit_down", "is_ditian", "is_tiandi",
]


def _norm6(v):
    m = re.search(r"\d{6}", str(v or ""))
    if m:
        return m.group(0)
    s = re.sub(r"\D", "", str(v or ""))
    return s.zfill(6)[-6:] if s else ""


def _norm_name(v):
    return re.sub(r"\s+", "", str(v or "").strip())


def _read_raw(path):
    try:
        return pd.read_csv(path, encoding="utf-8-sig", dtype=str, low_memory=False)
    except UnicodeDecodeError:
        try:
            return pd.read_csv(path, encoding="gbk", dtype=str, low_memory=False)
        except Exception:
            return pd.DataFrame()
    except Exception:
        return pd.DataFrame()


def _parse_day(path):
    m = re.search(r"(\d{4}-\d{2}-\d{2})", Path(path).name)
    if not m:
        return pd.DataFrame()
    date_str = m.group(1)
    df = _read_raw(path)
    if df.empty or "code" not in df.columns:
        return pd.DataFrame()
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    df = df.rename(columns={k: v for k, v in COL_MAP.items() if k in df.columns})
    if "code" not in df.columns:
        return pd.DataFrame()
    out = pd.DataFrame({
        "code": df["code"].map(_norm6),
        "name": df["name"].map(_norm_name) if "name" in df.columns else "",
    })
    for c in NUM_COLS:
        if c in df.columns:
            s = df[c].astype(str).str.replace(",", "", regex=False).str.replace("%", "", regex=False).str.strip()
            out[c] = pd.to_numeric(s, errors="coerce")
        else:
            out[c] = np.nan
    out["date"] = date_str
    out = out[out["code"].str.len() == 6]
    # 去掉停牌/无效行情行；部分交易日源数据 high/low 缺失，用开收盘兜底
    out = out[(out["close"] > 0) & (out["open"] > 0)].copy()
    if out.empty:
        return pd.DataFrame(columns=OUT_COLS)
    fallback_high = out[["open", "close"]].max(axis=1)
    fallback_low = out[["open", "close"]].min(axis=1)
    out["high"] = out["high"].where(out["high"].fillna(0) > 0, fallback_high)
    out["low"] = out["low"].where(out["low"].fillna(0) > 0, fallback_low)
    eps = 0.011
    o = out
    o["is_limit_up"] = (
        (o["limit_up_price"] > 0) & ((o["close"] - o["limit_up_price"]).abs() <= eps) & (o["pct_chg"] > 0.5)
    )
    o["is_limit_down"] = (
        (o["limit_down_price"] > 0) & ((o["close"] - o["limit_down_price"]).abs() <= eps) & (o["pct_chg"] < -0.5)
    )
    o["is_ditian"] = o["is_limit_up"] & (o["limit_down_price"] > 0) & ((o["low"] - o["limit_down_price"]).abs() <= eps)
    o["is_tiandi"] = o["is_limit_down"] & (o["limit_up_price"] > 0) & ((o["high"] - o["limit_up_price"]).abs() <= eps)
    o = o.drop_duplicates(subset=["code"], keep="last")
    return o[OUT_COLS]


def _load_existing(out_dir):
    files = sorted(Path(out_dir).glob("*.parquet"))
    if not files:
        return pd.DataFrame()
    frames = []
    for p in files:
        try:
            frames.append(pd.read_parquet(p))
        except Exception:
            continue
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def build(raw_dir, out_dir, full=False, only_dates=None):
    raw_dir = Path(raw_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(glob.glob(str(raw_dir / "*_收盘行情.csv")))
    parsed = []
    for f in files:
        m = re.search(r"(\d{4}-\d{2}-\d{2})", Path(f).name)
        if not m:
            continue
        d = m.group(1)
        if only_dates is not None and d not in only_dates:
            continue
        parsed.append((d, f))
    if not parsed:
        print("No raw close files found")
        return

    existing = _load_existing(out_dir)
    if not full and not existing.empty:
        max_date = str(existing["date"].max())
        todo = [(d, f) for d, f in parsed if d >= max_date]
        print(f"Incremental: existing {len(existing)} rows, max_date={max_date}, raw to parse={len(todo)}")
    else:
        todo = parsed
        existing = pd.DataFrame()
        print(f"Full build: raw files={len(todo)}")

    new_frames = []
    dates_ok = []
    for d, f in todo:
        df = _parse_day(f)
        if not df.empty:
            new_frames.append(df)
            dates_ok.append(d)
    if not new_frames:
        print("No valid rows parsed")
        return
    new_df = pd.concat(new_frames, ignore_index=True)
    if not existing.empty:
        # 覆盖重读日期（含当日重跑）
        drop_dates = set(new_df["date"].unique())
        existing = existing[~existing["date"].isin(drop_dates)]
        all_df = pd.concat([existing, new_df], ignore_index=True)
    else:
        all_df = new_df
    # 清理历史分片里已不存在的旧分片
    for p in out_dir.glob("*.parquet"):
        p.unlink()
    all_df = all_df.drop_duplicates(subset=["code", "date"], keep="last")
    all_df = all_df.sort_values(["code", "date"], kind="mergesort").reset_index(drop=True)
    for c in ("is_limit_up", "is_limit_down", "is_ditian", "is_tiandi"):
        all_df[c] = all_df[c].fillna(False).astype(bool)
    all_df["prefix"] = all_df["code"].str[:3]
    written = 0
    for prefix, g in all_df.groupby("prefix", sort=True):
        g = g.drop(columns=["prefix"])
        # 按日期分区排序，列顺序固定，便于压缩
        p = out_dir / f"{prefix}.parquet"
        g.to_parquet(p, index=False, compression="zstd")
        written += 1
    manifest = {
        "latest_date": str(all_df["date"].max()),
        "earliest_date": str(all_df["date"].min()),
        "dates": int(all_df["date"].nunique()),
        "rows": int(len(all_df)),
        "stocks": int(all_df["code"].nunique()),
        "shards": int(written),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    readme = (
        "# stock_daily 个股日线分片\n\n"
        "由 scripts/build_stock_daily.py 从 raw/*_收盘行情.csv 生成。\n"
        "按 6 位股票代码前三位分成 000~999.parquet；PC 个股档案只下载对应一个分片。\n\n"
        "字段：date, code, name, open, high, low, close, pre_close, pct_chg, "
        "amount(元), turnover_rate(%), amplitude(%), volume_ratio, float_mcap(亿), "
        "total_mcap(亿), limit_up_price, limit_down_price, is_limit_up, is_limit_down, "
        "is_ditian, is_tiandi。\n"
    )
    (out_dir / "README.md").write_text(readme, encoding="utf-8")
    print(f"Wrote {written} shards, rows={len(all_df)}, stocks={all_df['code'].nunique()}, "
          f"latest={manifest['latest_date']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", default=str(DEFAULT_RAW_DIR))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    ap.add_argument("--full", action="store_true", help="重读全部 raw 全量重建")
    ap.add_argument("--dates", default="", help="只重读指定日期，逗号分隔 YYYY-MM-DD")
    args = ap.parse_args()
    only = None
    if args.dates:
        only = {x.strip() for x in args.dates.split(",") if x.strip()}
    build(args.raw_dir, args.out_dir, full=args.full, only_dates=only)


if __name__ == "__main__":
    main()
