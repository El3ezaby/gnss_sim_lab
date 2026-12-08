# GNSS Simulation Lab

GNSS Simulation Lab is a desktop application for configuring GNSS scenarios with
SDR devices and monitoring a connected GNSS receiver. The active desktop UI is
Tkinter-based:

- **Tab 1 - TX Signals, Gain & Map:** configure a target location and time, set
  up two SDR slots, and monitor controller telemetry. Dry Run is enabled by
  default.
- **Tab 2 - ZED-F9P Auto-Decode & Map:** connect a serial GNSS receiver, decode
  its NMEA stream, show fix information, and plot the received position.

The receiver tab works independently of the simulator tab. It requires a
receiver that outputs supported NMEA sentences on a serial/USB port; use the
port and baud rate configured on the receiver.

## Documentation

- [System overview and operating flow](docs/SYSTEM_OVERVIEW.md)
- [Software Requirements Specification (SRS)](docs/SRS.md)
- [Software architecture and file inventory](docs/SOFTWARE_ARCHITECTURE.md)
- [Standalone Mermaid architecture diagram](docs/diagrams/software-architecture.mmd)

## Requirements

- Python 3.10 or later.
- The packages listed in [requirements.txt](requirements.txt).
- A working Tk installation (normally included with desktop Python).
- Optional hardware: a supported serial GNSS receiver and, for hardware
  transmission, compatible SDR hardware and its vendor command-line tools.
- Network access is needed for online map tiles. The UI has fallback map
  rendering when optional map libraries are unavailable.

## Install and run on Windows

From the project directory in PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:PYTHONPATH = "$PWD\src"
python -m gnss_lab.main
```

If PowerShell prevents virtual-environment activation, run the interpreter
directly instead:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONPATH = "$PWD\src"
.\.venv\Scripts\python.exe -m gnss_lab.main
```

On Linux/macOS, `bash run.sh` sets `PYTHONPATH` and starts the app. It requires
`python3` and an available Tk installation.

## Receiver tab quick start

1. Connect the receiver to the computer and determine its serial port and NMEA
   baud rate.
2. Open **2. ZED-F9P Auto-Decode & Map**, select the port and baud rate, then
   choose **Connect & Auto-Decode**.
3. When supported NMEA data arrives, inspect fix quality, constellation source,
   satellite counts, coordinates, UTC time, and the latest sentence. A valid
   position updates the live map.
4. Choose **Disconnect** before removing or reconfiguring the receiver.

The serial receiver displays and decodes NMEA sentences. This project does not
configure the receiver or guarantee a GNSS fix; acquisition depends on the
receiver, antenna, sky view, and its own configuration.

## Important implementation notes

- The transmitter controller can start external SDR command-line programs when
  Dry Run is disabled. Radio transmission is not a harmless software-only
  action: use only in a lawful, authorized, properly shielded test setup. Do not
  transmit GNSS-like signals over the air in public or operational environments.
- The checked-in `config/app.yaml` and the `AppController`/PySide receiver
  modules are not the configuration/control path used by the active Tkinter
  window. See the architecture document for these implementation boundaries.
- IQ `.bin` files are generated data and are excluded from Git. The source
  generator is `generate_iq_bins.py`; the SDR controller also has its own IQ
  generation path.
