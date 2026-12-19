from core.connection_monitor import ConnectionInfo, ProcessResolver, filter_connections, summarize


def mk(proto="TCP", raw="ESTABLISHED", raddr="1.2.3.4", pid=10, proc="chrome.exe", lport=5000):
    return ConnectionInfo(proto, "IPv4", "10.0.0.2", lport, raddr, 443 if raddr else None, raw.title(), raw,
                          pid, proc, "ok")


DATA = [mk(), mk(raw="LISTEN", raddr="", pid=4, proc="System"), mk("UDP", "NONE", "", 20, "dns.exe"),
        mk(raw="TIME_WAIT", raddr="8.8.8.8", proc="firefox.exe", pid=30)]


def test_protocol_and_state_filters():
    assert len(filter_connections(DATA, protocol="UDP")) == 1
    assert len(filter_connections(DATA, state="listening")) == 1
    assert len(filter_connections(DATA, state="time_wait")) == 1


def test_text_filters_and_search():
    assert [c.pid for c in filter_connections(DATA, process="fire")] == [30]
    assert [c.pid for c in filter_connections(DATA, remote="8.8")] == [30]
    assert len(filter_connections(DATA, search="dns")) == 1
    assert len(filter_connections(DATA, search="  ")) == 4


def test_summary_counts():
    s = summarize(DATA)
    assert s["total"] == 4 and s["tcp"] == 3 and s["udp"] == 1 and s["listening"] == 1


def test_resolver_handles_missing_and_dead_pids():
    r = ProcessResolver()
    assert r.resolve(None)[1] == "unavailable"
    assert r.resolve(2 ** 30)[1] in ("exited", "unavailable", "denied")      # never raises
