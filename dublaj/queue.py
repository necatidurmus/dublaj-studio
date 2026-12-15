"""SQLite FIFO with transactional claims, per-job isolation and heartbeats."""

import contextlib
import json
import logging
import os
import sqlite3
import tempfile
import threading
import time
import uuid
from pathlib import Path

from . import engine, providers
from .script import JuryOptions, Project, Record


class IdempotencyConflictError(ValueError):
    """Raised when an idempotency key is reused with different job payload or budget."""


@contextlib.contextmanager
def db():
    base = providers.home()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(base / "jobs.db", timeout=15)) as con:
        con.row_factory = sqlite3.Row
        with con:
            con.execute("""CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, title TEXT, spec TEXT, state TEXT, total INTEGER, done INTEGER,
                created REAL, touched REAL, owner TEXT, error TEXT)""")
            con.execute("CREATE TABLE IF NOT EXISTS jury_jobs(id TEXT PRIMARY KEY, phase TEXT)")
            con.execute("""CREATE TABLE IF NOT EXISTS job_auth(
                id TEXT PRIMARY KEY, auth TEXT NOT NULL, max_calls INTEGER NOT NULL DEFAULT 0,
                used_calls INTEGER NOT NULL DEFAULT 0)""")
            con.execute("""CREATE TABLE IF NOT EXISTS idempotency(
                key TEXT PRIMARY KEY, request_hash TEXT NOT NULL, job_id TEXT NOT NULL,
                created REAL NOT NULL)""")
            yield con


class JuryJob(Record):
    project: Project
    options: JuryOptions


def unpack(row):
    if row["phase"] is not None:
        job = JuryJob.model_validate_json(row["spec"])
        return job.project, job.options
    return Project.model_validate_json(row["spec"]), None


def add(project, options=None, *, auth=None, idempotency_key=None, request_hash=None):
    from .jury import steps

    spec = JuryJob(project=project, options=options) if options is not None else project
    uid = uuid.uuid4().hex
    now = time.time()
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if idempotency_key is not None:
            existing = con.execute(
                "SELECT request_hash, job_id FROM idempotency WHERE key=?", (idempotency_key,)
            ).fetchone()
            if existing is not None:
                if existing["request_hash"] != (request_hash or ""):
                    raise IdempotencyConflictError(
                        "Bu işlem anahtarı farklı bir proje veya çağrı bütçesi için zaten kullanıldı."
                    )
                return existing["job_id"]
        con.execute(
            "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                uid,
                project.title,
                spec.model_dump_json(),
                "queued",
                steps(options) if options else len(project.cues),
                0,
                now,
                now,
                "",
                "",
            ),
        )
        if options:
            con.execute("INSERT INTO jury_jobs VALUES(?,?)", (uid, options.phase))
        elif auth is not None:
            con.execute(
                "INSERT INTO job_auth(id, auth, max_calls, used_calls) VALUES(?,?,?,0)",
                (uid, json.dumps(auth, sort_keys=True), int(auth.get("max_calls", 0))),
            )
        if idempotency_key is not None:
            con.execute(
                "INSERT INTO idempotency(key, request_hash, job_id, created) VALUES(?,?,?,?)",
                (idempotency_key, request_hash or "", uid, now),
            )
    return uid


def auth_info(uid):
    with db() as con:
        row = con.execute(
            "SELECT auth, max_calls, used_calls FROM job_auth WHERE id=?", (uid,)
        ).fetchone()
        if not row:
            return None
        data = json.loads(row["auth"])
        data["max_calls"] = row["max_calls"]
        data["used_calls"] = row["used_calls"]
        return data


def lookup_idempotency(key):
    with db() as con:
        row = con.execute("SELECT job_id FROM idempotency WHERE key=?", (key,)).fetchone()
        return row["job_id"] if row else None


def reserve_call(uid):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        updated = con.execute(
            "UPDATE job_auth SET used_calls = used_calls + 1 WHERE id=? AND used_calls < max_calls",
            (uid,),
        ).rowcount
        if updated != 1:
            raise engine.BudgetError(
                "Onaylanan API çağrı sınırı doldu. Kalan çağrı hakkı otomatik yenilenmez."
            )


def listing(uid=None):
    with db() as con:
        q = "SELECT id,title,state,total,done,created,error,phase FROM jobs LEFT JOIN jury_jobs USING(id) "
        if uid:
            return [dict(x) for x in con.execute(q + "WHERE id=?", (uid,))]
        return [dict(x) for x in con.execute(q + "ORDER BY created DESC LIMIT 100")]


def project(uid):
    with db() as con:
        row = con.execute(
            "SELECT spec,phase FROM jobs LEFT JOIN jury_jobs USING(id) WHERE id=?", (uid,)
        ).fetchone()
        if row:
            return unpack(row)[0]


