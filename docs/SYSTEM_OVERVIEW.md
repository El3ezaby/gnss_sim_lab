# GNSS Simulation Lab — System Overview

## Purpose

GNSS Simulation Lab provides three related desktop workflows:

1. Configure a GNSS scenario and up to two SDR slots, then view status and
   telemetry.
2. Independently connect to a GNSS receiver and monitor its reported NMEA
   navigation data.
3. Configure the UI appearance and request a broadcast ephemeris refresh.

The visible application uses Tkinter. Older PySide6 modules remain in the
repository but are not wired into the visible tabs.

## Main window and tabs

### Tab 1 — TX Signals, Gain & Map

Implemented by `SimulatorTab` and backed by `SdrGnssController`.

- Enter target latitude, longitude, altitude, and scenario duration.
- Configure two slots. Each slot selects a device/channel and GPS, GLONASS, or
  BeiDou signal, and has enable, gain, and auto-gain controls.
- Scan for HackRF and bladeRF devices using `hackrf_info` and `bladeRF-cli`.
  Device labels can include serial numbers and channel information. If neither
  scanner finds a device, the current controller still offers bladeRF
  placeholder choices; selecting one does not mean hardware is connected.
- Review the target map, per-slot status, and telemetry.
- Dry Run is enabled by default. Disabling it can invoke external SDR
  transmission tools; use only in an authorized, shielded laboratory.

The controller prepares IQ output for the constellations selected by enabled
slots. External simulator programs and compatible navigation data may be used
when available. The internal synthetic-IQ fallback is not a validated,
receiver-ready GNSS navigation simulation.

### Tab 2 — ZED-F9P Auto-Decode & Map

Implemented by `ReceiverF9pTab` and `LiveMapWidget` in
`src/gnss_lab/gui/map_widget.py`.

1. Select the receiver's serial/USB port and baud rate (default 115200).
2. Connect; a background reader consumes ASCII serial lines.
3. Supported GGA, GLL, RMC, and GSV NMEA sentences update position, fix,
   UTC-time, talker/constellation, and satellite-count fields.
4. The tab schedules display updates on Tkinter's event loop and maps a valid
   decoded position.

The UI reports receiver-provided NMEA data. It does not configure the receiver,
independently verify its solution, or guarantee a fix. Map tiles require network
access; a canvas fallback is available.

### Tab 3 — UI & Ephemeris

Implemented by `AppearanceTab` in `src/gnss_lab/gui/main_window.py`, using
`src/gnss_lab/gui/theme.py` for styling and
`src/gnss_lab/gui/splash_screen.py` for update progress.

- Select one of the built-in dark themes.
- Choose Grid, Dots, Diagonal, or no background texture.
- Adjust the font-size offset.
- Request a broadcast ephemeris refresh. The update runs in a worker thread
  and reports progress/result in the splash window and tab status.

The refresh is user-triggered; the application does not automatically download
ephemeris on startup.

## Ephemeris setup and IQ generation

`setup_gnss_lab.sh` is a Linux/macOS setup helper. It installs the packages in
`requirements.txt` into the active Python environment and attempts to fetch
the current daily multi-GNSS RINEX archive from CDDIS. If unavailable, it tries
a GPS BRDC archive. CDDIS may require Earthdata authentication. Download
failure is reported as a warning; the script can finish without ephemeris.

The UI refresh uses `SdrGnssController.update_ephemeris` and stores a successful
download at `data/ephemeris/latest_brdc.rnx`. Setup and refresh are separate
from application startup. The controller checks local navigation-file
candidates when preparing IQ; an external simulator can use compatible
ephemeris data. Generated IQ files and caches are runtime data and excluded
from Git.

## Runtime flow

`run.sh` is the Linux/macOS launcher; it sets `PYTHONPATH` and runs
`gnss_lab.main`. On Windows, set `PYTHONPATH` to `src` and run
`python -m gnss_lab.main`. The entry point constructs a PySide6 application
and controller, then opens the Tkinter `MainWindow`; this mixed event-loop
setup remains a known integration defect.

The simulator tab updates scenario and slot state in the shared controller and
requests connect, generation, start, or stop actions. The receiver tab connects
or disconnects a serial reader; its worker thread sends decoded state back for
UI-thread updates. The appearance tab applies theme settings and starts the
ephemeris refresh when requested.

## Project boundaries and caveats

- `AppController`, `SerialReceiver`, `NmeaParser`, `ReceiverTab`, and the
  PySide6 style sheet form a separate, older application path. They are not
  wired into the visible Tkinter tabs. `receiver_tab.py` imports a `MapPanel`
  symbol that is not defined in the current `map_widget.py`.
- `config/app.yaml` and `TimeService` are present but are not consumed by the
  active Tkinter startup path.
- `generate_iq_bins.py` is a standalone utility; the active SDR controller has
  its own IQ generation path.
- The project currently has no automated test suite.
- Generated IQ files, IQ cache, and downloaded ephemeris are local runtime data
  and are intentionally excluded from source control.
- Hardware transmission can cause interference. Only authorized, shielded
  laboratory testing is appropriate; the software is not certified for
  operational navigation or safety-critical use.
