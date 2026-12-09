# System Testing Guide

## Purpose and limits

This guide describes repeatable automated checks and manual acceptance tests
for GNSS Simulation Lab. Automated checks must be safe to run on a developer
workstation: they must not launch SDR transmission, access a physical serial
receiver, or rely on live map/ephemeris services.

Passing the offline suite does not certify receiver-compatible GNSS output or
qualify hardware operation. Record actual results in
[TEST_REPORT.md](TEST_REPORT.md); do not mark a test as passed unless it was
executed and its acceptance criteria were met.

## Environment and prerequisites

- Python 3.10 or later, Tkinter, and the dependencies in `requirements.txt`.
- Run commands from the repository root.
- Use a disposable working directory for tests that generate IQ files.
- Physical SDR testing is restricted to authorized, properly shielded
  laboratory setups and must follow local radio requirements.

Install dependencies into a virtual environment before running the app or
tests:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Automated checks

Run the offline smoke tests:

```text
python -m unittest discover -s tests -v
```

The test suite uses mocked device-tool output and mocked network failure. It
does not enumerate physical SDRs, contact ephemeris servers, open serial ports,
create IQ files, or transmit.

Run syntax checks:

```text
python -m compileall -q src tests
```

On Linux/macOS, also parse the launcher and setup helper without executing
them:

```bash
bash -n run.sh setup_gnss_lab.sh
```

The smoke tests currently cover:

| Area | Automated check | Expected result |
|---|---|---|
| Receiver decoding | Decode a representative GGA sentence | Fix quality, coordinates, altitude, source, and decoded count are updated |
| Signal selection | Toggle the second slot and inspect selected constellations | Only enabled-slot constellations are returned |
| SDR discovery | Feed mocked bladeRF/HackRF CLI output | Device/channel labels and serial suffixes are parsed |
| Discovery fallback | Mock missing vendor tools | Placeholder choices are returned and are not treated as physical detection |
| Ephemeris failure | Mock network errors with no local navigation file | Refresh reports failure instead of success |
| Theme configuration | Check every preset contains the palette keys used by the theme engine | Presets are structurally usable |

## Manual acceptance checks

Execute and record each applicable case on the target operating system. Do not
mark hardware or network cases as passed based only on the offline smoke suite.

| ID | Subsystem | Procedure | Pass criteria |
|---|---|---|---|
| GUI-01 | Startup/navigation | Launch with `python -m gnss_lab.main` in a desktop session | Window opens with simulator, receiver, and UI/ephemeris tabs; no startup error |
| GUI-02 | Appearance | Select each theme, texture, and font-size offset in tab 3 | Selection applies and the window remains usable |
| MAP-01 | Target map | Change valid scenario coordinates and inspect the target marker | Header/marker update; fallback canvas works when tile widget or network is unavailable |
| MAP-02 | Receiver map | With a receiver or controlled NMEA test source, provide valid coordinates | Receiver position and map marker update; lack of map tiles does not stop decoding |
| SDR-01 | Device discovery | With supported hardware connected and vendor tools installed, scan devices | Actual device and channel are listed with serial information when provided; placeholders are not mistaken for connected hardware |
| SDR-02 | Scenario controls | In Dry Run, configure a scenario and inspect status and telemetry | Controller reports the requested state; generated data remains in an isolated test location |
| SDR-03 | Transmission safety | Only in an authorized shielded lab, under the lab's approved procedure | Independent hardware/operator checks confirm the intended device and safe test boundary before any non-Dry-Run operation |
| RX-01 | Serial receiver | Connect a configured receiver and observe NMEA output, then disconnect | Connection/errors are visible; supported data updates telemetry; disconnect is clean |
| EPH-01 | Ephemeris UI refresh | Request refresh with network access or a known local navigation file | Progress and final result are shown; downloaded data is stored under `data/ephemeris/` |
| EPH-02 | Setup helper | In a disposable Linux/macOS environment, run `bash setup_gnss_lab.sh` | Dependency setup completes; a successful download is reported or failure is explicitly warned |
| LEG-01 | Legacy Qt path | Exercise only if the legacy path is intentionally integrated | Record separately; it is not part of the active Tkinter UI and currently has a known missing `MapPanel` reference |

### Safety and data handling

- Do not run a non-Dry-Run scenario as a routine test. It can start radio
  transmission processes.
- Dry Run and IQ generation are not equivalent to a no-side-effect unit test:
  generation may consume substantial disk space. Use an isolated disposable
  location and short approved test duration when validating generation.
- Do not commit generated IQ data, IQ cache, or downloaded ephemeris.
- Treat offline map and ephemeris mocks as failure-path tests, not evidence that
  external services are currently available.

## Reporting results

For each run, record the date/time, commit or source revision, operating
system, Python version, command/procedure, pass/fail/not-run status, and
relevant output. Separate offline automated results from hardware, UI, and
external-service results. If any required manual case is not run, report the
overall system qualification as incomplete.