def change(uid, action, *, auth=None, additional_calls=None):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if action == "cancel":
            return con.execute(
                "UPDATE jobs SET state=CASE WHEN state='queued' THEN 'cancelled' ELSE 'stopping' END WHERE id=? AND state IN ('queued','running')",
                (uid,),
            ).rowcount
        updated = con.execute(
            "UPDATE jobs SET state='queued',error='',owner='',created=? WHERE id=? AND state IN ('failed','cancelled')",
            (time.time(), uid),
        ).rowcount
        if updated and auth is not None:
            prev = con.execute(
                "SELECT used_calls FROM job_auth WHERE id=?", (uid,)
            ).fetchone()
            used = int(prev["used_calls"]) if prev else 0
            add_budget = (
                int(additional_calls)
                if additional_calls is not None
                else int(auth.get("max_calls", 0))
            )
            new_max = used + max(0, add_budget)
            stored = dict(auth, max_calls=new_max)
            con.execute(
                """INSERT INTO job_auth(id, auth, max_calls, used_calls) VALUES(?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET auth=excluded.auth, max_calls=excluded.max_calls""",
                (uid, json.dumps(stored, sort_keys=True), new_max, used),
            )
        return updated


def claim():
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            "UPDATE jobs SET state='failed',error='İşçi bağlantısı kesildi. Yeniden deneyin.' WHERE state IN ('running','stopping') AND touched<?",
            (time.time() - 300,),
        )
        row = con.execute(
            "SELECT id,spec,phase FROM jobs LEFT JOIN jury_jobs USING(id) WHERE state='queued' ORDER BY created LIMIT 1"
        ).fetchone()
        if row:
            owner = uuid.uuid4().hex
            con.execute(
                "UPDATE jobs SET state='running',owner=?,touched=? WHERE id=?",
                (owner, time.time(), row["id"]),
            )
            return row["id"], owner, *unpack(row)


def run_one():
    claimed = claim()
    if not claimed:
        return False
    uid, owner, p, options = claimed
    stop = threading.Event()

    def pulse():
        while not stop.wait(15):
            with db() as con:
                con.execute(
                    "UPDATE jobs SET touched=? WHERE id=? AND owner=?", (time.time(), uid, owner)
                )

    def progress(n):
        with db() as con:
            return (
                con.execute(
                    "UPDATE jobs SET touched=?,done=? WHERE id=? AND owner=? AND state='running'",
                    (time.time(), n, uid, owner),
                ).rowcount
                == 1
            )

    watcher = threading.Thread(target=pulse, daemon=True)
    watcher.start()
    error = ""
    try:
        target = providers.home() / uid
        if options:
            from .jury import run

            # Publish both files together. Cancellation leaves partial results in the cache only.
            with tempfile.TemporaryDirectory(dir=providers.home()) as tmp:
                stage = Path(tmp) / "result"
                run(p, options, stage, progress)
                with db() as con:
                    con.execute("BEGIN IMMEDIATE")
                    current = con.execute(
                        "SELECT 1 FROM jobs WHERE id=? AND state='running' AND owner=?",
                        (uid, owner),
                    ).fetchone()
                    if not current:
                        raise engine.Cancelled()
                    if not target.exists():
                        os.replace(stage, target)
                    con.execute(
                        "UPDATE jobs SET state='done',done=total WHERE id=? AND owner=?",
                        (uid, owner),
                    )
        else:
            auth = auth_info(uid)
            engine.render(
                p,
                target,
                progress,
                auth=auth,
                reserve_call=lambda: reserve_call(uid),
                require_auth=True,
            )
        status = "done"
    except engine.Cancelled:
        status = "cancelled"
    except engine.BudgetError as e:
        status = "failed"
        logging.error("Job %s blocked by budget/model guard (%s)", uid, type(e).__name__)
        error = str(e)
    except Exception as e:
        status = "failed"
        logging.error("Job %s failed (%s)", uid, type(e).__name__)
        error = (
            (
                "Jüri analizi tamamlanamadı. Yerel model ortamını ve ses dosyalarını kontrol edin. "
                + type(e).__name__
            )
            if options
            else (
                "Ses üretilemedi. Bağlantıyı, PCM16 WAV biçimini ve ses modelini kontrol edin. "
                + type(e).__name__
            )
        )
    finally:
        stop.set()
        watcher.join()
    with db() as con:
        con.execute(
            "UPDATE jobs SET state=CASE WHEN state='stopping' THEN 'cancelled' ELSE ? END,error=? WHERE id=? AND owner=? AND state IN ('running','stopping')",
            (status, error, uid, owner),
        )
    return True


def worker(stop):
    while not stop.is_set():
        if not run_one():
            stop.wait(0.6)
