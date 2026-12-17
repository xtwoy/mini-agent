# MiniAgent

**一个从零实现的 Python Agent 运行时，带 Web 工作台和 HTTP API。**

MiniAgent 把多轮对话、工具调用和会话记忆放在一个可逐步追踪的执行循环里。你可以在浏览器里和它对话，也可以通过 API 提交任务、回看模型收到了哪些消息，以及每次工具调用如何改变了最终答案。

核心循环不依赖现成的 Agent 框架。FastAPI 提供接口，Pydantic 生成工具 Schema，SQLite 保存会话和操作回执。默认使用离线规则演示，接入兼容 Chat Completions 的模型后，由模型自主选择工具。

[快速开始](#快速开始) · [接入模型](docs/configuration.md) · [运行时设计](docs/runtime.md) · [HTTP API](docs/api.md) · [测试报告](docs/verification.md)

![MiniAgent 工作台展示计算追问、查询天气并创建待办，以及右侧的工具调用轨迹](docs/assets/overview.png)

## 核心能力

- **多轮推理与工具调用**　模型可以直接回答，也可以调用工具、读取结果并继续决策。独立查询支持并发执行，有先后依赖的任务分步完成。
- **会话隔离与恢复**　同一用户可以在两个标签页分别处理不同任务。刷新页面后恢复当前会话，历史对话和待办按会话隔离。
- **上下文管理**　按 Token 预算保留近期完整对话，压缩旧轮次，提取姓名、计算结果和文档阅读位置等信息供追问使用。
- **写入与故障恢复**　同一请求重发时复用已保存的结果。批量待办在一个事务内提交，删除需用户独立确认。
- **执行轨迹**　工作台通过 SSE 展示每次决策、工具参数、结果、耗时与重试。切换到「上下文」可检查最后一次模型输入。

## 快速开始

使用 Python 3.12。在包含 `pyproject.toml` 的项目根目录执行以下命令。已有 [uv](https://docs.astral.sh/uv/) 可跳过第一行，首次安装依赖需要联网。

```sh
python -m pip install uv
uv sync --frozen --python 3.12
uv run --frozen uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

打开 [Web 工作台](http://127.0.0.1:8000)。右上角显示「规则演示」时，无需 API 密钥即可试用。也可以打开 [交互式 API 文档](http://127.0.0.1:8000/docs)。

### 第一次对话

在同一个会话中依次发送下面三条消息。

| 输入 | 预期结果 | 在工作台里看什么 |
| --- | --- | --- |
| 计算 18*7 | 126 | 展开「执行轨迹」，检查计算器参数和返回值 |
| 再乘 2 | 252 | 查看「上下文」，找到上一轮的 126 |
| 查广州明天天气，下雨就添加带伞待办 | 模拟天气为小雨，创建「明天带伞」 | 轨迹中先调用 `weather`，再调用 `todo`。刷新后查看「待办」 |

另开一个新标签页访问工作台，发送「创建待办 写周报」。新会话里只会出现周报，切回原会话仍能看到带伞待办。

### 接入大模型

将 [.env.example](.env.example) 复制为 `.env`，设置 `AGENT_MODE=live`，填写 `LLM_BASE_URL`、`LLM_MODEL` 和 `LLM_API_KEY`，然后重启服务。请使用支持函数调用的模型，密钥仅保存在本地。

两种模式共用同一套工具、记忆和存储。离线模式只识别预设示例，在线模式会把相关对话和工具结果发送给配置的模型服务。天气和搜索在两种模式下均使用模拟数据。[配置示例与连接验证](docs/configuration.md)

## 一次请求如何执行

以「下雨就添加带伞待办」为例。第一步只需要查天气。运行时将查询结果按调用编号写回上下文，下一步决策才能依据天气判断是否创建待办。写入成功后，工具返回待办编号，供最终回答引用。

```mermaid
flowchart TD
    A["接收请求并校验会话"] --> B{"已有相同请求？"}
    B -->|是| C["读取运行记录并核实回执"]
    B -->|否| D["组装上下文与工具 Schema"]
    D --> E{"模型决策"}
    E -->|直接回答| F["保存结果并返回"]
    E -->|调用工具| G["校验参数与执行策略"]
    G --> H["执行工具并记录轨迹"]
    H -->|结果明确| I["按调用编号回填结果"]
    I --> D
    H -->|写入结果未知| J["停止重试并提示核实"]
```

单次请求最多进行 8 步决策，每步最多返回 6 个工具调用。运行时还会检查重复调用和总耗时，避免模型持续请求相同操作。[完整的执行与恢复流程](docs/runtime.md)

### 内置工具

| 工具 | 功能 | 示例输入 |
| --- | --- | --- |
| [calculator](app/tools/calculator.py) | 本地算术运算，限制可用表达式 | 计算 (3+4)*2 |
| [search](app/tools/search.py) | 在本地模拟资料中检索 | 搜索 幂等 |
| [weather](app/tools/weather.py) | 返回模拟天气 | 广州明天天气 |
| [read_docs](app/tools/documents.py) | 分页读取项目文档，保留阅读位置 | 阅读幂等设计 → 继续阅读 |
| [todo](app/tools/todo.py) | 创建、查询、批量变更状态和确认删除 | 创建待办 写周报 → 查看待办 |

<details>
<summary>一条消息如何创建、取消和完成三项待办？</summary>

先分别发送「创建待办 下雨吃烧烤」和「创建待办 买奶茶」，再将下面三行作为一条消息发送。

```text
1、来一个：写论文；
2、吃烧烤那个取消
3、买奶茶记为完成
```

![批量执行后，写论文为待处理、下雨吃烧烤为已取消、买奶茶为已完成](docs/assets/workbench.png)

每批最多 6 项创建或状态变更，任一目标无效时整批不生效。名称有歧义时请使用编号。删除需要单独发起并确认。[批量调用格式与事务边界](docs/runtime.md#同轮调度与事务)

</details>

### Memory 的召回时机与放置方式

每次模型决策前，[上下文构建器](app/context/builder.py) 都会读取当前会话，按以下顺序组织输入。

| 位置 | 内容 |
| --- | --- |
| 系统指令 | 运行规则、工具使用约束 |
| 历史记忆（可选） | 旧对话摘录、结构化事实和必要的操作回执，按参考数据处理 |
| 近期对话 | 完整问答轮次，保留工具调用与返回的配对关系 |
| 当前轮次 | 用户本次输入，以及本轮已经产生的调用和工具结果 |

工具定义通过独立的 `tools` 字段传入。默认窗口为 8,192 Token，其中 1,024 留给输出。输入超过可用额度的 80% 时，运行时从最早的完整轮次开始压缩，尽量降至 70%。

例如，用户说「继续阅读」时，可以根据记忆中的文档名和行号继续读取。用户问「还有哪些待办」时，状态可能已经改变，因此要重新查询 SQLite。[记忆策略源码](app/context/memory.py)

## 代码导航

| 模块 | 从哪里开始读 |
| --- | --- |
| 服务入口与接口 | [应用初始化](app/main.py) · [会话路由](app/api/routes.py) · [SSE 事件流](app/api/stream.py) |
| Agent Runtime | [执行循环](app/runtime/agent.py) · [工具调度](app/runtime/dispatch.py) · [中断恢复](app/runtime/recovery.py) |
| 模型适配 | [在线客户端](app/llm/client.py) · [离线演示](app/llm/demo.py) · [响应解析](app/llm/parser.py) |
| 上下文与记忆 | [消息构建](app/context/builder.py) · [压缩策略](app/context/memory.py) · [Token 计量](app/context/tokens.py) |
| 工具系统 | [注册机制](app/tools/registry.py) · [工具定义](app/tools/catalog.py) · [执行与重试](app/tools/executor.py) |
| 数据与界面 | [数据库结构](app/storage/database.py) · [事务与回执](app/storage/repository.py) · [Web 工作台](static/app.js) |

## 测试与使用范围

```sh
uv run --frozen pytest -q --cov=app --cov-branch --cov-fail-under=90
uv run --frozen ruff check app tests scripts
```

项目面向本机单进程运行。默认数据库为 `agent.db`，浏览器令牌只用于本地身份隔离。执行轨迹包含对话与工具数据，请使用测试数据。自动化测试覆盖模拟模型响应和实际本地工具执行，未验证真实模型服务的决策效果。

| 文档 | 内容 |
| --- | --- |
| [测试与验收](docs/verification.md) | 功能与测试用例对应关系、故障注入实验、浏览器检查 |
| [HTTP API](docs/api.md) | 身份令牌、会话接口、可运行的请求重发示例 |
| [架构设计题 04 · Agent 的幂等性与重试](docs/design-question-04.md) | 如何处理写入成功后响应丢失、迟到写入和远端副作用 |
| [AI Prompt 与问题解决记录](docs/ai-log.md) | 需求拆解、设计取舍、排障与验证过程 |
