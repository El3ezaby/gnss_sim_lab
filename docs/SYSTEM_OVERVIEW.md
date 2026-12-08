# GNSS Simulation Lab - System Overview

## Purpose

GNSS Simulation Lab is a desktop engineering tool with two distinct workflows:

1. Configure and monitor a GNSS scenario using one or two SDR slots.
2. Independently connect to a GNSS receiver and monitor its reported NMEA
   navigation data.

The current application window is implemented with Tkinter. It is not a
single integrated Qt application: there are older PySide6 modules in the
repository, but the visible tabs use the Tkinter implementation.

## Main window and tabs

### Tab 1 - TX Signals, Gain & Map

Implemented by `SimulatorTab` and backed by `SdrGnssController`.

- Enter latitude, longitude, altitude, and scenario UTC time (or set the time
  from the computer clock).
- Configure two SDR slots. Each slot has a device selection, constellation,
  enable switch, serial number, gain, and optional auto-gain control.
- View the configured target on a map and monitor status and calculated
  telemetry.
- **Dry Run starts enabled.** In this mode the controller exercises scenario
  preparation and status/telemetry logic without starting the external
  transmitter processes.
- With Dry Run disabled, the controller can call external SDR utilities and
  start their transmit workflows. This is a hardware-impacting operation and
  must only be used in a lawful, authorized, shielded test environment.

The slot controls currently expose GPS, GLONASS, and BeiDou. The controller
uses fixed frequency/sample-rate metadata and may invoke external GNSS
simulation programs if installed. If those programs or their navigation data
are unavailable, the controller has an internal fallback IQ generator; this
does not make the resulting data a validated, receiver-ready navigation
simulation.

### Tab 2 - ZED-F9P Auto-Decode & Map

Implemented by `ReceiverF9pTab` and `LiveMapWidget` in
`src/gnss_lab/gui/map_widget.py`. This is the GNSS receiver monitoring tab.

1. Select the receiver's serial/USB port and baud rate (default 115200).
2. Connect. A background reader consumes ASCII serial lines.
3. NMEA GGA, GLL, RMC, and GSV sentences are decoded into position, fix,
   UTC-time, talker/constellation, and satellite-count fields.
4. The controller publishes updated state through a callback. The tab schedules
   UI updates on Tkinter's event loop.
5. A valid decoded position updates the live map marker and receiver status.

Talker identifiers are mapped to GPS, GLONASS, BeiDou, and Galileo where
recognized. The UI reports NMEA-derived state; it does not configure the
receiver, verify the receiver's solution independently, or promise that a fix
will be acquired. A receiver must output supported NMEA sentences on the
selected port.

The map uses `tkintermapview` when installed. The widget also contains a
canvas/tile fallback; online tiles require network access. Map providers and
availability are external dependencies.

## Runtime flow

The `run.sh` script (Linux/macOS) sets `PYTHONPATH` and invokes
`gnss_lab.main`. On Windows, set `PYTHONPATH` to `src` and run the same Python
module command as in the README. The entry-point module creates the main window;
the visible application uses Tkinter widgets and the SDR controller.

Tab 1 events update the controller's scenario/slot state and request
connection, generation, start, or stop actions. Controller telemetry is
scheduled back onto the Tkinter UI.

Tab 2 events connect/disconnect a serial reader. Its worker thread sends
decoded receiver state to the tab, which uses `after()` to update the display
from the UI thread.

## Project boundaries and caveats

- `AppController`, `SerialReceiver`, `NmeaParser`, `ReceiverTab`, and the
  PySide6 style sheet form a separate, older application path. They are not
  wired into the visible Tkinter tabs. `receiver_tab.py` also imports a
  `MapPanel` symbol that is not defined in the current `map_widget.py`, so this
  alternate UI path is not a usable substitute without integration work.
- `config/app.yaml` and `TimeService` are present but are not consumed by the
  active Tkinter startup path.
- `generate_iq_bins.py` is a standalone utility; the active SDR controller
  contains a separate generation path and does not call this script.
- The project includes no automated test suite.
- Generated IQ files are large, machine-specific outputs and are intentionally
  excluded from version control.
- Hardware transmission can cause interference. Only authorized, shielded
  laboratory testing is appropriate; this document does not provide operational
  transmission instructions.
