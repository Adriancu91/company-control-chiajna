"""Background worker: runs the scheduled checks every 5 minutes.

Usage: python -m app.worker          (loop)
       python -m app.worker --once   (single run, e.g. from cron or a test)
"""

import logging
import sys
import time

from app.core.db import get_sessionmaker
from app.jobs import run_all

INTERVAL_SECONDS = 300
log = logging.getLogger("ccc.worker")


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


def main(argv: list[str]) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    if "--once" in argv:
        log.info("run: %s", run_once())
        return
    while True:
        try:
            log.info("run: %s", run_once())
        except Exception:  # keep the loop alive; the next run retries
            log.exception("scheduled checks failed")
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main(sys.argv[1:])
