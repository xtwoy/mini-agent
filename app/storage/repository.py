import json

from app.common.primitives import Conflict, dump, uid

from .database import Database


class Store(Database):
    def owns(self, sid, user):
        return bool(self.rows("SELECT 1 FROM sessions WHERE id=? AND owner=?", sid, user))

    def sessions(self, user):
        return self.rows("SELECT id,title FROM sessions WHERE owner=? ORDER BY rowid DESC", user)

    def run_details(self, sid, run):
        rows = self.rows("SELECT request FROM runs WHERE sid=? AND id=?", sid, run)
        return self.get_run(sid, rows[0]["request"]) if rows else None

    def create(self, owner, title):
        sid = uid()
        self.execute("INSERT INTO sessions(id,owner,title) VALUES(?,?,?)", sid, owner, title)
        return sid

    def history(self, sid):
        return self.rows("SELECT id,prompt,answer,state FROM runs WHERE sid=? ORDER BY seq", sid)

    def get_run(self, sid, request):
        rows = self.rows("SELECT * FROM runs WHERE sid=? AND request=?", sid, request)
        if rows:
            r = rows[0]
            return {
                k: json.loads(v) if k in ("trace", "context", "messages") and v else v
                for k, v in r.items()
            }

    def todos(self, sid, status=None):
        return self.rows(
            "SELECT id,title,status FROM todos WHERE sid=? AND (? IS NULL OR status=?) ORDER BY id",
            sid,
            status,
            status,
        )

    def todo_page(self, sid, status, after):
        rows = self.rows(
            "SELECT id,title,status FROM todos WHERE sid=? AND id>? AND (? IS NULL OR status=?) ORDER BY id LIMIT 6",
            sid,
            after,
            status,
            status,
        )
        return {
            "todos": rows[:5],
            "next_after": rows[4]["id"] if len(rows) > 5 else None,
            "filter": status,
        }

    def receipt(self, run):
        rows = self.rows("SELECT * FROM operations WHERE run=?", run)
        return rows[0] if rows else None

    def write(self, sid, run, op, tool, args, mutation):
        """Local side effects and their receipt share a transaction."""
        with self.connect(True) as db:
            return self.commit_in(db, sid, run, op, tool, args, mutation)

    @staticmethod
    def commit_in(db, sid, run, op, tool, args, mutation):
        if not db.execute("SELECT 1 FROM runs WHERE sid=? AND id=?", (sid, run)).fetchone():
            raise Conflict("会话与运行不匹配")
        row = db.execute("SELECT * FROM operations WHERE run=?", (run,)).fetchone()
        if row:
            if (row["id"], row["tool"], row["args"]) != (op, tool, dump(args)):
                raise Conflict("本轮已有不同的写操作")
            return json.loads(row["result"])
        db.execute("INSERT INTO operations VALUES(?,?,?,?,NULL)", (op, run, tool, dump(args)))
        result = mutation(db, sid, op, args)
        db.execute("UPDATE operations SET result=? WHERE id=?", (dump(result), op))
        return result
