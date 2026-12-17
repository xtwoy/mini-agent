from . import todo
from .calculator import Calc, calculate
from .documents import ReadDocs, read_docs
from .registry import Policy, Registry
from .search import Search, search
from .weather import Weather, weather


def registry():
    r = Registry()
    r.register("calculator", "计算四则运算、整除、取余和括号", Calc, Policy.READ, calculate)
    r.register(
        "search", "模拟检索本地资料，支持 Agent、幂等、广州、厦门", Search, Policy.READ, search
    )
    r.register(
        "weather",
        "查询模拟天气",
        Weather,
        Policy.READ,
        weather,
    )
    r.register(
        "todo",
        "当前会话待办。create 需 title，list 可按 status 筛选，set_status 需 id 和 status，delete 需 id。多项写入用 batch，items 为 create 或 set_status 参数数组。取消可恢复，删除单独确认。",
        todo.Todo,
        lambda a: {
            "list": Policy.READ,
            "create": Policy.KEY,
            "batch": Policy.KEY,
            "set_status": Policy.SET,
            "delete": Policy.SET,
        }[a["action"]],
        todo.execute,
        prepare=todo.prepare,
    )
    r.register(
        "read_docs",
        "只读项目文档。guide 项目说明，retry 幂等设计，tests 测试报告。引用文档名与行号。",
        ReadDocs,
        Policy.READ,
        read_docs,
    )
    return r
