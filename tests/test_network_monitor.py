from core.network_monitor import AGGREGATE, BandwidthCalculator, RateHistory, choose_aggregate


def test_first_update_has_no_rate():
    calc = BandwidthCalculator()
    assert calc.update(100.0, {"Ethernet": (0, 0)}) is None


def test_rates_and_aggregate():
    calc = BandwidthCalculator()
    calc.update(0.0, {"Ethernet": (1000, 500), "Wi-Fi": (0, 0)})
    s = calc.update(2.0, {"Ethernet": (5000, 1500), "Wi-Fi": (200, 100)})
    assert s.get("Ethernet").down == 2000 and s.get("Ethernet").up == 500
    assert s.get(AGGREGATE).down == (4000 + 200) / 2
    assert s.get(AGGREGATE).rx_delta == 4200


def test_counter_reset_is_ignored_not_negative():
    calc = BandwidthCalculator()
    calc.update(0.0, {"Ethernet": (10_000, 10_000)})
    s = calc.update(1.0, {"Ethernet": (50, 20)})
    assert s.get("Ethernet").down == 0 and s.get("Ethernet").up == 0


def test_long_gap_after_sleep_is_skipped():
    calc = BandwidthCalculator(max_gap=10)
    calc.update(0.0, {"E": (0, 0)})
    assert calc.update(500.0, {"E": (10 ** 9, 0)}) is None
    assert calc.update(501.0, {"E": (10 ** 9 + 100, 0)}).get("E").down == 100


def test_aggregate_excludes_loopback_and_virtual():
    names = ["Ethernet", "Loopback Pseudo-Interface 1", "vEthernet (WSL)", "Wi-Fi"]
    assert choose_aggregate(names) == {"Ethernet", "Wi-Fi"}
    assert choose_aggregate(["vEthernet (WSL)", "lo"]) == {"vEthernet (WSL)"}


def test_history_stats():
    from core.network_monitor import IfaceRate
    h = RateHistory(60, 1.0)
    for i in range(5):
        h.add(float(i + 1), 1.0, IfaceRate(100 * (i + 1), 10, 100 * (i + 1), 10, 0, 0))
    assert h.total_rx == 1500 and h.peak_down == 500
    ws = h.window_stats(2.5)
    assert ws["peak_down"] == 500 and ws["avg_down"] == 400
