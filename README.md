# MiniAgent

**一个从零实现的轻量级 Python Agent Runtime，支持工具调用、多轮对话、会话管理、上下文压缩与执行追踪。**

MiniAgent 的目标是通过一个完整、可运行的项目，展示 AI Agent 从接收用户输入、模型决策、工具执行到生成最终回答的全过程。

项目自行实现 Agent 核心运行时，不依赖 LangGraph、OpenHands 等现有 Agent 框架。同时提供 Web 工作台与 HTTP API，支持离线演示和真实大模型接入。

| 项目导航 | 文档 |
| --- | --- |
| 快速使用 | [快速开始](#快速开始) · [模型配置](docs/configuration.md) · [HTTP API](docs/api.md) |
| 系统设计 | [运行时设计](docs/runtime.md) · [Memory 管理](#memory-管理) |
| 测试与验证 | [测试与验收报告](docs/verification.md) |
| 开发记录 | [AI Prompt 与问题解决记录](docs/ai-log.md) |
| 架构设计 | [第 4 题 · Agent 的幂等性与重试设计](docs/design-question-04.md) |

## 项目预览

![MiniAgent Web 工作台](docs/assets/overview.png)

工作台提供会话管理、对话交互、工具执行轨迹、上下文查看以及待办管理功能，可以直接观察一次 Agent 请求的执行过程。

## 核心特性

- **自研 Agent Loop**  
  支持直接回答、工具调用、结果回填与多步决策，并通过最大执行步数、重复调用检测和超时机制控制循环。

- **工具注册与调度**  
  基于 Pydantic 生成 JSON Schema，统一管理工具注册、参数校验、执行策略及异常处理。

- **多工具协作**  
  支持独立只读工具并发执行，以及具有前后依赖关系的多步工具调用。

- **多会话管理**  
  支持用户隔离、会话隔离、历史恢复及跨轮次追问。

- **Context 与 Memory 管理**  
  基于 Token 预算动态构建上下文，支持历史压缩、结构化记忆及工具结果召回。

- **幂等与故障恢复**  
  通过请求标识、操作回执、事务和版本校验，降低重复写入与迟到操作带来的风险。

- **执行可观测性**  
  通过 SSE 展示模型决策事件、工具参数、执行结果、耗时、重试及异常信息。

## 技术栈

| 技术 | 用途 |
| --- | --- |
| Python 3.12+ | 核心运行环境 |
| FastAPI | HTTP API 与 Web 服务 |
| Pydantic | 数据校验与工具 Schema 生成 |
| HTTPX | 异步模型请求 |
| asyncio | 异步调度与超时控制 |
| SQLite | 会话、待办及操作回执持久化 |
| tiktoken | Token 计量与上下文预算 |
| SSE | 执行事件推送 |
| Pytest | 自动化测试 |
| uv | 依赖与环境管理 |

## 快速开始

### 1. 环境准备

- Python 3.12 或以上版本
- [uv](https://docs.astral.sh/uv/)

尚未安装 uv 时，可以执行以下命令。

```bash
python -m pip install uv
```

### 2. 安装依赖

进入包含 `pyproject.toml` 的项目根目录。

```bash
uv sync --frozen --python 3.12
```

### 3. 启动服务

```bash
uv run --frozen uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

启动后访问以下地址。

| 服务 | 地址 |
| --- | --- |
| Web 工作台 | http://127.0.0.1:8000 |
| Swagger API 文档 | http://127.0.0.1:8000/docs |

默认使用离线演示模式，无需配置大模型 API Key。

## 模型接入

项目提供两种运行模式。

| 模式 | 决策方式 | 使用场景 |
| --- | --- | --- |
| `demo` | 本地预设规则 | 快速体验、功能演示、离线验证 |
| `live` | 大模型自主决策 | 自然语言交互与真实工具调用 |

两种模式共用相同的 Agent Runtime、工具执行器、上下文管理及持久化机制。

### 配置方式

将项目根目录下的 `.env.example` 复制为 `.env`。

```bash
cp .env.example .env
```

Windows PowerShell 用户可以执行：

```powershell
Copy-Item .env.example .env
```

修改 `.env` 中的配置。

```dotenv
AGENT_MODE=live

LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4.1-mini
LLM_API_KEY=
```

| 配置项 | 说明 |
| --- | --- |
| `AGENT_MODE` | Agent 运行模式 |
| `LLM_BASE_URL` | 模型服务基础地址 |
| `LLM_MODEL` | 模型名称 |
| `LLM_API_KEY` | 模型访问密钥 |
| `AGENT_DB` | SQLite 数据库路径，可选 |

配置完成后重新启动服务。

模型服务需要兼容 OpenAI Chat Completions 协议，并支持 Function Calling、`tool_choice=auto` 和 `max_tokens`。

> [!IMPORTANT]
> 请勿将真实 API Key 提交至代码仓库。
> 项目已通过 `.gitignore` 忽略本地 `.env` 文件。
> 在线模式会将相关对话上下文与工具结果发送至配置的模型服务。

更多说明见 [模型配置文档](docs/configuration.md)。

## 使用示例

以下示例均可在默认演示模式下运行。

### 多轮对话

```text
用户：我叫小林
Agent：你好，小林。

用户：我叫什么
Agent：你叫小林。
```

### 工具调用与追问

```text
用户：计算 18*7
Agent：计算结果为 126

用户：再乘 2
Agent：计算结果为 252
```

第二次请求会利用之前的计算结果构建新的工具调用参数。

### 多工具协作

```text
用户：查广州明天天气，下雨就添加带伞待办
```

Agent 会依次完成以下操作。

1. 调用 `weather` 查询广州明天天气。
2. 获取模拟天气结果。
3. 根据天气结果判断是否需要创建待办。
4. 调用 `todo` 创建待办。
5. 根据执行回执返回最终结果。

### 批量任务处理

假设当前会话中已有「下雨吃烧烤」和「买奶茶」两条待办，发送以下消息。

```text
1、来一个：写论文；
2、吃烧烤那个取消
3、买奶茶记为完成
```

![批量待办执行结果](docs/assets/workbench.png)

执行后的状态如下。

| 待办 | 状态 |
| --- | --- |
| 写论文 | 待处理 |
| 下雨吃烧烤 | 已取消 |
| 买奶茶 | 已完成 |

批量操作支持在同一个事务中完成多项创建与状态变更。若目标不存在或版本冲突，整批变更不会生效。

### 多会话隔离

使用同一个浏览器打开两个独立标签页。

| 会话 A | 会话 B |
| --- | --- |
| 查询广州天气 | 创建待办 写周报 |
| 创建带伞待办 | 创建待办 准备会议 |
| 查看当前待办 | 查看当前待办 |

两个会话分别维护自己的对话历史、上下文、记忆及待办数据。

刷新页面后可以恢复原有会话。

## 系统架构

MiniAgent 将模型决策、工具执行、上下文管理与数据持久化划分为独立模块。

```mermaid
flowchart TD
    UI["Web 工作台 / HTTP Client"]
    API["FastAPI"]
    Runtime["Agent Runtime"]
    Context["Context Builder"]
    Memory["Memory Policy"]
    LLM["LLM Client / Demo"]
    Parser["Response Parser"]
    Registry["Tool Registry"]
    Dispatcher["Tool Dispatcher"]
    Executor["Tool Executor"]
    Tools["Built-in Tools"]
    Storage["SQLite Storage"]
    Trace["Trace / SSE"]

    UI --> API
    API --> Runtime

    Runtime --> Context
    Context --> Memory
    Context --> Storage

    Runtime --> LLM
    LLM --> Parser
    Parser --> Runtime

    Runtime --> Dispatcher
    Dispatcher --> Registry
    Dispatcher --> Executor
    Executor --> Tools
    Tools --> Storage

    Runtime --> Storage
    Runtime --> Trace
    Trace --> UI
```

### Agent Loop

核心实现位于 [app/runtime/agent.py](app/runtime/agent.py)。

每次用户请求都会创建或恢复一次运行记录，由 Runtime 负责整个生命周期。

```mermaid
flowchart TD
    A["接收用户请求"] --> B["校验会话与请求标识"]
    B --> C{"请求是否已存在"}

    C -->|是| D["恢复运行记录或操作回执"]
    C -->|否| E["构建上下文"]

    E --> F["请求模型决策"]
    F --> G["解析模型输出"]
    G --> H{"是否调用工具"}

    H -->|否| I["保存并返回最终回答"]
    H -->|是| J["工具查找与参数校验"]

    J --> K["执行工具"]
    K --> L{"执行结果"}

    L -->|结果明确| M["回填工具结果"]
    M --> E

    L -->|需要确认| N["等待用户确认"]
    L -->|结果未知| O["停止自动重试并核实"]

    D --> P["返回已有结果"]
```

### 执行边界

为避免异常模型输出导致无限循环或资源持续消耗，Runtime 设置了以下默认限制。

| 参数 | 默认值 |
| --- | --- |
| 最大决策步数 | 8 |
| 单次模型响应最大工具调用数 | 6 |
| 单批待办最大操作数 | 6 |
| 相同调用与结果重复限制 | 3 次 |
| 单次模型请求超时 | 30 秒 |
| 决策循环总超时 | 90 秒 |
| 模型额外重试次数 | 最多 2 次 |
| 可重试工具额外重试次数 | 默认最多 2 次 |

## 工具系统

### 内置工具

| 工具 | 功能 | 数据来源 |
| --- | --- | --- |
| `calculator` | 算术表达式计算 | 本地计算 |
| `search` | 关键词检索 | Mock 数据 |
| `weather` | 天气查询 | Mock 数据 |
| `read_docs` | 项目文档读取与分页 | 本地文件 |
| `todo` | 待办创建、查询、状态管理及删除 | SQLite |

### 工具注册机制

每个工具通过统一的注册机制声明以下信息。

- 工具名称
- 功能描述
- 参数 Schema
- 执行函数
- 超时时间
- 重试次数
- 幂等策略

Pydantic 负责参数模型定义与 JSON Schema 生成，Runtime 将工具定义传递给模型，并在执行前再次校验参数。

相关实现：

- [工具注册机制](app/tools/registry.py)
- [内置工具注册](app/tools/catalog.py)
- [工具调度器](app/runtime/dispatch.py)
- [工具执行器](app/tools/executor.py)

### 模型输出解析

模型客户端通过 Chat Completions 协议请求模型，解析器负责提取以下内容。

| 字段 | 用途 |
| --- | --- |
| `content` | 最终回答 |
| `tool_calls` | 工具调用列表 |
| `function.name` | 工具名称 |
| `function.arguments` | 工具参数 |
| `tool_call_id` | 工具调用与结果配对 |
| `decision_summary` | 可选的公开决策摘要 |

当模型提供公开决策摘要时，Runtime 会将其记录到执行轨迹。该字段为可选扩展，具体可用性取决于模型服务。

模型输出解析实现见 [app/llm/parser.py](app/llm/parser.py)。

### Todo 状态管理

待办功能统一封装为一个 `todo` 工具，通过 `action` 区分不同业务操作。

| Action | 功能 |
| --- | --- |
| `create` | 创建待办 |
| `list` | 查询待办 |
| `set_status` | 修改待办状态 |
| `batch` | 批量创建与状态变更 |
| `delete` | 发起删除确认 |

支持以下状态。

| 状态 | 含义 |
| --- | --- |
| `pending` | 待处理 |
| `in_progress` | 进行中 |
| `completed` | 已完成 |
| `cancelled` | 已取消 |

取消操作保留原始记录，支持恢复。删除操作需要用户独立确认。

## Memory 管理

Agent 需要同时处理短期对话、历史信息、工具执行结果以及持续变化的业务状态。

项目采用会话历史、滚动摘录与结构化记忆相结合的方式管理上下文。

### 1. Memory 的召回时机

每一次模型决策之前，Runtime 都会重新构建当前会话的上下文。

包括以下场景。

- 用户首次发送消息。
- 用户进行连续追问。
- 工具执行完成后进入下一轮决策。
- 历史上下文发生压缩后继续对话。

这样可以保证后续决策能够访问此前产生的相关信息。

### 2. Memory 的放置方式

上下文按照以下顺序进行组织。

| 顺序 | 内容 | 作用 |
| --- | --- | --- |
| 1 | System Prompt | 定义 Agent 行为和工具使用约束 |
| 2 | 历史摘录与结构化记忆 | 补充较早的会话信息 |
| 3 | 近期完整对话 | 保留最近的交互关系 |
| 4 | 当前用户输入 | 明确当前任务 |
| 5 | 本轮工具调用与结果 | 支持后续模型决策 |

工具 Schema 通过独立的 `tools` 字段传递给模型。

历史摘录作为参考数据进入上下文，避免将历史内容提升为系统级指令。

### 3. 结构化记忆

当前支持保留以下信息。

- 用户明确声明的姓名
- 最近查询的城市
- 上一次计算结果
- 文档阅读位置
- 待办分页位置及筛选条件
- 部分历史操作回执

例如，用户输入“再乘 2”时，可以利用前一次计算结果继续计算。用户输入“继续阅读”时，可以利用此前保存的文档位置读取下一段内容。

对于待办等可能发生变化的业务数据，查询时重新读取数据库，避免使用已经过期的历史状态。

### 4. Context 压缩策略

项目使用 `tiktoken` 对消息内容和工具定义进行本地 Token 计量。

| 配置 | 默认值 |
| --- | --- |
| 上下文窗口 | 8,192 Tokens |
| 输出预留 | 1,024 Tokens |
| 输入可用预算 | 7,168 Tokens |
| 压缩触发阈值 | 输入预算的 80% |
| 压缩目标 | 输入预算的 70% |
| 滚动摘录长度 | 500 字符 |

当输入超过预算阈值时，从最早的完整对话轮次开始压缩。

压缩过程中保留工具调用与工具结果之间的配对关系，提取必要信息，并尽量保留近期完整对话。

原始历史仍保存在数据库中。当前请求本身超过上下文预算时，Runtime 会终止本轮执行并提示缩短输入。

相关实现：

- [Context Builder](app/context/builder.py)
- [Memory Policy](app/context/memory.py)
- [Token 计量](app/context/tokens.py)

## 幂等性与重试机制

模型输出具有非确定性，工具执行过程中也可能发生网络超时、连接异常以及响应丢失。

MiniAgent 在工具注册阶段声明执行策略，由 Runtime 根据工具属性决定如何处理重试。

| 策略 | 适用场景 | 处理方式 |
| --- | --- | --- |
| `READ` | 天气、搜索、待办查询 | 有限重试 |
| `SET` | 设置待办状态 | 固定目标状态，校验数据版本 |
| `KEY` | 创建待办、批量变更 | 使用稳定操作编号与执行回执 |
| `UNSAFE` | 缺少幂等保障的外部写操作 | 禁止盲目重试 |

运行过程中区分不同层级的标识。

| 标识 | 职责 |
| --- | --- |
| `request_id` | 标识一次用户请求 |
| `run_id` | 标识一次 Agent 运行 |
| `operation_id` | 标识一次逻辑写入 |
| `attempt_id` | 标识一次实际执行尝试 |
| `tool_call_id` | 配对模型工具调用与工具结果 |

本地待办使用 SQLite 事务同时提交业务数据和操作回执。当发生响应丢失时，可以根据已保存的回执恢复执行结果。

对于已经提交的写入计划，后续模型决策不能直接追加不同的写入。

完整设计与故障分析见 [Agent 的幂等性与重试设计](docs/design-question-04.md)。

## 项目结构

```text
mini-agent/
├── app/
│   ├── main.py                 # 应用入口
│   ├── api/                    # HTTP 接口与事件推送
│   ├── runtime/                # Agent 执行循环与工具调度
│   ├── llm/                    # 模型客户端与响应解析
│   ├── context/                # 上下文构建与记忆管理
│   ├── tools/                  # 工具注册、执行与业务实现
│   ├── storage/                # 数据持久化与事务管理
│   └── common/                 # 公共组件
├── static/                     # Web 工作台
├── scripts/                    # 验收与联调脚本
├── tests/                      # 自动化测试
│   ├── api/
│   ├── runtime/
│   ├── tools/
│   ├── integration/
│   └── regression/
├── docs/                       # 项目文档
│   ├── assets/
│   ├── configuration.md
│   ├── runtime.md
│   ├── api.md
│   ├── verification.md
│   ├── ai-log.md
│   └── design-question-04.md
├── .github/                    # GitHub Actions
├── .env.example
├── .gitignore
├── pyproject.toml
├── uv.lock
└── README.md
```

## 测试与质量检查

### 运行全部测试

```bash
uv run --frozen pytest -q
```

### 运行覆盖率测试

```bash
uv run --frozen pytest -q --cov=app --cov-branch --cov-fail-under=90
```

### 运行代码规范检查

```bash
uv run --frozen ruff check app tests scripts
uv run --frozen ruff format --check app tests scripts
```

### 测试结果

V5.3 本地验收结果如下。

| 检查项 | 结果 |
| --- | --- |
| 自动化测试 | 125 Passed |
| 测试覆盖率 | 93.98%，包含分支 |
| Ruff 代码检查 | Passed |
| Ruff 格式检查 | Passed |
| 浏览器交互验证 | Passed |

测试覆盖工具调用、多轮追问、会话隔离、上下文压缩、参数校验、幂等重试、批量事务、并发执行以及异常恢复等场景。

详细结果见 [测试与验收报告](docs/verification.md)。

## 当前限制

- 默认演示模式仅支持预设的自然语言规则。
- 天气和搜索使用模拟数据。
- 真实模型接入路径已实现并通过模拟 HTTP 响应测试，尚未进行真实模型服务联调。
- 当前使用 SQLite 和进程内会话锁，适用于本地单进程环境。
- 当前身份令牌用于本地会话隔离，生产环境需要接入正式身份认证与权限管理。
- 外部服务的写入幂等性依赖下游提供相应的业务保障。

## 相关文档

- [模型配置与接入指南](docs/configuration.md)
- [Agent Runtime 系统设计](docs/runtime.md)
- [HTTP API 使用说明](docs/api.md)
- [测试与验收报告](docs/verification.md)
- [AI Prompt 与问题解决记录](docs/ai-log.md)
- [架构设计题 04 · Agent 的幂等性与重试设计](docs/design-question-04.md)