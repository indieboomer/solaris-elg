"""Copied from SOLARIS backend/jobs.py (rev 761754f, unchanged apart from the thread name); see PROVENANCE.md.

Persistent job queue with pause / resume / cancel and a CPU-core limit.

* Jobs are rows in SQLite; a single runner thread executes them one at a time (FIFO).
* Heavy work is fanned out with ``ctx.map`` into a process pool whose size is limited by
  the ``max_workers`` setting (or the job's own lower limit).
* Work is split into named *units*; completed units are recorded, so a job interrupted by
  a pause, a container restart or a crash resumes where it stopped instead of starting over.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import threading
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from typing import Any, Callable, Iterable

from . import config, db

JOB_TYPES: dict[str, dict] = {}


class Cancelled(Exception):
    pass


def job_type(name: str, title: str, description: str = ""):
    """Register a function ``fn(ctx, params) -> dict`` as a job type."""
    def deco(fn):
        JOB_TYPES[name] = {"fn": fn, "title": title, "description": description}
        return fn
    return deco


def _children_cpu() -> float:
    try:
        import resource
        r = resource.getrusage(resource.RUSAGE_CHILDREN)
        return r.ru_utime + r.ru_stime
    except (ImportError, OSError):
        return 0.0


def _timed_call(func, item):
    """Run a unit and return its CPU time, including external programs it started (e.g. REMAPF)."""
    t0, c0 = time.process_time(), _children_cpu()
    out = func(item)
    return out, (time.process_time() - t0) + (_children_cpu() - c0)


class JobContext:
    def __init__(self, job_id: int, params: dict, workers: int, shutdown: threading.Event):
        self.job_id = job_id
        self.params = params
        self.workers = workers
        self._shutdown = shutdown
        self._last_progress_write = 0.0
        self.unit_prefix = ""          # set by orchestrators so sub-steps have distinct unit keys

    # ---- status -------------------------------------------------------------------
    def _status(self) -> str:
        with db.conn() as c:
            r = c.execute("SELECT status FROM jobs WHERE id=?", (self.job_id,)).fetchone()
        return r["status"] if r else "cancelled"

    def checkpoint(self) -> None:
        """Block while paused; raise Cancelled if cancelled or the server shuts down."""
        announced = False
        while True:
            if self._shutdown.is_set():
                raise Cancelled("server shutdown")
            st = self._status()
            if st == "cancelled":
                raise Cancelled("cancelled by user")
            if st != "paused":
                if announced:
                    self.log("Job resumed")
                return
            if not announced:
                self.log("Job paused")
                announced = True
            time.sleep(1.0)

    def progress(self, frac: float, message: str = "", force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_progress_write < 0.5 and frac < 1:
            return
        self._last_progress_write = now
        with db.conn() as c:
            c.execute("UPDATE jobs SET progress=?, message=? WHERE id=?",
                      (float(max(0.0, min(1.0, frac))), message, self.job_id))

    def log(self, message: str, level: str = "info") -> None:
        db.log(message, level, self.job_id)

    def add_cpu(self, seconds: float) -> None:
        with db.conn() as c:
            c.execute("UPDATE jobs SET cpu_seconds = cpu_seconds + ? WHERE id=?", (seconds, self.job_id))

    # ---- resumable units ----------------------------------------------------------
    def done_units(self) -> set[str]:
        with db.conn() as c:
            rows = c.execute("SELECT unit FROM job_units WHERE job_id=?", (self.job_id,))
            p = self.unit_prefix
            return {r["unit"][len(p):] for r in rows if r["unit"].startswith(p)}

    def mark_done(self, unit: str) -> None:
        with db.conn() as c:
            c.execute("INSERT OR IGNORE INTO job_units(job_id, unit) VALUES(?,?)",
                      (self.job_id, self.unit_prefix + unit))

    # ---- parallel map -------------------------------------------------------------
    def map(self, func: Callable[[Any], Any], items: Iterable[tuple[str, Any]],
            on_result: Callable[[str, Any], None], total: int | None = None,
            label: str = "") -> int:
        """Run ``func(item)`` for each ``(unit_key, item)`` not yet completed.

        ``on_result(key, result)`` is called in the runner thread (safe place to write
        files); the unit is then marked done. Returns the number of units processed now.
        """
        done = self.done_units()
        items = list(items)
        todo = [(k, it) for k, it in items if k not in done]
        total = total or len(items)
        n_done = total - len(todo)
        processed = 0
        if not todo:
            return 0
        ctx = mp.get_context("forkserver")
        with ProcessPoolExecutor(max_workers=self.workers, mp_context=ctx) as pool:
            pending: dict = {}
            queue = list(todo)
            try:
                while queue or pending:
                    # keep at most 2 tasks per worker in flight so pause/cancel is responsive
                    paused = self._status() == "paused"
                    while queue and len(pending) < 2 * self.workers and not paused:
                        k, it = queue.pop(0)
                        pending[pool.submit(_timed_call, func, it)] = k
                    if not pending:
                        self.checkpoint()  # paused with nothing running -> block here
                        continue
                    finished, _ = wait(list(pending), timeout=1.0, return_when=FIRST_COMPLETED)
                    for fut in finished:
                        k = pending.pop(fut)
                        try:
                            res, cpu = fut.result()
                        except Exception as exc:  # unit failure must not stop the job
                            self.log(f"{label} unit {k} failed: {exc!r}", "warning")
                            res, cpu = None, 0.0
                        if res is not None:
                            on_result(k, res)
                        self.mark_done(k)
                        self.add_cpu(cpu)
                        processed += 1
                        n_done += 1
                        self.progress(n_done / total, f"{label} {n_done}/{total}")
                    st = self._status()
                    if st == "cancelled" or self._shutdown.is_set():
                        for fut in pending:
                            fut.cancel()
                        raise Cancelled(st)
            except Cancelled:
                pool.shutdown(wait=False, cancel_futures=True)
                raise
        return processed


# ---------------------------------------------------------------------------------------
def submit(job_type_name: str, params: dict | None = None, workers: int | None = None,
           parent_id: int | None = None) -> int:
    if job_type_name not in JOB_TYPES:
        raise KeyError(f"unknown job type {job_type_name}")
    with db.conn() as c:
        cur = c.execute(
            "INSERT INTO jobs(type, params, status, workers, created, parent_id) VALUES(?,?,?,?,?,?)",
            (job_type_name, json.dumps(params or {}), "queued", workers, time.time(), parent_id),
        )
        jid = cur.lastrowid
    db.log(f"Job #{jid} '{job_type_name}' queued", job_id=jid)
    return jid


def set_status(job_id: int, action: str) -> dict | None:
    with db.conn() as c:
        row = c.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            return None
        st = row["status"]
        new = None
        if action == "pause" and st in ("queued", "running"):
            new = "paused"
        elif action == "resume" and st == "paused":
            # a paused job that already started continues in the runner; otherwise requeue
            started = c.execute("SELECT started FROM jobs WHERE id=?", (job_id,)).fetchone()["started"]
            new = "running" if (started and _runner.current == job_id) else "queued"
        elif action == "cancel" and st in ("queued", "running", "paused"):
            new = "cancelled"
        elif action == "retry" and st in ("failed", "cancelled"):
            new = "queued"
        if new:
            c.execute("UPDATE jobs SET status=?, finished=CASE WHEN ?='cancelled' THEN ? ELSE finished END WHERE id=?",
                      (new, new, time.time(), job_id))
    if new:
        db.log(f"Job #{job_id}: {action}", job_id=job_id)
    return get(job_id)


def get(job_id: int) -> dict | None:
    with db.conn() as c:
        return db.row_to_dict(c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())


def list_jobs(limit: int = 100) -> list[dict]:
    with db.conn() as c:
        rows = c.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [db.row_to_dict(r) for r in rows]


class Runner:
    def __init__(self):
        self.shutdown = threading.Event()
        self.thread: threading.Thread | None = None
        self.current: int | None = None

    def start(self):
        # A previous runner in this process (app restarted in-process) must be fully stopped first.
        if self.thread is not None and self.thread.is_alive():
            self.stop()
        self.shutdown.clear()
        # Jobs that were running when the container stopped are resumed from their units.
        with db.conn() as c:
            c.execute("UPDATE jobs SET status='queued', message='resumed after restart' WHERE status='running'")
        self.thread = threading.Thread(target=self._loop, name="elg-runner", daemon=True)
        self.thread.start()

    def stop(self, timeout: float = 30.0):
        self.shutdown.set()
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout)

    def _next(self):
        with db.conn() as c:
            return c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()

    def _loop(self):
        while not self.shutdown.is_set():
            row = self._next()
            if row is None:
                time.sleep(1.0)
                continue
            self._run(db.row_to_dict(row))

    def _run(self, job: dict):
        jid = job["id"]
        settings = config.load_settings()
        workers = max(1, min(job.get("workers") or settings["max_workers"], settings["max_workers"]))
        with db.conn() as c:
            c.execute("UPDATE jobs SET status='running', started=COALESCE(started, ?), error=NULL WHERE id=?",
                      (time.time(), jid))
        self.current = jid
        spec = JOB_TYPES.get(job["type"])
        ctx = JobContext(jid, job["params"] or {}, workers, self.shutdown)
        db.log(f"Job #{jid} '{job['type']}' started with {workers} worker(s)", job_id=jid)
        t0 = time.process_time()
        try:
            if spec is None:
                raise KeyError(f"job type {job['type']} not registered")
            result = spec["fn"](ctx, job["params"] or {})
            with db.conn() as c:
                c.execute("UPDATE jobs SET status='done', progress=1, finished=?, result=?, message='done' WHERE id=?",
                          (time.time(), json.dumps(result or {}, default=str), jid))
            db.log(f"Job #{jid} finished", job_id=jid)
        except Cancelled as exc:
            if not self.shutdown.is_set():
                with db.conn() as c:
                    c.execute("UPDATE jobs SET status='cancelled', finished=? WHERE id=?", (time.time(), jid))
                db.log(f"Job #{jid} cancelled ({exc})", "warning", jid)
        except Exception as exc:
            tb = traceback.format_exc()
            with db.conn() as c:
                c.execute("UPDATE jobs SET status='failed', finished=?, error=? WHERE id=?", (time.time(), tb, jid))
            db.log(f"Job #{jid} failed: {exc!r}", "error", jid)
        finally:
            ctx.add_cpu(time.process_time() - t0)
            self.current = None


_runner = Runner()


def runner() -> Runner:
    return _runner
