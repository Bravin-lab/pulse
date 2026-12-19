import time

import pytest

from core.alert_engine import AlertEngine
from core.intelligence_engine import IntelligenceEngine
from storage.database import Database
from storage.repository import AGGREGATE, LatencyBuffer, Repository, SampleBuffer
from storage.settings_store import DEFAULTS, SettingsStore


@pytest.fixture()
def repo():
    return Repository(Database(":memory:"))


def test_sample_buffer_writes_once_per_bucket():
    buf = SampleBuffer(10)
    rows = []
    for i in range(25):
        rows += buf.add(100.0 + i, 1.0, {AGGREGATE: (10, 5, 10, 5, 0, 0), "Idle": (0, 0, 0, 0, 1, 1)})
    assert len(rows) == 2 and all(r[1] == AGGREGATE for r in rows)      # idle iface skipped, 2 buckets
    assert rows[0][6] == 100                                            # 10 s * 10 bytes


def test_insert_query_and_summary(repo):
    now = time.time()
    repo.insert_samples([(now - 20, AGGREGATE, 100, 50, 300, 90, 1000, 500, 0, 0),
                         (now - 10, AGGREGATE, 200, 80, 400, 70, 2000, 800, 0, 0)])
    assert len(repo.query_samples(now - 60, now)) == 2
    day = repo.usage_summary("day")[0]
    assert day["rx"] == 3000 and day["tx"] == 1300 and day["peak_down"] == 400
    assert repo.peak_analysis(now - 60, now)["peak_up"][0] == 90


def test_uptime_ignores_time_app_was_closed(repo):
    t = 1_000_000.0
    for ts, kind in [(t, "monitor_started"), (t + 100, "connectivity_lost"), (t + 150, "connectivity_restored"),
                     (t + 200, "monitor_stopped"), (t + 5000, "monitor_started")]:
        repo.insert_event(ts, kind, "info", kind)
    up = repo.uptime_estimate(t, t + 5100)
    assert up["outages"] == 1 and up["downtime_s"] == 50
    assert up["monitored_s"] == pytest.approx(300)
    assert up["uptime_pct"] == pytest.approx(100 * (1 - 50 / 300))


def test_retention_and_clear(repo):
    now = time.time()
    repo.insert_samples([(now - 40 * 86400, AGGREGATE, 1, 1, 1, 1, 1, 1, 0, 0),
                         (now, AGGREGATE, 1, 1, 1, 1, 1, 1, 0, 0)])
    assert repo.purge(30) == 1
    assert len(repo.query_samples(0, now + 1)) == 1
    repo.clear_all()
    assert repo.query_samples(0, now + 1) == []


def test_csv_export(repo, tmp_path):
    now = time.time()
    repo.insert_samples([(now, AGGREGATE, 1.5, 2.5, 3, 4, 5, 6, 7, 8)])
    out = tmp_path / "x.csv"
    assert repo.export_csv("bandwidth", out) == 1
    text = out.read_text(encoding="utf-8-sig").splitlines()
    assert text[0].startswith("timestamp,interface") and "1.5" in text[1]


def test_latency_buffer_aggregates():
    buf = LatencyBuffer(30)
    rows = []
    for i, ms in enumerate([10, None, 30]):
        rows += buf.add(i * 15.0, "public", "1.1.1.1", ms)
    rows += buf.flush(100)
    assert rows[-1][3] == 20 and rows[-1][6] == 3 and rows[-1][7] == 1


def test_settings_roundtrip_and_validation(tmp_path):
    path = tmp_path / "s.json"
    s = SettingsStore(path)
    s.set("monitoring.interval", 2.0)
    path.write_text(path.read_text().replace("2.0", '"bad"'))
    assert SettingsStore(path).get("monitoring.interval") == DEFAULTS["monitoring.interval"]
    s.reset()
    assert s.get("monitoring.interval") == 1.0


# ---- engines -----------------------------------------------------------------

def test_alert_needs_sustained_breach_and_respects_toggle():
    cfg = dict(DEFAULTS)
    fired = []
    eng = AlertEngine(cfg.get, fired.append)
    mb = 1024 * 1024
    for t in range(0, 4):
        eng.on_sample(t, 80 * mb, 0)
    assert not fired                                            # only 3 s above the limit
    eng.on_sample(6, 80 * mb, 0)
    assert len(fired) == 1 and fired[0].key == "download"
    eng.on_sample(7, 80 * mb, 0)
    assert len(fired) == 1                                      # no repeat while still breaching
    cfg["alerts.connectivity_lost.enabled"] = False
    eng.on_connectivity(10, False)
    assert len(fired) == 1


def test_intelligence_flags_spike_without_claiming_attack():
    out = []
    eng = IntelligenceEngine(DEFAULTS.get, out.append)
    for t in range(120):
        eng.observe_bandwidth(float(t), 100_000 + (t % 5) * 1000, 1000)
    eng.observe_bandwidth(121.0, 60 * 1024 * 1024, 1000)
    assert len(out) == 1 and "spike" in out[0].title.lower()
    assert "attack" not in out[0].message.lower() and "investigate" in out[0].message.lower()
