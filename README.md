# GNSS Simulation Lab v2.0

GNSS Simulation Lab is a desktop engineering application for configuring GNSS
scenarios with software-defined radios (SDRs) and independently monitoring a
serial GNSS receiver. The active desktop UI is Tkinter-based.

## Features

### Tab 1 — TX Signals, Gain & Map

- Configure target latitude, longitude, altitude, and scenario duration.
- Scan for HackRF and bladeRF devices using their vendor command-line tools;
  device labels include the detected channel and, when available, serial
  number. If no device is found, the UI currently supplies bladeRF placeholder
  entries, which do not indicate that hardware is connected.
- Configure two SDR slots, each with a constellation (GPS, GLONASS, or
  BeiDou), enable state, gain, and auto-gain controls.
- Generate IQ output for the constellations selected by enabled slots and view
  scenario status and telemetry.
- Dry Run is enabled by default. Disabling it can start external SDR
  transmission tools; use that path only for lawful, authorized, shielded
  laboratory testing.

### Tab 2 — ZED-F9P Auto-Decode & Map

- Select a serial port and baud rate, then connect to a receiver that outputs
  NMEA sentences.
- Display decoded fix, position, time, constellation, satellite, and sentence
  information and map the received position.

### Tab 3 — UI & Ephemeris

- Change the dark theme, background texture, and font-size offset.
- Request an ephemeris refresh and see progress in a splash window.

## Requirements

- Python 3.10 or later and a working Tkinter installation.
- Dependencies listed in [requirements.txt](requirements.txt).
- Optional: serial GNSS receiver, supported SDR hardware, and compatible
  vendor command-line tools.
- Network access for online map tiles and ephemeris downloads.

## Install and run

### Windows (PowerShell)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONPATH = "$PWD\src"
.\.venv\Scripts\python.exe -m gnss_lab.main
```

### Linux/macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
bash run.sh
```

The optional [setup_gnss_lab.sh](setup_gnss_lab.sh) is for Linux/macOS shells.
Run it from an activated virtual environment to install Python dependencies
and try to download current broadcast ephemeris data. It first tries the daily
multi-GNSS CDDIS RINEX archive, then a GPS BRDC archive. CDDIS access may
require Earthdata credentials; if both downloads fail, the script reports
that and leaves setup usable without the downloaded file. Run it with
`bash setup_gnss_lab.sh`.

## Ephemeris and IQ data

Ephemeris downloads are stored locally at
`data/ephemeris/latest_brdc.rnx` and are excluded from Git. The setup script
attempts a download during setup; the application does not automatically
download ephemeris at startup. Use **3. UI & Ephemeris → Update Ephemeris
(Splash)** to request a refresh while the application is open.

The controller prepares IQ output for the constellations enabled in the SDR
slots. External simulator programs and suitable navigation data may be used
when available; otherwise the internal fallback writes synthetic IQ samples.
That fallback is not a validated, receiver-ready GNSS navigation simulation.
Generated IQ files and caches are local runtime data and are excluded from Git.

## Documentation

- [System overview and operating flow](docs/SYSTEM_OVERVIEW.md)
- [Software Requirements Specification](docs/SRS.md)
- [Software architecture and file inventory](docs/SOFTWARE_ARCHITECTURE.md)
- [Testing guide](docs/TESTING.md)
- [Latest test execution report](docs/TEST_REPORT.md)
- [Standalone Mermaid architecture diagram](docs/diagrams/software-architecture.mmd)

## Operational safety

The non-Dry-Run path can invoke SDR tools and transmit radio signals. Use it
only with explicit authorization in a properly shielded laboratory, and comply
with local radio regulations and institutional procedures. The application is
not certified for safety-critical or operational navigation use.
