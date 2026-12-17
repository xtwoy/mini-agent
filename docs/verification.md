# 测试与验收

[返回首页](../README.md) · [运行时设计](runtime.md) · [幂等与重试](design-question-04.md)

V5.3 在 Linux、Python 3.12 下通过 125 项测试，应用代码覆盖率为 93.98%（含分支）。测试使用临时数据库和模拟模型，无需密钥。

## 复现测试

```sh
uv run --frozen pytest -q --cov=app --cov-branch --cov-fail-under=90
uv run --frozen pytest tests/runtime/test_reliability.py tests/integration/test_write_safety.py -v
```

第一条运行全量测试。第二条聚焦提交前失败、提交后丢响应、迟到写入与用户确认。

## 笔试题对应关系

| 原题 | 核心实现 | 验证入口 |
|---|---|---|
| 自研循环与决策 | runtime.agent.Agent.loop，llm.parser.parse | [tests/runtime/test_agent.py](../tests/runtime/test_agent.py) 的直接回复、多工具、循环上限与解析错误 |
| 工具注册与 Schema | tools.registry.Registry，executor.Executor | [tests/tools/test_todo.py](../tests/tools/test_todo.py) 的工具契约和参数组合，[tests/api/test_api.py](../tests/api/test_api.py) 的 HTTP 模拟 |
| 纯对话和工具追问 | memory、context、demo | [tests/runtime/test_agent.py](../tests/runtime/test_agent.py)，[tests/regression/test_scenarios.py](../tests/regression/test_scenarios.py) |
| 多窗口及多用户 | api.routes.owned，[static/app.js](../static/app.js)，store | [tests/api/test_api.py](../tests/api/test_api.py)，[scripts/browser_check.py](../scripts/browser_check.py) |
| 超限压缩和召回 | context.builder.build，tokens，memory | [tests/integration/test_context_and_stream.py](../tests/integration/test_context_and_stream.py) 的预算、策略替换、分页和续读 |
| 异常恢复和 Trace | executor、recovery、stream | [tests/runtime/test_reliability.py](../tests/runtime/test_reliability.py)，[tests/integration/test_context_and_stream.py](../tests/integration/test_context_and_stream.py) |
| 第 4 题业务副作用 | todo.prepare、todo.resolve、store.commit_in | [tests/integration/test_write_safety.py](../tests/integration/test_write_safety.py) 的迟到写入、确认、重复发送和权限检查 |

## 批量写入与并发读取

[12 项批处理测试](../tests/integration/test_batch.py)覆盖截图原话、相同请求并发重发、按调用编号回传、跨会话与缺失目标、同名歧义、事务中断、版本冲突、删除混入、重复目标、参数错误、并行读、混合调用和提交后超时。并行读通过双线程屏障验证。浏览器中发送三行输入后，刷新页面再次查询，确认三项状态已保存。

## 提交前回归

[tests/regression/test_receipts_and_demo.py](../tests/regression/test_receipts_and_demo.py) 增加六项检查。V5 在其中五项失败，V5.2 全部通过。检查包括超出数量上限后的错误回复、合法修正、旧提案确认后的回执召回和会话隔离、待办标题误触天气描述、超出日期范围以及空标题。原有混合工具测试现在分别断言计算器成功返回 6 和未修正写入被拒绝。

## 重点故障实验

| 场景 | 验证结果 |
|---|---|
| 提交成功后丢响应 | 只尝试一次，恢复原待办编号 |
| 写入前连接失败 | 两个尝试编号共用同一操作编号 |
| 12 个并发写请求 | 所有请求返回同一结果，业务行数为 1 |
| 更新回执前强制数据库出错 | 业务行和操作行一起回滚 |
| 模型重复发起无下游去重保障的工具 | 成功回执阻止第二次副作用，未知状态不盲重试 |
| 迟到的“开始”覆盖“完成” | 版本冲突，最终仍为已完成 |
| 用户查询时模拟模型错误请求删除 | 只生成待确认提案，未确认不删除 |
| 旧提案确认、重复确认、跨用户决定 | 版本变化拒绝，重复同意复用结果，越权返回 404 |
| UI 断线后重发原请求 | 不重复发起业务写入 |

## 可选浏览器验收

本地已通过 Chromium 检查。脚本使用全新浏览器上下文，连接本机 8866 端口。请使用空白演示数据库。先在独立终端启动服务，示例为 POSIX shell。

```sh
AGENT_DB="$(mktemp)" AGENT_MODE=demo uv run --frozen uvicorn app.main:create_app --factory --port 8866
```

在项目根目录的另一个终端运行。已有 Chromium 可将 CHROMIUM_PATH 指向其可执行文件，跳过第一步安装。

```sh
uv run --with playwright python -m playwright install chromium
uv run --with playwright python scripts/browser_check.py
```

脚本验证独立标签页、刷新恢复、待办状态、保留与确认删除、用户切换、文档续读和窄屏面板。真实模型效果、外部下单、线上并发吞吐和 GitHub Actions 云端执行均未测试。

<details>
<summary>展开 V5.3 原始覆盖率报告</summary>

```text
........................................................................ [ 57%]
.....................................................                    [100%]
================================ tests coverage ================================
_______________ coverage: platform linux, python 3.12.16-final-0 _______________

Name                        Stmts   Miss Branch BrPart  Cover
-------------------------------------------------------------
app/__init__.py                 0      0      0      0   100%
app/api/__init__.py             0      0      0      0   100%
app/api/routes.py              50      2      6      1    95%
app/api/schemas.py             11      0      0      0   100%
app/api/stream.py              28      5      2      0    83%
app/common/__init__.py          0      0      0      0   100%
app/common/primitives.py        8      0      0      0   100%
app/context/__init__.py         0      0      0      0   100%
app/context/builder.py         58      7     24      4    87%
app/context/memory.py          33      0     18      1    98%
app/context/tokens.py          22      2      4      2    85%
app/llm/__init__.py             0      0      0      0   100%
app/llm/client.py              21      1      4      0    96%
app/llm/demo.py               107      4     78      6    95%
app/llm/demo_batch.py          62      4     44      5    92%
app/llm/parser.py              24      1     10      1    94%
app/main.py                    22      1      4      1    92%
app/runtime/__init__.py         0      0      0      0   100%
app/runtime/agent.py          124      1     44      2    98%
app/runtime/dispatch.py        51      5     18      0    93%
app/runtime/recovery.py        17      0      6      0   100%
app/storage/__init__.py         0      0      0      0   100%
app/storage/database.py        34      0      8      0   100%
app/storage/repository.py      46      1      8      1    96%
app/tools/__init__.py           0      0      0      0   100%
app/tools/calculator.py        21      1      8      1    93%
app/tools/catalog.py           14      0      0      0   100%
app/tools/documents.py         25      3      8      3    82%
app/tools/executor.py          91      5     40      3    94%
app/tools/registry.py          28      0      2      0   100%
app/tools/search.py             7      0      0      0   100%
app/tools/todo.py             122      6     60      6    93%
app/tools/weather.py            7      0      0      0   100%
-------------------------------------------------------------
TOTAL                        1033     49    396     37    94%
Required test coverage of 90% reached. Total coverage: 93.98%
125 passed in 7.98s
```

</details>
