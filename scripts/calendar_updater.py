#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交易日历自动更新（零依赖，仅标准库 urllib/re/datetime）。

数据源：上交所官网「休市安排」页（纯 HTML，无需 JS/第三方库）
（GitHub 版：由 .github/workflows/update_calendar.yml 每年 12 月 15-31 日及 1 月 1-5 日每天 20:00 北京跑）
  https://www.sse.com.cn/disclosure/dealinstruc/closed/
  每年 12 月中下旬发布次年「XXXX年休市安排」表格（去年为 12-17~12-22）。

逻辑：
  1. 目标年份 = metadata/交易日历.csv 里已有最大年份 + 1；
  2. 抓上交所页面：没有目标年份的休市安排 → not_published（不改文件，下周再试）；
  3. 有 → 解析各假期「X月Y日（周Z）至A月B日（周C）休市」得到休市日；
  4. 交易日 = 当年所有周一~周五 去掉 休市日（周末一律不是交易日，含调休上班的周末）；
  5. 校验通过才追加写入 metadata/交易日历.csv（保持原格式：表头 trade_date +
     每行 YYYY-MM-DD、升序、LF 换行），调用方负责提交推送。

任何失败只返回 error 状态，绝不抛异常打断代码表周更任务。
"""
import datetime
import os
import re
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CAL_PATH = os.path.join(ROOT, "metadata", "交易日历.csv")

SSE_CAL_URL = "https://www.sse.com.cn/disclosure/dealinstruc/closed/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Referer": "https://www.sse.com.cn/",
}
HOLIDAY_KEYS = ("元旦", "春节", "清明", "劳动", "端午", "中秋", "国庆")


def log_noop(msg):
    print(msg)


# ---------------- 抓取 ----------------
def fetch_html(url, timeout=20, tries=2):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                return raw.decode("gbk", "ignore")
        except Exception as e:  # noqa
            last = e
    raise RuntimeError("抓取失败 %s: %s" % (url, last))


# ---------------- 解析 ----------------
def load_calendar(path):
    """读 metadata/交易日历.csv，返回 (dates:list[str] 升序, header:str)。"""
    header = "trade_date"
    dates = []
    if not os.path.exists(path):
        return dates, header
    with open(path, encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    if lines and not re.search(r"\d{4}[-]?\d{2}[-]?\d{2}", lines[0]):
        header = lines[0].strip() or header
        lines = lines[1:]
    for ln in lines:
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", ln) or re.search(r"(\d{4})(\d{2})(\d{2})", ln)
        if m:
            dates.append("%s-%s-%s" % m.groups())
    return sorted(set(dates)), header


def save_calendar(path, dates, header="trade_date"):
    """按原有格式写回：header + 每行 YYYY-MM-DD，升序，LF 换行，utf-8 无 BOM。"""
    dates = sorted(set(dates))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write((header or "trade_date").strip() + "\n")
        for d in dates:
            f.write(d + "\n")
    os.replace(tmp, path)


def _plain(html):
    """去标签成纯文本（保留文字），用于定位与句子解析。"""
    t = re.sub(r"<script.*?</script>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&")
    return t


def find_year_text(html, year):
    """找目标年份的休市安排文本段，同时找年度公告链接。
    返回 (seg, link)：
      - seg 非 None：主页面里出现「YYYY年休市安排」（可能是表格，也可能只是公告标题，调用方需解析校验）；
      - link 非 None：页面上有「关于YYYY年休市安排的公告」链接（主页表格未上时，正文在链接里）；
      - (None, None) 表示页面完全没有该年份痕迹（尚未发布）。"""
    plain = _plain(html)
    key = "%d年休市安排" % year
    seg = None
    idx = plain.find(key)
    if idx >= 0:
        nxt = plain.find("年休市安排", idx + len(key))
        seg = plain[idx: nxt if nxt > idx else idx + 8000][:8000]
    link = None
    m = re.search(r'<a[^>]+href="([^"]+)"[^>]*title="[^"]*%d年休市安排[^"]*公告[^"]*"' % year, html)
    if not m:
        m = re.search(r'<a[^>]+title="[^"]*%d年休市安排[^"]*公告[^"]*"[^>]*href="([^"]+)"' % year, html)
    if m:
        href = m.group(1).strip()
        if href.startswith("http"):
            link = href
        elif href.startswith("/"):
            link = "https://www.sse.com.cn" + href
        else:
            link = "https://www.sse.com.cn/" + href.lstrip("./")
    return seg, link


def extract_closed_dates(text, year):
    """从休市安排文本里抽休市日期（含区间）。返回 set[datetime.date]。"""
    closed = set()
    # 句子切分：句号/分号/换行（表格行间无标点时兜底换行）
    for sent in re.split(r"[。；;\n]", text):
        if "休市" not in sent or "月" not in sent:
            continue
        # 区间：X月Y日（周..）至 A月B日（周..）休市
        for m in re.finditer(
                r"(?<!\d)(\d{1,2})月(\d{1,2})日[^，。至]*?至\s*(\d{1,2})月(\d{1,2})日[^，。]*?休市", sent):
            m1, d1, m2, d2 = map(int, m.groups())
            try:
                a = datetime.date(year, m1, d1)
                b = datetime.date(year, m2, d2)
            except ValueError:
                continue
            if a > b or (b - a).days > 30:
                continue
            while a <= b:
                closed.add(a)
                a += datetime.timedelta(days=1)
        # 单日：X月Y日（周..）休市 / X月Y日休市
        for m in re.finditer(r"(?<!\d)(\d{1,2})月(\d{1,2})日\s*(?:（[^）]*）)?\s*(?:为[^，。]*)?休市", sent):
            m1, d1 = map(int, m.groups())
            try:
                closed.add(datetime.date(year, m1, d1))
            except ValueError:
                continue
    return closed


def build_trading_days(year, closed):
    """当年交易日 = 周一~周五 去掉 休市日（周末一律不是交易日）。"""
    days = []
    d = datetime.date(year, 1, 1)
    end = datetime.date(year, 12, 31)
    while d <= end:
        if d.weekday() < 5 and d not in closed:
            days.append(d)
        d += datetime.timedelta(days=1)
    return days


def parse_year_from_text(text, year):
    """从休市安排文本解析并校验。返回 dict(ok, closed, trading, reason)。"""
    have = [k for k in HOLIDAY_KEYS if k in text]
    if len(have) < 6:
        return {"ok": False, "reason": "假期关键字不全：%s（识别到 %d/7）" % ("、".join(have), len(have))}
    closed = extract_closed_dates(text, year)
    trading = build_trading_days(year, closed)
    if not (230 <= len(trading) <= 260):
        return {"ok": False, "reason": "交易日数量异常：%d 天（应在 230~260）" % len(trading)}
    return {"ok": True, "closed": closed, "trading": trading, "reason": ""}


# ---------------- 主入口 ----------------
def update_calendar(log=log_noop, dry_run=False, calendar_path=None, html=None, year=None):
    """检查并更新交易日历。返回 dict(status, year, added, total, message)。
    status: updated / uptodate / not_published / error
    - html 参数用于测试（传页面 HTML 则不联网）；dry_run 只解析不写文件。"""
    path = calendar_path or CAL_PATH
    try:
        dates, header = load_calendar(path)
        years = [int(d[:4]) for d in dates]
        max_year = max(years) if years else datetime.datetime.now().year
        if year:
            target = int(year)
        else:
            now = datetime.datetime.now()
            # 已覆盖到明年及以后（如 2026-12 已补进 2027）→ 不再往上找 2028
            if max_year >= now.year + 1:
                return {"status": "uptodate", "year": max_year, "added": 0, "total": len(dates),
                        "message": "已有 %d 年（末日 %s），无需更新" % (max_year, dates[-1] if dates else "-")}
            # 当年日历完整且未到 11 月：次年休市安排一般 12 月中下旬才公布，不抓页面
            if max_year >= now.year and now.month < 11:
                return {"status": "uptodate", "year": max_year, "added": 0, "total": len(dates),
                        "message": "%d 年日历已覆盖到 %s，无需更新（11 月起再检查次年）" % (max_year, dates[-1] if dates else "-")}
            target = max_year + 1
        if target <= max_year:
            return {"status": "uptodate", "year": target, "added": 0,
                    "total": len(dates), "message": "已有 %d 年（末日 %s），无需更新" % (target, dates[-1] if dates else "-")}

        page = html
        if page is None:
            try:
                page = fetch_html(SSE_CAL_URL)
            except Exception as e:
                return {"status": "error", "year": target, "added": 0, "total": len(dates),
                        "message": "抓取上交所页面失败（下周再试）：%s" % e}

        seg, link = find_year_text(page, target)
        res = parse_year_from_text(seg, target) if seg is not None else None
        # 主页命中的可能只是「关于YYYY年休市安排的公告」标题（正文在公告页），
        # 或主页表格尚未更新 → 解析不通过且存在公告链接时，联网抓公告正文再试一次
        if (res is None or not res["ok"]) and link and html is None:
            try:
                page2 = fetch_html(link)
            except Exception as e:
                return {"status": "error", "year": target, "added": 0, "total": len(dates),
                        "message": "抓取年度公告页失败（下周再试）：%s" % e}
            res2 = parse_year_from_text(_plain(page2), target)
            if res2["ok"]:
                res = res2
        if res is None:
            return {"status": "not_published", "year": target, "added": 0, "total": len(dates),
                    "message": "%d 年休市安排尚未发布（上交所页面仍无 %d 年表格/公告），下周再试" % (target, target)}
        if not res["ok"]:
            return {"status": "error", "year": target, "added": 0, "total": len(dates),
                    "message": "%d 年休市安排解析校验未通过（未写文件，请人工核对）：%s" % (target, res["reason"])}

        new_dates = [d.isoformat() for d in res["trading"]]
        assert all(d.startswith("%d-" % target) for d in new_dates)
        added = [d for d in new_dates if d not in set(dates)]
        merged = sorted(set(dates) | set(new_dates))
        if not dry_run:
            save_calendar(path, merged, header)
        msg = "已解析 %d 年：休市日 %d 个，交易日 %d 天（新增 %d），末日 %s" % (
            target, len(res["closed"]), len(new_dates), len(added), merged[-1])
        return {"status": "updated", "year": target, "added": len(added),
                "total": len(merged), "message": msg, "new_dates": new_dates}
    except Exception as e:  # 绝不打断周更任务
        return {"status": "error", "year": year or 0, "added": 0, "total": 0,
                "message": "交易日历更新异常：%s" % e}


if __name__ == "__main__":
    r = update_calendar()
    print(r.get("status"), r.get("message"))
