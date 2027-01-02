# -*- coding: utf-8 -*-
"""
tools/hf_sync.py

Streamlit 端按需数据层：数据仓已迁到 HuggingFace 公开数据集
`GAOH17/stock-monitor-data`（仓库里不再带 data/）。这里在读取本地
`data/raw/*.csv`、`data/同花顺所属概念更新/**` 时，若本地没有就从
HF 匿名拉取并落盘缓存，保证 ui/ui_main.py 在干净环境也能跑。
2026-12-27 起 `metadata/所属概念.csv` 也不再每日提交 GitHub，改为只存 HF，
Streamlit 首次读取时从 HF 拉最新版到 `data/metadata/所属概念.csv`（失败回退仓库旧副本）。

- 只读公开仓，匿名即可（如配置了 HF_TOKEN 会自动带上提升限额）。
- 仅处理 data/ 下的相对路径；仓库自带的 metadata / analysis_results 不受影响。
- 失败（404/超时）只返回 False，调用方按“文件不存在”的原逻辑降级。
"""
import logging
logger = logging.getLogger(__name__)
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = PROJECT_ROOT / 'data'

HF_DATASET = os.environ.get('HF_DATASET', 'GAOH17/stock-monitor-data')
HF_ENDPOINT = (os.environ.get('HF_ENDPOINT') or 'https://huggingface.co').rstrip('/')

# 允许按需拉取的 data 子目录（与 HF 仓库目录结构一致）
_ALLOWED_PREFIXES = ('raw/', '同花顺所属概念更新/', '情绪总表历史版本/', 'metadata/')

_lock = threading.Lock()
_negative = {}             # 远端暂不存在的相对路径 -> 过期时间戳（允许盘中稍后重试）
_NEGATIVE_TTL = 60         # 404/失败只缓存 60 秒，避免盘中文件刚生成却被永久拉黑
_siblings_cache = {'ts': 0.0, 'files': None}
_SIBLINGS_TTL = 600        # 远端文件清单缓存 10 分钟
_LAST_FETCH_ERROR = {}


def _headers():
    h = {'User-Agent': 'stock-monitor-streamlit/1.0'}
    tok = os.environ.get('HF_TOKEN')
    if tok:
        h['Authorization'] = 'Bearer ' + tok
    return h


def _rel(local_path) -> str:
    """把本地路径映射成 HF 仓内相对路径（必须在 data/ 下，否则返回 ''）。"""
    try:
        p = Path(local_path).resolve()
        rel = p.relative_to(DATA_ROOT.resolve()).as_posix()
    except Exception:
        return ''
    if not rel or rel.startswith('..'):
        return ''
    return rel


def _fetch_to_file(url: str, dest: Path, timeout: int = 30, retries: int = 2) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + '.part')
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=_headers())
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if getattr(resp, 'status', 200) != 200:
                    last_err = f'HTTP {getattr(resp, "status", "?")}'
                    continue
                with open(tmp, 'wb') as f:
                    while True:
                        chunk = resp.read(1 << 16)
                        if not chunk:
                            break
                        f.write(chunk)
            if tmp.stat().st_size == 0:
                tmp.unlink(missing_ok=True)
                last_err = 'empty body'
                continue
            os.replace(tmp, dest)
            _LAST_FETCH_ERROR.pop(str(dest), None)
            return True
        except urllib.error.HTTPError as e:
            last_err = f'HTTP {e.code}'
            if e.code == 404:
                break
        except Exception as e:                      # 超时 / 断网 / 写盘异常
            last_err = str(e)
        time.sleep(0.6 * (attempt + 1))
    try:
        tmp.unlink(missing_ok=True)
    except Exception:
        pass
    _LAST_FETCH_ERROR[str(dest)] = str(last_err or 'unknown')
    logger.warning(f'[hf_sync] 拉取失败 {url}: {last_err}')
    return False


def _is_negative(rel: str) -> bool:
    exp = _negative.get(rel)
    if exp is None:
        return False
    if time.time() < exp:
        return True
    _negative.pop(rel, None)
    return False


def ensure(local_path) -> bool:
    """确保 data/ 下某文件在本地存在（缺则从 HF 公开仓下载）。返回最终是否存在。"""
    p = Path(local_path)
    if p.exists() and p.stat().st_size > 0:
        return True
    rel = _rel(p)
    if not rel or not rel.startswith(_ALLOWED_PREFIXES):
        return p.exists()
    if _is_negative(rel):
        return p.exists()
    with _lock:
        if p.exists() and p.stat().st_size > 0:
            return True
        if _is_negative(rel):
            return p.exists()
        url = f'{HF_ENDPOINT}/datasets/{HF_DATASET}/resolve/main/{urllib.parse.quote(rel, safe="/")}'
        ok = _fetch_to_file(url, p)
        if not ok:
            _negative[rel] = time.time() + _NEGATIVE_TTL
        else:
            _negative.pop(rel, None)
            logger.debug(f'[hf_sync] 已从 HF 拉取 {rel}')
        return ok


