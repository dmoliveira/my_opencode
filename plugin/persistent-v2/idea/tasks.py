"""Bounded read of the SQLite store selected by oc config (oc 0.3.1)."""

import json
import re
import sqlite3
import sys
from datetime import datetime

# Only skip JSON expansion for the store's canonical empty array.
IDEA = """case when t.labels = '[]' then 0
          else exists (select 1 from json_each(t.labels) where value = 'idea') end"""
STATES = ("doing", "blocked", "not-started", "done", "failed", "canceled")


def counts(db, scope):
    # One consistent snapshot, at most six groups, no task text or history.
    tasks = dict.fromkeys(STATES, 0)
    ideas = tasks.copy()
    for status, total, tagged in db.execute(f"""
        select status, count(*), sum({IDEA}) from task t
        where scope_key = ? group by status limit 7
    """, (scope,)):
        if status not in tasks:
            sys.exit(10)
        tasks[status], ideas[status] = total, tagged
    return {"tasks": tasks, "ideas": ideas}


# A terminal transition can delete active-task before end-session. Use only
# surviving evidence, including the explicit ID tokens recorded by the pane
# workflow. Never infer ownership from overlapping times or a shared checkout.
# Keep the indexed ID lookup separate so SQLite can reuse the union across
# all three binding reads. Only literal title hits need the Python token check.
SESSION = """
and t.id in (
    with bindings as (
        select id, last_task_id from session where id = :session and scope_key = :scope
        union
        select id, last_task_id from session
        where :opencode and scope_key = :scope and actor = 'opencode'
            and instr(title, :session) and mentions(title)
    )
    select last_task_id from bindings
    union select to_id from link join bindings b on b.id = from_id
        where from_type = 'session' and edge_type = 'active-task' and to_type = 'task'
    union select task_id from session_file_change join bindings b on b.id = session_id
    union select entity_id from event where entity_type = 'task' and event_type = 'noted'
        and instr(text, :session) and mentions(text)
    union select value from json_each(:ideas)
)
"""

QUERY = """
select t.id, substr(title, 1, 400), substr(coalesce(nullif(trim(summary), ''), goal, ''), 1, 600),
       priority, status, created_at, started_at,
       case when status in ('done', 'failed', 'canceled') then coalesce(case when status = 'done' then done_at end, (
           select e.created_at from event e where e.entity_type = 'task'
               and e.entity_id = t.id and e.event_type = t.status
           order by e.created_at desc, e.id desc limit 1
       )) end as closed
from task t
where scope_key = :scope
  and (:priority is null or priority = :priority)
  and (:status = 'all' or status = :status
       or (:status = 'open' and status in ('not-started', 'doing', 'blocked'))
       or (:status = 'closed' and status in ('done', 'failed', 'canceled')))
  and (:find is null or matches(t.id) or matches(title) or matches(summary) or matches(goal))
  {session}
  {label}
order by case status when 'doing' then 0 when 'blocked' then 1 when 'not-started' then 2 else 3 end,
         closed desc, priority, created_at desc, t.id desc
limit :limit offset :offset
"""


def timestamp(value):
    if isinstance(value, str):
        try:
            instant = datetime.fromisoformat(value)
            if instant.tzinfo is not None:
                return int(instant.timestamp() * 1000)
        except (ValueError, OverflowError, OSError):
            pass
    return None


def clip(value, limit):
    line = re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", value)
    line = " ".join(line.split())
    return line if len(line) <= limit else line[:limit - 1] + "…"


def read(db, request):
    db.execute("pragma trusted_schema = off")
    db.execute("pragma query_only = on")
    db.execute("begin")
    if db.execute("select max(dirty) from __codememory_migrations").fetchone() != (0,):
        sys.exit(10)
    if request.get("counts"):
        return counts(db, request["scope"])
    session = request.get("session", "")
    needle = request.get("find", "").casefold()
    token = re.compile(r"(?<![\w-])" + re.escape(session) + r"(?![\w-])")
    db.create_function("mentions", 1, lambda text: bool(token.search(text or "")))
    db.create_function("matches", 1, lambda text: needle in (text or "").casefold())
    if session.startswith("session_") and not db.execute(
        "select 1 from session where scope_key = :scope and id = :session", request
    ).fetchone():
        sys.exit(11)
    params = dict(request, priority=request.get("priority"), find=needle or None,
                  opencode=session.startswith("ses_"), ideas=json.dumps(request["links"]))
    label = ""
    if request.get("ideas") == "repo":
        label = f"and {IDEA}"
    elif request.get("ideas") == "pending":
        label = f"and ({IDEA} or t.id in (select value from json_each(:ideas)))"
    rows = []
    for record in db.execute(QUERY.format(session=SESSION if session else "", label=label), params):
        if len(rows) == request["limit"] - 1:
            return {"rows": rows, "more": True}
        task, title, description, priority, status, opened, started, closed = record
        if not re.fullmatch(r"task_[\w-]{1,100}", task) or not re.fullmatch("P[0-3]", priority):
            sys.exit(10)
        if status not in STATES:
            sys.exit(10)
        rows.append({
            "id": task, "title": clip(title, 140), "description": clip(description, 220),
            "priority": priority, "status": status, "opened": timestamp(opened),
            "started": timestamp(started), "closed": timestamp(closed),
        })
    return {"rows": rows, "more": False}


if __name__ == "__main__":
    request = json.load(sys.stdin)
    try:
        # A running server can still send a path until its plugin reloads.
        if "uri" in request:
            uri = request["uri"]
        else:
            from pathlib import Path

            uri = Path(request.get("database")).as_uri()
        # Only this reader supplies SQLite options.
        if not isinstance(uri, str) or not uri.startswith("file:///") or "?" in uri or "#" in uri:
            sys.exit(10)
        db = sqlite3.connect(uri + "?mode=ro", uri=True, timeout=0.4)
        try:
            print(json.dumps(read(db, request), ensure_ascii=False))
        finally:
            db.close()
    except (TypeError, ValueError):
        sys.exit(10)
    except sqlite3.Error as error:
        code = getattr(error, "sqlite_errorcode", 0) & 255
        if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            sys.exit(12)
        if code in (sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_PERM, sqlite3.SQLITE_AUTH, sqlite3.SQLITE_READONLY):
            sys.exit(13)
        sys.exit(10)
