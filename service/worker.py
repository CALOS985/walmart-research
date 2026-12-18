"""SQL schedules and heartbeat only. All Walmart pages are read by local browser tabs."""
import logging
import os
import signal
import time
from contextlib import contextmanager
from pathlib import Path
from sqlalchemy import delete, select, text, update
from . import browser, database as db, research as r
from .auth import now

class PageError(ValueError):
    pass

@contextmanager
def singleton(engine):
    """Hold a process-lifetime lock; restarts cannot duplicate an active collector."""
    if engine.dialect.name == "postgresql":
        with engine.connect() as c:
            if not c.execute(text("SELECT pg_try_advisory_lock(813794203)")).scalar():
                raise RuntimeError("采集进程已运行；仅启动一个 worker。")
            try:
                yield
            finally:
                c.execute(text("SELECT pg_advisory_unlock(813794203)"))
    else:
        lock_path = Path(engine.url.database).resolve().with_suffix(".worker.lock")
        with lock_path.open("a+b") as f:
            f.seek(0)
            f.write(b"0")
            f.flush()
            f.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                yield
            finally:
                if os.name == "nt":
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


class Worker:
    def __init__(self, engine, profile_dir=None):
        self.engine = engine
        self.last_schedule = 0
        self.stop = False

    def heartbeat(self):
        with self.engine.begin() as c:
            c.execute(update(db.worker_state).where(db.worker_state.c.id == 1).values(heartbeat=time.time()))

    def schedules(self):
        if time.monotonic()-self.last_schedule < 30:
            return
        self.last_schedule = time.monotonic()
        with self.engine.begin() as c:
            c.execute(delete(db.limits).where(db.limits.c.expires < time.time()))
            c.execute(delete(db.sessions).where(db.sessions.c.expires < time.time()))
            browser.check_stalled_runs(c)
        with self.engine.connect() as c:
            due_ids = [(row["owner_id"], row["id"]) for row in c.execute(select(db.keywords).join(db.users,
                db.users.c.id == db.keywords.c.owner_id).where(db.users.c.enabled == True, db.keywords.c.enabled == True,
                db.keywords.c.next_run_at <= now())).mappings()]
        for uid, kid in due_ids:
            try:
                with self.engine.begin() as c:
                    if c.dialect.name == "sqlite":
                        c.exec_driver_sql("BEGIN IMMEDIATE")
                    u = c.execute(select(db.users).where(db.users.c.id == uid).with_for_update()).mappings().first()
                    if not u or not u["enabled"]:
                        continue
                    key = c.execute(select(db.keywords).where(db.keywords.c.owner_id == uid,
                        db.keywords.c.id == kid)).mappings().first()
                    if key:
                        r.enqueue_schedule(c, u, key)
            except ValueError:
                # Quotas do not erase due schedules; later ticks try once capacity becomes available.
                continue

    def next_job(self):
        # Compatibility entry point: the server never claims or navigates a browser job.
        return None

    def process(self, *args, **kwargs):
        raise PageError("服务器浏览器采集已停用，请在当前浏览器连接采集助手。")

    def run(self):
        db.initialize(self.engine)
        with singleton(self.engine):
            with self.engine.connect() as c:
                owners = list(c.execute(select(db.runs.c.owner_id).where(db.runs.c.status.in_(r.ACTIVE)).distinct()).scalars())
            for uid in owners:
                with self.engine.begin() as c:
                    r.migrate_browser_jobs(c, uid)
            while not self.stop:
                self.heartbeat()
                self.schedules()
                time.sleep(1)

def main():
    logging.basicConfig(level=logging.INFO)
    engine = db.make_engine(db.DATABASE_URL)
    worker = Worker(engine)
    signal.signal(signal.SIGTERM, lambda *_: setattr(worker, "stop", True))
    signal.signal(signal.SIGINT, lambda *_: setattr(worker, "stop", True))
    worker.run()

if __name__ == "__main__":
    main()