def remote_files() -> list:
    """HF 数据仓文件清单（相对路径列表，进程内缓存 10 分钟）。失败返回 []。"""
    now = time.time()
    if _siblings_cache['files'] is not None and now - _siblings_cache['ts'] < _SIBLINGS_TTL:
        return _siblings_cache['files']
    url = f'{HF_ENDPOINT}/api/datasets/{HF_DATASET}'
    try:
        req = urllib.request.Request(url, headers=_headers())
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        files = [s.get('rfilename', '') for s in data.get('siblings', []) if s.get('rfilename')]
        _siblings_cache.update(ts=now, files=files)
        return files
    except Exception as e:
        logger.warning(f'[hf_sync] 读取远端文件清单失败: {e}')
        return _siblings_cache['files'] or []


def remote_raw_dates() -> list:
    """HF raw/ 下存在的行情日期（优先 *_收盘行情.csv / *_竞价行情.csv）。"""
    dates = set()
    for name in remote_files():
        if not name.startswith('raw/'):
            continue
        base = name[len('raw/'):]
        if base.endswith('_竞价行情.csv') or base.endswith('_收盘行情.csv'):
            dates.add(base[:10])
    return sorted(dates)


def ensure_raw_glob(pattern: str) -> list:
    """替代 DATA_DIR.glob(pattern)：本地已有文件 + HF 远端清单合并出文件名列表。"""
    names = set()
    if DATA_DIR_EXISTS():
        for f in DATA_ROOT.joinpath('raw').glob(pattern):
            names.add(f.name)
    for name in remote_files():
        if name.startswith('raw/'):
            base = name[len('raw/'):]
            if Path(base).match(pattern):
                names.add(base)
    return sorted(names)


_concept_cache = {'checked': False, 'path': None}


def ensure_concept():
    """返回最新「所属概念」文件路径。

    2026-12-27: 该文件每日更新量约 1.4MB，曾占 GitHub 仓库 95% 体积；现改为
    由 Actions 推到 HF 的 `metadata/所属概念.csv`，Streamlit 每个进程首次调用
    时拉一份到 `data/metadata/所属概念.csv`（不污染 Git 工作区）；拉取失败则
    依次回退本地缓存、仓库自带旧副本。返回 None 表示均不可用。
    """
    if _concept_cache['checked']:
        return _concept_cache['path']
    cache = DATA_ROOT / 'metadata' / '所属概念.csv'
    rel = 'metadata/所属概念.csv'
    url = f'{HF_ENDPOINT}/datasets/{HF_DATASET}/resolve/main/{urllib.parse.quote(rel, safe="/")}?download=true'
    if _fetch_to_file(url, cache, timeout=45, retries=1) and cache.exists() and cache.stat().st_size > 0:
        path = cache
    elif cache.exists() and cache.stat().st_size > 0:
        path = cache
    else:
        fallback = PROJECT_ROOT / 'metadata' / '所属概念.csv'
        path = fallback if fallback.exists() and fallback.stat().st_size > 0 else None
        if path is None:
            logger.warning('[hf_sync] 所属概念数据不可用：HF 拉取失败且本地无旧副本')
    _concept_cache.update(checked=True, path=path)
    return path


_metadata_cache = {}      # name -> 上次成功刷新时间戳
_metadata_neg = {}
_metadata_status = {}


def metadata_status(name: str) -> str:
    return _metadata_status.get(str(name or ''), '')


def ensure_metadata(name: str, max_age: int = 300):
    """按需刷新 HF metadata/<name> 到 data/metadata/<name>。

    每 max_age 秒最多刷新一次（与页面 cache_data TTL 对齐），失败时保留并返回本地缓存；
    优先使用与 raw 相同的 resolve URL（不带 query），主域名失败时回退 huggingface.co 直连。
    """
    name = str(name or '').lstrip('/')
    # 2027-01-02: 允许 metadata 下子目录（如 stock_daily/000.parquet）；仍拒绝路径穿越
    if not name or '..' in name or '\\' in name:
        return None
    cache = DATA_ROOT / 'metadata' / name
    last_ok = _metadata_cache.get(name)
    if last_ok and time.time() - last_ok < max_age and cache.exists() and cache.stat().st_size > 0:
        return cache
    if time.time() < _metadata_neg.get(name, 0):
        return cache if cache.exists() and cache.stat().st_size > 0 else None
    rel = f'metadata/{name}'
    quoted = urllib.parse.quote(rel, safe='/')
    bases = [HF_ENDPOINT]
    if HF_ENDPOINT.rstrip('/') != 'https://huggingface.co':
        bases.append('https://huggingface.co')
    ok = False
    for base in bases:
        url = f'{base.rstrip("/")}/datasets/{HF_DATASET}/resolve/main/{quoted}'
        ok = _fetch_to_file(url, cache, timeout=45, retries=1)
        if ok:
            break
    if ok and cache.exists() and cache.stat().st_size > 0:
        _metadata_cache[name] = time.time()
        _metadata_status[name] = 'ok'
        return cache
    _metadata_neg[name] = time.time() + _NEGATIVE_TTL
    _metadata_status[name] = _LAST_FETCH_ERROR.get(str(cache), 'download failed')
    return cache if cache.exists() and cache.stat().st_size > 0 else None


def ensure_metadata_file(rel_name: str, max_age: int = 300):
    """确保 metadata 下任意相对文件可用（支持子目录，如 stock_daily/000.parquet）。"""
    return ensure_metadata(rel_name, max_age=max_age)


def DATA_DIR_EXISTS() -> bool:
    try:
        return (DATA_ROOT / 'raw').is_dir()
    except Exception:
        return False