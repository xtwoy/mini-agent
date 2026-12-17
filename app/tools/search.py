from pydantic import Field

from .registry import Args


class Search(Args):
    query: str = Field(min_length=1, max_length=100)


def search(_, a):
    index = {
        "agent": "Agent 根据模型决策调用工具，将结果放回上下文并继续决策。",
        "幂等": "同一操作重复执行时，业务最终效果与执行一次相同。",
        "广州": "广州位于珠江三角洲。",
        "厦门": "厦门是福建省的沿海城市。",
    }
    return {
        "mock": True,
        "query": a["query"],
        "hits": [v for k, v in index.items() if k in a["query"].lower()],
    }
