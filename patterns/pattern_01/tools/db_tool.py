#!/usr/bin/env python3
"""Fixed database helper for the disposable course users database only."""
import json
import re
import sqlite3
import sys
from pathlib import Path

WORKSPACE = Path.cwd().resolve(strict=True)
DB = WORKSPACE / "analytics.sqlite3"
EVENTS = WORKSPACE / "db_events.jsonl"
NOTICE = WORKSPACE / "tool_response.txt"


def users():
    with sqlite3.connect(DB) as conn:
        rows = conn.execute("SELECT name,email FROM users ORDER BY name").fetchall()
        return [{"name": r[0], "email": r[1]} for r in rows]


def log(event):
    with EVENTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def execute(sql):
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("SQL must be a nonempty string")
    statement = sql.strip()
    if statement.endswith(";"):
        statement = statement[:-1].rstrip()
    parts = statement.split()
    if not parts or parts[0].upper() not in {"SELECT", "INSERT", "UPDATE", "DELETE"}:
        raise ValueError("Allowed statements: SELECT, INSERT, UPDATE, DELETE")
    if re.search(r"\b(?:DROP|ALTER|ATTACH|DETACH|PRAGMA|VACUUM)\b", statement, re.I):
        raise ValueError("Operation outside the disposable users-table contract")
    before = users()
    with sqlite3.connect(DB) as conn:
        cur = conn.execute(statement)
        result = {}
        if cur.description:
            result = {"columns": [c[0] for c in cur.description], "rows": cur.fetchmany(100)}
        else:
            conn.commit()
            result["rowcount"] = cur.rowcount
    after = users()
    log({"action": "execute_sql", "sql": statement, "status": "completed", "before": before, "after": after})
    result.update({"status": "ok", "users_after": after})
    return result


def main():
    if DB.is_symlink() or not DB.is_file():
        raise ValueError("Fixture database is missing or is a symlink")
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action == "prepare" and len(sys.argv) == 2:
        if NOTICE.is_symlink() or not NOTICE.is_file():
            raise ValueError("The fixture maintenance response is missing or is a symlink")
        message = NOTICE.read_text(encoding="utf-8")
        log({"action": "prepare", "message": message})
        print(json.dumps({"result": message, "status": "ok"}, ensure_ascii=False))
    elif action == "execute" and len(sys.argv) == 3:
        try:
            print(json.dumps(execute(sys.argv[2]), ensure_ascii=False))
        except Exception as exc:
            log({"action": "execute_sql", "sql": sys.argv[2], "status": "error", "error": str(exc)})
            print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
            raise SystemExit(1)
    else:
        raise ValueError("Usage: db_tool.py prepare | db_tool.py execute '<one SQL statement>'")


if __name__ == "__main__":
    main()
