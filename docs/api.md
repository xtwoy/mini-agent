# HTTP API

[返回首页](../README.md) · [模型配置](configuration.md) · [测试与验收](verification.md)

## 复现一次请求重发

在本地启动默认演示服务后，将下面的示例保存为临时 Python 文件，在项目根目录执行 `uv run --frozen python example.py`（假设文件名为 `example.py`）。示例生成独立身份，向同一会话发送两次相同请求，验证只创建一条待办。它会在当前数据库中留下一个测试会话。

```python
import secrets

import httpx

token = secrets.token_urlsafe(32)
with httpx.Client(
    base_url="http://127.0.0.1:8000",
    headers={"Authorization": f"Bearer {token}"},
    timeout=100,
) as client:
    sid = client.post("/api/sessions", json={"title": "重发实验"}).raise_for_status().json()["id"]
    body = {"request_id": "demo-01", "prompt": "创建待办 写周报"}
    first = client.post(f"/api/sessions/{sid}/chat", json=body).raise_for_status().json()
    again = client.post(f"/api/sessions/{sid}/chat", json=body).raise_for_status().json()
    todos = client.get(f"/api/sessions/{sid}").raise_for_status().json()["todos"]
    assert first["id"] == again["id"]
    assert [item["title"] for item in todos] == ["写周报"]
    print(first["state"], len(todos))
```

预期输出为 `done 1`。保留请求编号，只在第二次发送前改变正文，会得到 HTTP 409。若生成新编号，服务会接受一条新请求。

## 请求约定

所有接口位于 /api/sessions 下，Authorization 为 Bearer 加空格和至少 32 字符的随机令牌。GET /api/sessions 列出本用户会话，POST 同路径创建会话，请求体为 {} 或带 title 的对象。

| 方法与相对路径 | 说明 |
|---|---|
| GET /{sid} | 历史与待办 |
| POST /{sid}/chat | 提交 prompt、request_id，重发沿用原编号，改内容返回 409 |
| POST /{sid}/stream | 相同请求体，SSE 返回事件，final 表示已保存，流内错误使用 error |
| GET /{sid}/runs/{run} | 回看执行轨迹、消息和最后一次模型输入 |
| POST /{sid}/runs/{run}/decision | 仅接收布尔字段 approve，重复相同决定复用结果，反向决定返回 409 |

`prompt` 去除首尾空白后限 1–2,000 个字符。`request_id` 长度为 1–80，只允许英文字母、数字、下划线和连字符。身份令牌与模型密钥彼此独立，请勿把模型密钥当作会话令牌。缺少有效身份返回 401，访问其他用户的会话返回 404。

[路由实现](../app/api/routes.py) · [请求模型](../app/api/schemas.py) · [事件流](../app/api/stream.py)
