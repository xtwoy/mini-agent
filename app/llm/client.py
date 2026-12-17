import httpx

from app.context.tokens import OUTPUT_RESERVE


class Live:
    mode = "live"

    def __init__(self, url, model, key):
        if not key:
            raise ValueError("live 模式需要配置 LLM_API_KEY")
        self.url = url.rstrip("/") + "/chat/completions"
        self.model, self.key = model, key

    async def reply(self, messages, tools):
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(
                self.url,
                headers={"Authorization": "Bearer " + self.key},
                json={
                    "model": self.model,
                    "messages": messages,
                    "tools": tools,
                    "tool_choice": "auto",
                    "max_tokens": OUTPUT_RESERVE,
                },
            )
            r.raise_for_status()
            try:
                payload = r.json()
                choice = payload["choices"][0]
                if choice.get("finish_reason") in ("length", "content_filter"):
                    raise ValueError("incomplete response")
                return {**choice["message"], "_usage": payload.get("usage")}
            except (KeyError, IndexError, TypeError, AttributeError) as exc:
                raise ValueError from exc
