"""The background worker: runs builds from the job queue, and queues every
client's nightly build.

    python -m eidact.worker

One worker is enough for a handful of clients; run a second one and they
share the queue safely (each job is claimed by exactly one).
"""
import contextlib
import io
import signal
import time
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

from . import jobs
from .build import build_tenant
from .pg import close, migrate, q, tx
from .settings import NIGHTLY_AT, TIMEZONE

_stop = False


def _graceful(*_):
    global _stop
    _stop = True


def queue_nightly(now: datetime):
    """Once a day, after NIGHTLY_AT local time, queue a build per active client with files."""
    hh, mm = (int(x) for x in NIGHTLY_AT.split(":"))
    if (now.hour, now.minute) < (hh, mm):
        return
    since = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    with tx() as c:   # skip a client that already had a build since tonight's time (manual, upload, first load)
        due = q(c, """SELECT t.id FROM tenant t WHERE t.active
                      AND EXISTS (SELECT 1 FROM upload u WHERE u.tenant_id = t.id)
                      AND NOT EXISTS (SELECT 1 FROM job j WHERE j.tenant_id = t.id AND j.created_at >= %s)""", [since])
    for t in due:
        jobs.enqueue(t["id"], "nightly")


def run_one() -> bool:
    job = jobs.claim()
    if not job:
        return False
    out = io.StringIO()
    ok = True
    with contextlib.redirect_stdout(out):
        try:
            print(f"Build for {job['slug']} ({job['reason']}) started {datetime.now():%d %b %H:%M:%S}")
            build_tenant(job["slug"])
        except Exception as e:
            ok = False
            print(f"FAILED: {e}")
            traceback.print_exc(file=out)
    jobs.finish(job["id"], ok, out.getvalue())
    print(f"job {job['id']} {job['slug']}: {'done' if ok else 'failed'}", flush=True)
    return True


def main():
    signal.signal(signal.SIGTERM, _graceful)
    signal.signal(signal.SIGINT, _graceful)
    migrate()
    with tx() as c:                       # a job left running by a crash will never finish
        c.execute("""UPDATE job SET status = 'failed', finished_at = now(), log = coalesce(log, '') || 'Worker restarted during this build.'
                     WHERE status = 'running'""")
    print(f"worker ready; nightly builds at {NIGHTLY_AT} {TIMEZONE}", flush=True)
    tz = ZoneInfo(TIMEZONE)
    last_check = 0.0
    while not _stop:
        if time.time() - last_check > 60:
            try:
                queue_nightly(datetime.now(tz))
            except Exception as e:
                print(f"nightly check failed: {e}", flush=True)
            last_check = time.time()
        try:
            if run_one():
                continue
        except Exception as e:
            print(f"worker error: {e}", flush=True)
        time.sleep(3)
    close()
    print("worker stopped", flush=True)


if __name__ == "__main__":
    main()
