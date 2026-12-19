from core.latency_monitor import ConnectivityTracker, LatencyStats, ProbeEvent
from utils.network_utils import is_valid_host, parse_route_print


def ev(ms):
    return ProbeEvent(0, "public", "1.1.1.1", ms is not None, ms, "icmp", "")


def test_stats():
    s = LatencyStats()
    for v in (10, 20, None, 30):
        s.record(ev(v))
    assert (s.sent, s.received) == (4, 3)
    assert s.avg_ms == 20 and s.min_ms == 10 and s.max_ms == 30
    assert s.session_loss_pct == 25
    assert s.consecutive_failures == 0
    assert s.recent_loss_pct(min_samples=5) is None       # not enough data -> unavailable, not 0


def test_connectivity_needs_consecutive_failures():
    t = ConnectivityTracker(threshold=3)
    assert t.update(True) is True
    assert t.update(False) is None and t.update(False) is None
    assert t.update(True) is None                          # blip recovered, no flapping
    assert [t.update(False) for _ in range(3)] == [None, None, False]
    assert t.update(True) is True


def test_host_validation():
    assert is_valid_host("1.1.1.1") and is_valid_host("example.com") and is_valid_host("my-host")
    assert not is_valid_host("") and not is_valid_host("bad host!") and not is_valid_host("a" * 300)


def test_route_print_parsing():
    text = """
  0.0.0.0   0.0.0.0   10.8.0.1   10.8.0.5   5
  0.0.0.0   0.0.0.0   192.168.1.1   192.168.1.50   25
  0.0.0.0   0.0.0.0   On-link   1.2.3.4   9
"""
    assert parse_route_print(text) == ("10.8.0.1", "10.8.0.5")
