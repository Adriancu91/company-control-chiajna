"""Background worker: runs the scheduled checks every 5 minutes.

Usage: python -m app.worker          (loop)
       python -m app.worker --once   (single run, e.g. from cron or a test)
       python -m app.worker --health (container health check: last good run < 15 min ago)
"""

import logging
import os
import sys
import time
from pathlib import Path

from app.core.db import get_sessionmaker
from app.jobs import run_all, send_pushes

INTERVAL_SECONDS = 300
PUSH_SECONDS = 5  # phone notifications go out within a few seconds
# Touched after every successful run; the container health check looks at its age.
HEARTBEAT = Path(os.environ.get("CCC_WORKER_HEARTBEAT", "/tmp/ccc-worker-heartbeat"))  # noqa: S108 (container-private /tmp)
log = logging.getLogger("ccc.worker")


def beat() -> None:
    HEARTBEAT.write_text(str(int(time.time())))


def healthy(max_age: int = 3 * INTERVAL_SECONDS) -> bool:
    try:
        return time.time() - HEARTBEAT.stat().st_mtime < max_age
    except OSError:
        return False


def run_once() -> dict[str, int]:
    db = get_sessionmaker()()
    try:
        result = run_all(db)
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def push_once() -> int:
    db = get_sessionmaker()()
    try:
        n = send_pushes(db)
        db.commit()
        if n:
            log.info("pushed %s", n)
        return n
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main(argv: list[str]) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    if "--health" in argv:
        sys.exit(0 if healthy() else 1)
    if "--once" in argv:
        log.info("run: %s", run_once())
        return
    last: float | None = None  # run the checks at once on start (the health check waits for it)
    while True:
        if last is None or time.monotonic() - last >= INTERVAL_SECONDS:
            last = time.monotonic()
            try:
                log.info("run: %s", run_once())
                beat()
            except Exception:  # keep the loop alive; the next run retries
                log.exception("scheduled checks failed")
        try:
            push_once()
        except Exception:
            log.exception("sending notifications failed")
        time.sleep(PUSH_SECONDS)


if __name__ == "__main__":
    main(sys.argv[1:])
