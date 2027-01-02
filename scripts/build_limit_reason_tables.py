#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 raw/*_收盘涨跌停.csv 全量重建历史涨停/跌停原因表。

输出（默认写到 data/metadata/，即 HF 数据仓 metadata/）：
  - 涨停原因历史.csv / 涨停原因最近.csv
  - 跌停原因历史.csv / 跌停原因最近.csv
  - README.md（从 docs/hf_metadata_README.md 拷贝）

设计：
  * 主表按 (股票代码, 日期) 一行，保留每日原始原因，不跨日去重；
  * 汇总表单独给出最近日期/最近原因，并把全部原因按日期倒序、按 + 标签去重；
  * 全量重建简单幂等，历史修订或补日期后重跑即可；
  * raw 原因缺失时仅用同花顺涨停日文件补空。
"""
import argparse
import glob
import re
import shutil
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAW_DIR = ROOT / "data" / "raw"
DEFAULT_OUT_DIR = ROOT / "data" / "metadata"
DEFAULT_THS_LIMIT_DIR = ROOT / "data" / "同花顺所属概念更新" / "涨停"
README_SRC = ROOT / "docs" / "hf_metadata_README.md"

UP_HISTORY_COLS = [
    "股票代码", "股票简称", "涨停日期", "涨停原因", "连续涨停天数",
    "首次涨停时间", "最终涨停时间", "是否ST",
]
UP_LATEST_COLS = [
    "股票代码", "股票简称", "最近涨停日", "最近涨停原因",
    "最近连板数", "涨停次数", "全部涨停原因",
]
DOWN_HISTORY_COLS = [
    "股票代码", "股票简称", "跌停日期", "跌停原因", "连续跌停天数",
    "首次跌停时间", "最终跌停时间", "是否ST",
]
DOWN_LATEST_COLS = [
    "股票代码", "股票简称", "最近跌停日", "最近跌停原因",
    "最近连续跌停天数", "跌停次数", "全部跌停原因",
]


def _clean_text(v):
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except Exception:
        pass
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none", "null", "-", "--") else s


def _norm6(v):
    s = _clean_text(v)
    if not s:
        return ""
    nums = re.findall(r"\d+", s)
    return nums[0].zfill(6)[-6:] if nums else ""


def _to_int(v, default=1):
    s = _clean_text(v)
    if not s:
        return default
    try:
        return int(float(s))
    except Exception:
        return default


def _read_csv(path):
    try:
        return pd.read_csv(path, encoding="utf-8-sig", dtype=str, low_memory=False)
    except UnicodeDecodeError:
        try:
            return pd.read_csv(path, encoding="gbk", dtype=str, low_memory=False)
        except Exception:
            return pd.DataFrame()
    except Exception:
        return pd.DataFrame()


def _pick_col(df, candidates):
    for c in candidates:
        if c in df.columns:
            return c
    return None


def _load_ths_reason_map(date_str, ths_limit_dir):
    """同花顺涨停日文件兜底：code -> 涨停原因类别。"""
    if not date_str or not ths_limit_dir:
        return {}
    p = Path(ths_limit_dir) / f"{date_str}.csv"
    if not p.exists():
        return {}
    df = _read_csv(p)
    if df.empty:
        return {}
    code_col = _pick_col(df, ["股票代码", "code", "代码"])
    reason_col = next((c for c in df.columns if "涨停原因类别" in str(c)), None)
    if not code_col or not reason_col:
        return {}
    out = {}
    for _, r in df.iterrows():
        code = _norm6(r.get(code_col))
        reason = _clean_text(r.get(reason_col))
        if code and reason:
            out[code] = reason
    return out


def _is_st(name):
    return "是" if "ST" in _clean_text(name).upper() else "否"


def _split_reason_tags(reason):
    s = _clean_text(reason).replace("＋", "+")
    return [p.strip() for p in s.split("+") if p.strip() and p.strip() not in ("-", "—")]


def _collect(raw_dir, ths_limit_dir):
    up_rows, down_rows = [], []
    files = sorted(glob.glob(str(Path(raw_dir) / "*_收盘涨跌停.csv")))
    for f in files:
        m = re.search(r"(\d{4}-\d{2}-\d{2})", Path(f).name)
        if not m:
            continue
        date_str = m.group(1)
        df = _read_csv(f)
        if df.empty:
            continue
        code_col = _pick_col(df, ["股票代码", "code", "代码"])
        name_col = _pick_col(df, ["股票简称", "股票名称", "name"])
        if not code_col:
            continue
        kind_col = "涨跌停" if "涨跌停" in df.columns else None
        kind = df[kind_col].fillna("").astype(str).str.strip() if kind_col else pd.Series("", index=df.index)

        up_mask = (kind == "涨停") if kind_col else (df.get("涨停原因类别", pd.Series("", index=df.index)).fillna("").astype(str).str.strip() != "")
        up_df = df[up_mask]
        if not up_df.empty:
            fb = _load_ths_reason_map(date_str, ths_limit_dir)
            for _, r in up_df.iterrows():
                code = _norm6(r.get(code_col))
                if not code:
                    continue
                name = _clean_text(r.get(name_col))
                reason = _clean_text(r.get("涨停原因类别"))
                if not reason:
                    reason = fb.get(code, "")
                up_rows.append({
                    "股票代码": code,
                    "股票简称": name,
                    "涨停日期": date_str,
                    "涨停原因": reason,
                    "连续涨停天数": _to_int(r.get("连续涨停天数"), 1),
                    "首次涨停时间": _clean_text(r.get("首次涨停时间")),
                    "最终涨停时间": _clean_text(r.get("最终涨停时间")),
                    "是否ST": _is_st(name),
                })

        down_mask = (kind == "跌停") if kind_col else (df.get("跌停原因类型", pd.Series("", index=df.index)).fillna("").astype(str).str.strip() != "")
        down_df = df[down_mask]
        if not down_df.empty:
            for _, r in down_df.iterrows():
                code = _norm6(r.get(code_col))
                if not code:
                    continue
                name = _clean_text(r.get(name_col))
                down_rows.append({
                    "股票代码": code,
                    "股票简称": name,
                    "跌停日期": date_str,
                    "跌停原因": _clean_text(r.get("跌停原因类型")),
                    "连续跌停天数": _to_int(r.get("连续跌停天数"), 1),
                    "首次跌停时间": _clean_text(r.get("首次跌停时间")),
                    "最终跌停时间": _clean_text(r.get("最终跌停时间")),
                    "是否ST": _is_st(name),
                })

    up = pd.DataFrame(up_rows, columns=UP_HISTORY_COLS)
    if not up.empty:
        up = up.drop_duplicates(["股票代码", "涨停日期"], keep="last")
        up = up.sort_values(["股票代码", "涨停日期"], ascending=[True, False]).reset_index(drop=True)
    down = pd.DataFrame(down_rows, columns=DOWN_HISTORY_COLS)
    if not down.empty:
        down = down.drop_duplicates(["股票代码", "跌停日期"], keep="last")
        down = down.sort_values(["股票代码", "跌停日期"], ascending=[True, False]).reset_index(drop=True)
    return up, down, len(files)


def _build_latest(long_df, date_col, reason_col, board_col, hist_cols, latest_cols,
                  latest_date_col, latest_reason_col, latest_board_col, count_col, all_col):
    if long_df is None or long_df.empty:
        return pd.DataFrame(columns=latest_cols)
    rows = []
    df = long_df.sort_values(["股票代码", date_col], ascending=[True, False])
    for code, g in df.groupby("股票代码", sort=False):
        first = g.iloc[0]
        seen, seen_set = [], set()
        for reason in g[reason_col].tolist():
            for tag in _split_reason_tags(reason):
                if tag not in seen_set:
                    seen_set.add(tag)
                    seen.append(tag)
        rows.append({
            "股票代码": code,
            "股票简称": first.get("股票简称", ""),
            latest_date_col: first.get(date_col, ""),
            latest_reason_col: first.get(reason_col, ""),
            latest_board_col: first.get(board_col, 1),
            count_col: int(len(g)),
            all_col: "+".join(seen),
        })
    out = pd.DataFrame(rows, columns=latest_cols)
    if not out.empty:
        out = out.sort_values([latest_date_col, "股票代码"], ascending=[False, True]).reset_index(drop=True)
    return out


def build(raw_dir, out_dir, ths_limit_dir, write_readme=True):
    raw_dir, out_dir = Path(raw_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    up, down, n_files = _collect(raw_dir, Path(ths_limit_dir) if ths_limit_dir else None)
    up_latest = _build_latest(
        up, "涨停日期", "涨停原因", "连续涨停天数", UP_HISTORY_COLS, UP_LATEST_COLS,
        "最近涨停日", "最近涨停原因", "最近连板数", "涨停次数", "全部涨停原因",
    )
    down_latest = _build_latest(
        down, "跌停日期", "跌停原因", "连续跌停天数", DOWN_HISTORY_COLS, DOWN_LATEST_COLS,
        "最近跌停日", "最近跌停原因", "最近连续跌停天数", "跌停次数", "全部跌停原因",
    )
    up.to_csv(out_dir / "涨停原因历史.csv", index=False, encoding="utf-8-sig")
    up_latest.to_csv(out_dir / "涨停原因最近.csv", index=False, encoding="utf-8-sig")
    down.to_csv(out_dir / "跌停原因历史.csv", index=False, encoding="utf-8-sig")
    down_latest.to_csv(out_dir / "跌停原因最近.csv", index=False, encoding="utf-8-sig")
    if write_readme and README_SRC.exists():
        shutil.copyfile(README_SRC, out_dir / "README.md")
    return {
        "raw_files": n_files,
        "up_history": len(up), "up_stocks": len(up_latest),
        "down_history": len(down), "down_stocks": len(down_latest),
        "up_range": (up["涨停日期"].min(), up["涨停日期"].max()) if not up.empty else ("", ""),
        "down_range": (down["跌停日期"].min(), down["跌停日期"].max()) if not down.empty else ("", ""),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", default=str(DEFAULT_RAW_DIR))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    ap.add_argument("--ths-limit-dir", default=str(DEFAULT_THS_LIMIT_DIR))
    ap.add_argument("--no-readme", action="store_true")
    args = ap.parse_args()
    stat = build(args.raw_dir, args.out_dir, args.ths_limit_dir, write_readme=not args.no_readme)
    print(
        f"[limit-reason] raw_files={stat['raw_files']} "
        f"涨停={stat['up_history']}行/{stat['up_stocks']}只 {stat['up_range'][0]}~{stat['up_range'][1]} "
        f"跌停={stat['down_history']}行/{stat['down_stocks']}只 {stat['down_range'][0]}~{stat['down_range'][1]}"
    )


if __name__ == "__main__":
    main()
