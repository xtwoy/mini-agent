"""Single public tool contract. Only the repository owns the SQLite transaction."""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.common.primitives import Conflict, dump

Status = Literal["pending", "in_progress", "completed", "cancelled"]
LABELS = {
    "pending": "待处理",
    "in_progress": "进行中",
    "completed": "已完成",
    "cancelled": "已取消",
}


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    action: Literal["create", "set_status"]
    title: str | None = Field(default=None, min_length=1, max_length=120)
    id: int | None = Field(default=None, gt=0, lt=2**63)
    status: Status | None = None
    count: int | None = Field(default=None, ge=1, le=5)

    @model_validator(mode="after")
    def validate_item(self):
        if self.action == "create":
            if not self.title or self.id is not None or self.status is not None:
                raise ValueError("创建需要标题")
            self.count = self.count or 1
        elif (
            self.id is None
            or self.status is None
            or self.title is not None
            or self.count is not None
        ):
            raise ValueError("更新需要编号与状态")
        return self


class Todo(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    action: Literal["create", "list", "set_status", "delete", "batch"]
    items: list[Item] | None = Field(default=None, min_length=1, max_length=6)
    id: int | None = Field(default=None, gt=0, lt=2**63, description="变更状态或删除时必填")
    title: str | None = Field(
        default=None, min_length=1, max_length=120, description="仅创建时必填"
    )
    count: int | None = Field(
        default=None, ge=1, le=5, description="仅创建可用，用户明确要求多份时增加"
    )
    after: int | None = Field(
        default=None, ge=0, lt=2**63, description="仅 list 翻页，沿用上页 next_after 和筛选条件"
    )
    status: Status | None = Field(default=None, description="查询时可选筛选，变更时必填目标状态")

    @model_validator(mode="after")
    def check_action(self):
        fields = {k for k in self.model_fields_set - {"action"} if getattr(self, k) is not None}
        allowed = {
            "create": {"title", "count"},
            "list": {"status", "after"},
            "set_status": {"id", "status"},
            "delete": {"id"},
            "batch": {"items"},
        }
        required = {
            "create": {"title"},
            "list": set(),
            "set_status": {"id", "status"},
            "delete": {"id"},
            "batch": {"items"},
        }
        if fields - allowed[self.action] or not required[self.action] <= fields:
            raise ValueError("参数与 action 不匹配")
        if self.items:
            keys = [(item.action, item.id or item.title) for item in self.items]
            if len(set(keys)) != len(keys):
                raise ValueError("同一目标只能出现一次")
        if self.action == "create" and self.count is None:
            self.count = 1
        return self


def execute(executor, args):
    if args["action"] == "list":
        return executor.store.todo_page(executor.sid, args.get("status"), args.get("after", 0))
    if args["action"] == "delete":
        raise Conflict("删除必须通过独立确认接口")
    return executor.store.write(executor.sid, executor.run, executor.op, "todo", args, mutate)


def mutate(db, sid, op, args):
    if args["action"] != "batch":
        return apply_item(db, sid, op, args, 0)
    # Check every version inside the write transaction before the first change.
    for item in args["items"]:
        if (
            item["action"] == "set_status"
            and not db.execute(
                "SELECT 1 FROM todos WHERE sid=? AND id=? AND version=?",
                (sid, item["id"], item["expected_version"]),
            ).fetchone()
        ):
            return {"code": "version_conflict", "error": "目标已变化，整批未执行。"}
    results = []
    slot = 0
    for item in args["items"]:
        result = apply_item(db, sid, op, item, slot)
        if "error" in result:
            raise Conflict("整批回滚")
        results.append(result)
        slot += len(result.get("created", []))
    return {"results": results}


def apply_item(db, sid, op, args, slot):
    action = args["action"]
    if action == "create":
        ids = [
            db.execute(
                "INSERT INTO todos(sid,op,slot,title) VALUES(?,?,?,?)",
                (sid, op, slot + i, args["title"]),
            ).lastrowid
            for i in range(args["count"])
        ]
        return {"created": ids, "title": args["title"], "status": "pending"}
    key = (sid, args["id"], args["expected_version"])
    if action == "delete":
        changed = db.execute("DELETE FROM todos WHERE sid=? AND id=? AND version=?", key).rowcount
        state = "deleted"
    elif action == "set_status":
        state = args["status"]
        changed = db.execute(
            "UPDATE todos SET status=?,version=version+1 WHERE sid=? AND id=? AND version=?",
            (state, *key),
        ).rowcount
    else:
        raise ValueError(action)
    if not changed:
        return {
            "code": "version_conflict",
            "error": "待办已变化，旧操作没有生效，请刷新后重新操作。",
        }
    return {"id": args["id"], "status": state}


def prepare(executor, args):
    """Bind the target version only once, before starting any retryable work."""
    if args["action"] == "batch":
        for item in args["items"]:
            if issue := prepare(executor, item):
                return {**issue, "error": f"未找到待办 #{item['id']}，整批未执行。"}
        return None
    if args["action"] == "create":
        return None
    store = executor.store
    rows = store.rows(
        "SELECT title,version FROM todos WHERE sid=? AND id=?", executor.sid, args["id"]
    )
    if not rows:
        return {"code": "not_found", "error": "未找到该待办。"}
    row = rows[0]
    args["expected_version"] = row["version"]
    if args["action"] == "delete":
        store.execute(
            "INSERT INTO approvals(run,target,expected) VALUES(?,?,?)",
            executor.run,
            args["id"],
            row["version"],
        )
        return {
            "code": "confirmation",
            "message": f"是否删除待办 #{args['id']}「{row['title']}」？删除后无法恢复。",
        }
    return None


def resolve(store, sid, run, approve):
    with store.connect(True) as db:
        row = db.execute(
            """SELECT r.*,a.target,a.expected,a.decision FROM runs r
            JOIN approvals a ON a.run=r.id WHERE r.sid=? AND r.id=?""",
            (sid, run),
        ).fetchone()
        if not row:
            raise LookupError
        if row["decision"] is not None:
            if bool(row["decision"]) != approve:
                raise Conflict("已处理，不能更改决定")
        else:
            if row["state"] != "pending":
                raise Conflict("该请求无法确认")
            state, answer = "cancelled", "已取消删除，待办保留。"
            if approve:
                args = {
                    "action": "delete",
                    "id": row["target"],
                    "expected_version": row["expected"],
                }
                result = store.commit_in(db, sid, run, row["planned_op"], "todo", args, mutate)
                if "error" in result:
                    state, answer = "conflict", result["error"]
                else:
                    state, answer = "confirmed", f"已删除待办 #{row['target']}。"
            trace = json.loads(row["trace"])
            trace.append({"event": "decision_result", "state": state, "target": row["target"]})
            db.execute("UPDATE approvals SET decision=? WHERE run=?", (approve, run))
            db.execute(
                "UPDATE runs SET state=?,answer=?,trace=? WHERE id=?",
                (state, answer, dump(trace), run),
            )
    return store.get_run(sid, row["request"])
