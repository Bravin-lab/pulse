# PULSE — Network Observatory

A lightweight native Windows desktop application (Python 3.11+, PySide6) for observing your computer's
network activity in real time: bandwidth, connections and their owning processes, latency, packet loss,
interfaces, history, alerts and statistical observations. No browser, Electron, cloud service or
administrator rights required. **Nothing is ever sent anywhere** — all data stays in a local SQLite file
unless you export it.

## Run from source (Windows 10/11, 64-bit)

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py            # add --minimized to start in the tray
```

## Build an .exe

```powershell
python build_exe.py       # -> dist\PULSE\PULSE.exe  (PyInstaller, one-folder, windowed)
```

## Tests

```powershell
python -m pytest
```

## Pages

| Page | What it does |
|---|---|
| Overview | Connectivity, active adapter/IP/gateway/DNS, live speeds, session totals, peaks, health, observations |
| Bandwidth | Live graph (30 s–1 h), pause/resume graph without stopping collection, per-interface view, peak/average/total/ratio |
| Connections | `psutil.net_connections` table: filter TCP/UDP/state/process/remote, search, sort, inspector with process details |
| Latency | Gateway, public endpoint and custom host; avg/min/max/jitter/loss, graph, interruption log, ICMP-blocked feedback |
| Interfaces | Ethernet/Wi-Fi/virtual/loopback details and counters; choose the monitored adapter; disconnect banner |
| History | SQLite-backed charts, daily/weekly/monthly usage, peak analysis, uptime estimate, CSV export |
| Alerts | Configurable rules, alert history, and "observations requiring investigation" |
| Settings | Theme, startup, tray, intervals, retention, thresholds, database/export locations, clear/reset |

## Design notes

* **Threading** – every monitor (`core/*_monitor.py`) is a `PollingWorker` on its own `QThread`; results reach the
  GUI only through Qt signals. Disk writes go through a single background writer thread, and samples are
  aggregated in memory (10 s buckets for bandwidth, 30 s for latency) so the UI frame rate never touches the disk.
* **Rendering** – graphs are custom `QPainter` widgets (`widgets/bandwidth_graph.py`); the repaint timer only
  runs while a live graph is visible and not paused. No Qt Charts.
* **Units** – speeds use 1 KB = 1024 B (B/s, KB/s, MB/s, GB/s).
* **"ALL" interface figure** – sums physical adapters and excludes loopback and virtual adapters (Hyper-V, WSL, VPN)
  to avoid double counting the same bytes. Pick a specific adapter to see any of them individually.
* **Latency** – ICMP through the Windows `IcmpSendEcho` API (no raw sockets, no admin). If a host ignores ping,
  PULSE falls back to a TCP connect and says so. Probe rounds are limited to one packet per target every ≥ 2 s.
  Connectivity is declared lost after 3 consecutive failed rounds (public endpoint, with an 8.8.8.8 fallback to avoid false outages).
* **Uptime** – an *estimate* from recorded connectivity events, counting only time PULSE was running.
* **Observations** – z-score comparison against a rolling baseline (configurable window and sensitivity). They are
  worded as things worth a look, never as confirmed attacks.
* **Unavailable data** is shown as `—` / "Unavailable"; PULSE never fabricates a measurement.
* **Permissions** – standard user is enough. Without elevation some system connections show "Access denied" for the
  process name; the app explains this in the UI.
* **Safety** – PULSE never terminates processes, blocks traffic or changes firewall rules.
* **Exit** – *Exit* in the tray menu (or closing the window unless "keep running in tray" is on) stops all worker
  threads, flushes the database and removes the tray icon.

## Data locations

* Windows: `%LOCALAPPDATA%\PULSE\` (`settings.json`, `pulse.db`)
* Portable mode: create an empty `portable.flag` beside `main.py`/`PULSE.exe` to keep data in `data\`
* Exports default to `Documents\PULSE Exports`

## Layout

See `core/` (monitors, engines, `context.py` wiring), `interface/` (pages, window, tray), `widgets/`, `storage/`, `utils/`, `tests/`.
