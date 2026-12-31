import os
import time

from app import worker


def test_health_follows_heartbeat(tmp_path, monkeypatch):
    hb = tmp_path / "hb"
    monkeypatch.setattr(worker, "HEARTBEAT", hb)
    assert not worker.healthy()
    worker.beat()
    assert worker.healthy()
    old = time.time() - 3 * worker.INTERVAL_SECONDS - 5
    os.utime(hb, (old, old))
    assert not worker.healthy()
