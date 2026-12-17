from pydantic import Field

from .registry import Args


class Weather(Args):
    city: str = Field(min_length=1, max_length=30)
    day: str = Field(default="今天", min_length=1, max_length=20)


def weather(_, args):
    return {**args, "mock": True, "weather": "小雨" if "广州" in args["city"] else "晴"}
