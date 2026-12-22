# wencai_toolkit（GitHub 版，零第三方依赖）

来源：`行情与情绪归档/问财工具/`（也在云效 `wencai-toolkit` 仓库有一份完整备份）。
这里只放 GitHub Actions 需要的两部分，避免把 5MB 的 pywencai-enhanced 备份重复塞进本仓库：

| 文件 | 作用 |
|---|---|
| `wencai_stdlib.py` | 纯 Python 标准库问财客户端（`urllib` 表单 POST + 自动翻页，perpage=100） |
| `hexin-v.bundle.js` | 生成 `hexin-v` token，由 `node` 执行（GitHub Runner 自带 Node） |
| `wencai_compat.py` | 兼容层：`get(question=..., loop=True) -> pandas.DataFrame`，替代 PyPI 的 `pywencai` |

## 为什么换掉 PyPI 的 pywencai

- PyPI 版 0.13.1 仍打旧接口 `/customized/chart/get-robot-data`，现在固定 403，解析时抛
  `'NoneType' object has no attribute 'get'`。
- 问财新接口是 `POST /unifiedwap/unified-wap/v2/result/get-robot-data` + `hexin-v` 头；
  本目录 `wencai_stdlib.py` 已经封好，无需 cookie、无需 pip install。

## 脚本怎么用

`main.py` 与 `update_concepts_daily.py` 已改为：

```python
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'wencai_toolkit'))
import wencai_compat as pywencai
df = pywencai.get(question='昨日涨跌停', loop=True)
```

## 自检

```bash
python wencai_toolkit/wencai_stdlib.py "2026年12月3日涨停" --loop 1 --perpage 5
python - <<'PY'
import sys; sys.path.insert(0, 'wencai_toolkit')
import wencai_compat as p
for q in ['昨日涨跌停', '本月上市的新股', '2026年12月21日所属概念']:
    df = p.get(question=q, loop=1)
    print(q, df.shape, list(df.columns)[:6])
PY
```
