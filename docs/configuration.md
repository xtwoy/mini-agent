# 模型与本地配置

[返回首页](../README.md) · [工具注册表](../app/tools/catalog.py) · [模型客户端](../app/llm/client.py)

默认使用 `demo` 模式。切换到 `live` 只改变决策来源，五个工具仍由同一个执行器在本地运行。天气和搜索仍返回模拟数据。

## 配置在线模型

在项目根目录找到 [.env.example](../.env.example)。首次配置时，在 Windows PowerShell 执行 `Copy-Item .env.example .env`，在 macOS 或 Linux 执行 `cp .env.example .env`。已有 `.env` 时直接编辑，避免覆盖原配置。

在 `.env` 中只保留一行 `AGENT_MODE`。下面沿用模板示例，按实际服务地址、可用模型和密钥填写。

```dotenv
AGENT_MODE=live
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4.1-mini
LLM_API_KEY=
```

- 客户端会追加 `/chat/completions`。基础地址保留服务商要求的版本前缀，避免重复填写完整接口路径。
- 模型服务需要接受 `tools`、`tool_choice=auto`、`max_tokens`，并按 Chat Completions 格式返回 `tool_calls` 或最终文本。
- [入口](../app/main.py) 在启动时读取配置。同名环境变量优先于文件。改完后按 [启动步骤](../README.md#快速启动) 重启。

**密钥只放在自己的环境变量或本地 `.env`。** 仓库忽略了 `.env`，手工压缩目录时仍需排除它和数据库。在线模式会把本轮输入、相关历史和工具结果发送给所配置的服务。

## 验证连接

右上角的「在线模型」表示程序选用了在线客户端。要验证服务能否正确调用工具，可以主动运行下面的脚本。它会发送真实请求，可能产生费用。

```sh
uv run --frozen python -m scripts.check_live
```

[脚本](../scripts/check_live.py) 使用临时数据库，依次检查计算器、模拟天气与条件写入、待办查询。若失败，先看失败步骤对应的工具名，再核对模型是否支持上述参数。脚本也会检查答案文本，模型换一种措辞可能导致断言失败。

| 现象 | 排查方式 |
| --- | --- |
| 重启后仍是「规则演示」 | 检查文件是否误存为 `.env.txt`，终端中是否已设置 `AGENT_MODE=demo` |
| 启动提示缺少密钥 | 确认 `LLM_API_KEY` 非空，无需手动添加 Bearer 前缀 |
| 联调返回 404 | 核对拼接后的路径与模型 ID |
| 新窗口里没有原来的待办 | 在左侧切回原会话，待办按会话隔离 |

## 本地数据

数据库默认为启动目录下的 `agent.db`。可用 `AGENT_DB` 指向另一个文件。旧库升级前请备份，自动迁移需要 SQLite 3.35 或更新版本。切回演示时设置 `AGENT_MODE=demo` 并重启。
