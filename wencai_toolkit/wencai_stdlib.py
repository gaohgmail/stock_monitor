# -*- coding: utf-8 -*-
"""
wencai_stdlib.py —— 纯 Python 标准库版问财查询客户端（不依赖 pandas / requests / pydash / pywencai）

相对 lib/pywencai（pywencai-enhanced）的区别：
  - 只用标准库：urllib（HTTP 表单 POST）、json、csv、subprocess、argparse
  - 只用一份 hexin-v.bundle.js + 本机 Node（node 只负责生成 hexin-v token，约 0.1s）
    token 优先顺序：--token > 环境变量 IWENCAI_HEXIN_V > cookie 里的 v=... > node 跑 bundle
    如果既没有 node 也没有 token，会明确报错，不会静默回空表。
  - 直接输出 Python 字典列表 / CSV，可当库用：

        sys.path.insert(0, r"...\\行情与情绪归档\\问财工具\\scripts")
        import wencai_stdlib
        res = wencai_stdlib.fetch("2026年11月3日竞价涨幅 竞价金额 竞价未匹配金额 竞价未匹配量",
                                  query_type="stock")     # 自动全量翻页
        print(res.row_count, len(res.rows), res.columns)
        wencai_stdlib.write_csv(res, "out.csv")

已知限制（与 pywencai-enhanced 一致）：
  - perpage 最大 100；未登录也能翻页（本项目实测 2026-12）。
  - 返回的 `最新价` / `最新涨跌幅` 是查询当天现值，不是历史日值，必须丢弃；
    历史值只认带 `[YYYYMMDD]` 后缀的列。
  - 仅解析 xuangu_tableV1（股票/指数表格）；其它组件会报错并提示改用 pywencai。
  - 未登录时部分收费字段（charge_data）可能为 0 行/空值。

用法示例：
  py wencai_stdlib.py "2026年11月3日竞价涨幅 竞价金额 竞价未匹配金额 竞价未匹配量" --out 2026-11-03.csv
  py wencai_stdlib.py "2026年10月22日 上证指数 深证成指 创业板指 科创50 前收盘价 开盘价 收盘价 涨跌幅" --query-type zhishu --loop 1
  py wencai_stdlib.py "问句" --loop 2 --perpage 50 --max-pages 2
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
LIB_DIR = os.path.join(os.path.dirname(HERE), 'lib')
BUNDLE_PATH = os.path.join(LIB_DIR, 'pywencai', 'hexin-v.bundle.js')
BUNDLE_CANDIDATES = [
    os.path.join(HERE, 'hexin-v.bundle.js'),          # 单文件自包含：拷走 scripts 即可
    os.path.join(LIB_DIR, 'pywencai', 'hexin-v.bundle.js'),
]
ROBOT_URL = 'https://www.iwencai.com/unifiedwap/unified-wap/v2/result/get-robot-data'
LANDING_URL = 'https://www.iwencai.com/gateway/urp/v7/landing/getDataList'
ADD_INFO = '{"urp":{"scene":1,"company":1,"business":1},"contentType":"json","searchInfo":true}'
LOG_INFO = '{"input_type":"click"}'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/134.0 Safari/537.36')
_CTRL_KEYS = {
    'cookie', 'user_agent', 'request_params', 'retry', 'sleep', 'log', 'strict', 'pro', 'find',
    'loop', 'no_detail', 'page', 'perpage', 'trace_debug', 'throughFirst', 'tag', 'entity',
    'remove_switch', 'question_labels', 'robot_kyc', 'w', 'qid', 'scene_val', 'source_type',
    'urp', 'business', 'comp_id', 'uuid', 'query',
}


@dataclass
class WencaiResult:
    question: str
    query_type: str
    columns: List[str] = field(default_factory=list)
    rows: List[Dict[str, Any]] = field(default_factory=list)
    row_count: int = 0
    show_type: str = ''
    raw_columns: List[Dict[str, Any]] = field(default_factory=list)

    def to_dicts(self) -> List[Dict[str, Any]]:
        """按 columns 顺序输出纯 dict（去掉额外的非表头键，如 code/market_code）。"""
        return [{c: r.get(c) for c in self.columns} for r in self.rows]


class WencaiError(RuntimeError):
    pass


def _resolve_token(token: Optional[str] = None, cookie: Optional[str] = None,
                   bundle: str = BUNDLE_PATH) -> str:
    """生成/获取 hexin-v token。只依赖 node（或外部传入 token / cookie 中的 v=...）。"""
    if token:
        return token.strip()
    env = os.environ.get('IWENCAI_HEXIN_V') or ''
    if env.strip():
        return env.strip()
    if cookie and 'v=' in cookie:
        for part in cookie.split(';'):
            k, _, v = part.strip().partition('=')
            if k == 'v' and v:
                return v
    bundle_file = ''
    for cand in [bundle] + BUNDLE_CANDIDATES:
        if cand and os.path.isfile(cand):
            bundle_file = cand
            break
    if not bundle_file:
        raise WencaiError(
            '找不到 hexin-v.bundle.js（已找 %s）\n'
            '请保留 问财工具/scripts/hexin-v.bundle.js，或用 --token / 环境变量 IWENCAI_HEXIN_V 提供 token'
            % BUNDLE_CANDIDATES)
    try:
        r = subprocess.run(['node', bundle_file], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=15)
    except FileNotFoundError:
        raise WencaiError('本机没有 node，无法生成 hexin-v token；可安装 Node.js，'
                          '或用 --token / IWENCAI_HEXIN_V / 带 v=... 的登录 cookie')
    except Exception as e:  # noqa: BLE001
        raise WencaiError('node 生成 hexin-v 失败: %r' % (e,))
    tok = r.stdout.decode('utf-8', 'ignore').strip()
    if not tok:
        raise WencaiError('node 生成 hexin-v 返回为空，bundle 可能损坏')
    return tok


def _resolve_cookie(cookie: Optional[str] = None) -> str:
    if cookie:
        return cookie.replace('\r', '').replace('\n', ' ').strip()
    env = os.environ.get('IWENCAI_COOKIE')
    if env:
        return env.replace('\r', '').replace('\n', ' ').strip()
    p = os.path.join(HERE, 'wencai_cookie.txt')
    if os.path.isfile(p):
        s = open(p, encoding='utf-8', errors='ignore').read()
        return s.replace('\r', '').replace('\n', ' ').strip()
    return ''


def _post_form(url: str, form: Dict[str, Any], token: str, question: str,
               cookie: str = '', timeout: int = 30) -> Dict[str, Any]:
    headers = {
        'User-Agent': UA,
        'Referer': 'https://www.iwencai.com/unifiedwap/result?w=' + urllib.parse.quote(question),
        'Origin': 'https://www.iwencai.com',
        'X-Requested-With': 'XMLHttpRequest',
        'hexin-v': token,
        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
        'Accept': 'application/json, text/plain, */*',
    }
    if cookie:
        headers['Cookie'] = cookie
    body = urllib.parse.urlencode({k: ('' if v is None else v) for k, v in form.items()}).encode()
    req = urllib.request.Request(url, data=body, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode('utf-8', 'ignore')
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise _AuthError('HTTP %s' % e.code)
        raise WencaiError('HTTP %s: %s' % (e.code, e.read().decode('utf-8', 'ignore')[:200]))
    try:
        j = json.loads(text)
    except Exception:  # noqa: BLE001
        raise WencaiError('返回不是 JSON（可能是 HTML 壳/验证页）: %s' % text[:200])
    return j


class _AuthError(Exception):
    pass


def _extract_table(payload: Dict[str, Any], *, page_mode: bool = False) -> Dict[str, Any]:
    """从 robot / getDataList 响应中取出 components[0] 的 table 数据。"""
    if page_mode:
        comps = (payload.get('answer') or {}).get('components') or []
        if not comps:
            raise WencaiError('分页响应缺 answer.components: %s' % str(payload)[:200])
        comp = comps[0]
    else:
        ans = (payload.get('data') or {}).get('answer') or []
        if not ans:
            raise WencaiError('robot 响应缺 answer: %s' % str(payload)[:200])
        txt = (ans[0] or {}).get('txt') or []
        if not txt:
            raise WencaiError('robot 响应缺 answer.txt: %s' % str(payload)[:200])
        comps = (txt[0].get('content') or {}).get('components') or []
        if not comps:
            raise WencaiError('robot 响应缺 components: %s' % str(payload)[:200])
        comp = comps[0]
    show_type = comp.get('show_type') or ''
    data = comp.get('data') or {}
    if show_type not in ('xuangu_tableV1', 'tableV1') or not isinstance(data.get('datas'), list):
        raise WencaiError(
            '暂不支持的组件类型 show_type=%r（本脚本只解析 xuangu_tableV1 / tableV1 表格）' % show_type)
    cols = data.get('columns') or []
    keys = [c.get('key') for c in cols if isinstance(c, dict)]
    rows = [r for r in data.get('datas') or [] if isinstance(r, dict)]
    meta = data.get('meta') or {}
    try:
        row_count = int(meta.get('extra', {}).get('row_count') or len(rows))
    except Exception:  # noqa: BLE001
        row_count = len(rows)
    footer = ((comp.get('config') or {}).get('other_info') or {}).get('footer_info') or {}
    return {'show_type': show_type, 'keys': keys, 'cols': cols, 'rows': rows,
            'row_count': row_count, 'footer_url': footer.get('url') or ''}


def _page_form(footer_url: str, question: str, query_type: str, page: int,
               perpage: int) -> Dict[str, Any]:
    up = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(footer_url).query))
    form = {k: v for k, v in up.items() if k not in _CTRL_KEYS}
    form.update({
        'query': question,
        'query_type': query_type or up.get('query_type') or 'stock',
        'perpage': perpage,
        'page': page,
        'comp_id': up.get('comp_id', ''),
        'uuid': up.get('uuid', ''),
        'business_cat': up.get('business_cat', 'stock'),
    })
    return form


def fetch(question: str, query_type: str = 'stock', loop: Any = True, perpage: int = 100,
          cookie: Optional[str] = None, token: Optional[str] = None,
          max_pages: Optional[int] = None, timeout: int = 30, retry: int = 3,
          sleep: float = 0.0, log: bool = False, bundle: str = BUNDLE_PATH) -> WencaiResult:
    """查询问财并返回表格结果。

    loop: True 或 -1 全量翻页；False / 0 只取首屏；整数 N 取前 N 页（perpage*N 行）。
    perpage: 每页行数，最大 100（问财硬上限）。
    """
    perpage = max(1, min(int(perpage or 100), 100))
    cookie = _resolve_cookie(cookie)
    tok = _resolve_token(token, cookie, bundle)

    def _call(url: str, form: Dict[str, Any], page_mode: bool) -> Dict[str, Any]:
        nonlocal tok
        last = None
        for attempt in range(retry + 1):
            try:
                payload = _post_form(url, form, tok, question, cookie, timeout)
                if not page_mode and payload.get('status') not in (None, 0, '0') and \
                        ('401' in json.dumps(payload, ensure_ascii=False) or
                         '403' in json.dumps(payload, ensure_ascii=False)):
                    raise _AuthError('status=%r' % payload.get('status'))
                return payload
            except _AuthError as e:
                last = e
                tok = _resolve_token(None if token is None else token, cookie, bundle)
                if token:  # 外部固定 token 无法刷新时直接报错
                    raise WencaiError('鉴权失败且使用的是固定 token: %r' % (e,))
                time.sleep(0.3 + attempt * 0.5)
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last = e
                time.sleep(0.5 + attempt * 0.8)
        raise WencaiError('请求失败（重试 %d 次）: %r' % (retry, last))

    robot_form = {
        'add_info': ADD_INFO,
        'perpage': perpage,
        'page': 1,
        'source': 'Ths_iwencai_Xuangu',
        'log_info': LOG_INFO,
        'version': '2.0',
        'secondary_intent': query_type,
        'question': question,
    }
    if log:
        print('[robot] %s' % question, file=sys.stderr)
    rj = _call(ROBOT_URL, robot_form, page_mode=False)
    first = _extract_table(rj, page_mode=False)

    cols = first['keys']
    rows: List[Dict[str, Any]] = list(first['rows'])
    row_count = int(first['row_count'] or 0)
    footer_url = first['footer_url']

    # 决定要翻几页（注意 bool 是 int 子类：loop=1 表示前 1 页，不能写成 loop in (True, ...)）
    if loop is True or loop is None or loop == -1:
        want_pages = None
    elif loop is False or loop == 0:
        want_pages = 1
    else:
        want_pages = int(loop)
    if max_pages:
        want_pages = max_pages if want_pages is None else min(want_pages, max_pages)
    if want_pages is None:
        total_pages = (row_count + perpage - 1) // perpage if row_count else 1
    else:
        total_pages = want_pages
    total_pages = max(1, total_pages)

    if footer_url and total_pages > 1:
        for page in range(2, total_pages + 1):
            if sleep:
                time.sleep(sleep)
            form = _page_form(footer_url, question, query_type, page, perpage)
            if log:
                print('[page %d/%d]' % (page, total_pages), file=sys.stderr)
            pj = _call(LANDING_URL, form, page_mode=True)
            try:
                tb = _extract_table(pj, page_mode=True)
            except WencaiError as e:
                # 最后一页越界时问财可能返回 -8302/空组件
                if page * perpage - perpage >= row_count:
                    break
                raise e
            if not tb['rows']:
                break
            rows.extend(tb['rows'])
            if not cols and tb['keys']:
                cols = tb['keys']

    return WencaiResult(question=question, query_type=query_type, columns=cols, rows=rows,
                        row_count=row_count or len(rows), show_type=first['show_type'],
                        raw_columns=first['cols'])


def write_csv(res: WencaiResult, path: str, columns: Optional[List[str]] = None) -> int:
    cols = columns or res.columns
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
        w.writeheader()
        n = 0
        for r in res.rows:
            w.writerow({c: r.get(c, '') for c in cols})
            n += 1
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='纯标准库版问财查询（wencai_stdlib）')
    ap.add_argument('question', help='问句，如 "2026年11月3日竞价涨幅 竞价金额"')
    ap.add_argument('--query-type', default='stock', help='stock / zhishu 等，默认 stock')
    ap.add_argument('--loop', type=int, default=-1,
                    help='-1 全量翻页（默认）；0 只首屏；N 取前 N 页')
    ap.add_argument('--perpage', type=int, default=100, help='每页行数，最大 100')
    ap.add_argument('--max-pages', type=int, default=0, help='最多翻几页（0 不限）')
    ap.add_argument('--out', help='输出 CSV 路径（utf-8-sig）')
    ap.add_argument('--cookie', help='登录 cookie 整串（可选）')
    ap.add_argument('--token', help='hexin-v token（可选，默认用 node 生成）')
    ap.add_argument('--sleep', type=float, default=0.0, help='翻页间隔秒')
    ap.add_argument('--timeout', type=int, default=30)
    ap.add_argument('--retry', type=int, default=3)
    args = ap.parse_args(argv)

    try:
        res = fetch(args.question, query_type=args.query_type, loop=args.loop,
                    perpage=args.perpage, cookie=args.cookie, token=args.token,
                    max_pages=args.max_pages or None, timeout=args.timeout,
                    retry=args.retry, sleep=args.sleep, log=True)
    except WencaiError as e:
        print('ERROR: %s' % e, file=sys.stderr)
        return 2
    print('question : %s' % res.question)
    print('show_type: %s' % res.show_type)
    print('row_count: %s  fetched: %d  unique(股票代码): %s' % (
        res.row_count, len(res.rows),
        len({r.get('股票代码') for r in res.rows if r.get('股票代码')})))
    print('columns  : %d  %s' % (len(res.columns), res.columns))
    if args.out:
        n = write_csv(res, args.out)
        print('已写入 %s（%d 行）' % (args.out, n))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
