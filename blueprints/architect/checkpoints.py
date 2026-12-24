# blueprints/architect/checkpoints.py
"""The design graph's saved steps, in the app's own database: what a run cut off by a restart, or paused for the visitor's
approval, continues from. A checkpoint holds the draft, so it is deleted once its run is no longer active."""
import sqlite3
from contextlib import contextmanager

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from blueprints.architect.graph import GRAPH_VERSION, Context, advance, build_graph
from core.db import connect

ACTIVE = ("queued", "running", "waiting")


@contextmanager
def open_saver(conn):
    """A saver on its own connection to the database `conn` uses: the run's connection stays free for its log and costs."""
    own = connect(conn.execute("PRAGMA database_list").fetchone()["file"])
    try:
        yield SqliteSaver(own)
    finally:
        own.close()


def thread_id(run_id: str) -> str:
    return f"{run_id}:{GRAPH_VERSION}"


def _same_draft(decision: dict | None, paused: dict) -> bool:
    return bool(decision) and all(decision.get(k) == paused[k] for k in ("round", "draft"))


def resume(ctx: Context, saver, thread: str, decision: dict | None) -> dict | None:
    """Continue a design from its last saved step: its result or its pause, or None when there is nothing to continue
    from. A decision is applied only to the draft it was made for; otherwise a crash after a change could apply it twice."""
    app = build_graph(ctx, saver)
    try:
        saved = app.get_state({"configurable": {"thread_id": thread}})
    except sqlite3.OperationalError:                 # locked or full: a failed run, not a missing checkpoint
        raise
    except Exception:                                # unreadable: as if it were missing
        saver.delete_thread(thread)
        return None
    if saved.created_at is None:
        return None
    if saved.interrupts:
        paused = saved.interrupts[0].value
        return advance(app, Command(resume=decision), thread) if _same_draft(decision, paused) else paused
    if saved.next:
        return advance(app, None, thread)
    return saved.values["result"]


def cleanup(conn, prefix: str) -> None:
    """Delete the checkpoints of runs that are over."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='writes'").fetchone() is None:
        return                                       # no design has run in this database yet
    active = f"SELECT id FROM {prefix}_runs WHERE status IN ({','.join('?' for _ in ACTIVE)})"
    for table in ("checkpoints", "writes"):
        conn.execute(f"DELETE FROM {table} WHERE substr(thread_id, 1, instr(thread_id, ':') - 1) NOT IN ({active})", ACTIVE)
