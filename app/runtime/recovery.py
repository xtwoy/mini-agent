import json

from app.common.primitives import Conflict, dump


def replay(store, old, prompt):
    if old["prompt"] != prompt:
        raise Conflict("同一请求编号不能修改内容")
    if old["state"] == "unknown" and (receipt := store.receipt(old["id"])):
        result = json.loads(receipt["result"])
        old["state"] = "conflict" if "error" in result else "recovered"
        old["answer"] = result.get("error") or "已核实，操作已提交 " + receipt["result"]
        old["trace"].append({"event": "late_receipt", "operation": receipt["id"]})
        store.execute(
            "UPDATE runs SET state=?,answer=?,trace=? WHERE id=?",
            old["state"],
            old["answer"],
            dump(old["trace"]),
            old["id"],
        )
    if old["state"] == "running":
        # Single worker. An orphaned run after restart must never restart the LLM blindly.
        receipt = store.receipt(old["id"])
        old["state"] = "interrupted"
        old["answer"] = "上次运行中断。" + (
            (json.loads(receipt["result"]).get("error") or "已提交 " + receipt["result"])
            if receipt
            else "请先核实待办状态。"
        )
        store.execute(
            "UPDATE runs SET state=?,answer=? WHERE id=?",
            old["state"],
            old["answer"],
            old["id"],
        )
    return old
