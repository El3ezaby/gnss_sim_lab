# Software Architecture

## 1. Architecture summary

The working UI is a single-process Tkinter application. `MainWindow` creates
the two tabs and a shared `SdrGnssController`. The controller owns SDR/scenario
state and the second-tab receiver's serial reader/NMEA decoder. Background
receiver reads call back to the receiver tab, which schedules widget updates on
Tkinter's event loop.

An older PySide6 path also exists (`AppController`, `SerialReceiver`,
`NmeaParser`, and `ReceiverTab`); it is not wired into the visible Tkinter tabs.
It should be treated as legacy code, not as the active architecture.

## 2. Mermaid architecture

The standalone diagram source is
[software-architecture.mmd](diagrams/software-architecture.mmd).

```mermaid
flowchart TD
    User[User]
    Entry[main.py]
    Window[MainWindow<br/>Tkinter]
    SimTab[SimulatorTab<br/>Tab 1]
    RxTab[ReceiverF9pTab<br/>Tab 2: GNSS receiver]
    Map[LiveMapWidget]
    Controller[SdrGnssController]
    Serial[PySerial receiver port]
    Decoder[NMEA decoder<br/>GGA / GLL / RMC / GSV]
    SDRTools[Optional SDR CLI tools]
    IQ[Runtime IQ generation]
    Tiles[Online map tile services]
    subgraph Legacy[Legacy PySide path - unwired]
        LegacyTab[ReceiverTab]
        LegacyApp[AppController]
        LegacySerial[SerialReceiver]
        LegacyParser[NmeaParser]
        LegacyMock[MockSimulator]
        LegacyTab --> LegacyApp
        LegacyApp --> LegacySerial
        LegacyApp --> LegacyMock
        LegacySerial --> LegacyParser
    end

    User --> Window
    Entry --> Window
    Window --> SimTab
    Window --> RxTab
    SimTab <--> Controller
    RxTab <--> Controller
    RxTab --> Map
    Map -. optional network tiles .-> Tiles
    Controller --> Serial
    Serial --> Decoder
    Decoder --> Controller
    Controller -. non-Dry-Run only .-> SDRTools
    Controller --> IQ
```

## 3. Module responsibilities

| Module | Responsibility | Active UI? |
|---|---|---|
| `gnss_lab.gui` | Desktop UI components. Contains both the active Tkinter application and an older PySide6 receiver screen. | Yes, Tkinter files only |
| `gnss_lab.hardware` | Hardware-facing controllers. `SdrGnssController` handles active scenario/SDR and ZED-F9P receiver workflows; `SerialReceiver` is for the older PySide path. | Partly |
| `gnss_lab.domain` | Shared enums and simple GNSS scenario/position data models used by the older application path. | Not used by active Tkinter UI |
| `gnss_lab.gnss` | Checksum validation and NMEA parsing for the older receiver pipeline. | No |
| `gnss_lab.simulator` | Mock simulator state machine. | No |
| `gnss_lab.services` | Local/UTC time helper. | No |

## 4. Runtime flows

### 4.1 Startup and UI

`src/gnss_lab/main.py` configures logging and imports `MainWindow`. The window
builds the Tkinter notebook and creates one `SdrGnssController`. The first tab
uses that controller for scenario/slot controls; the second tab registers its
callback for receiver state.

The entry point currently also constructs a PySide6 `QApplication` and an
`AppController`, then invokes the Tkinter window's `show()` before entering the
Qt event loop. The visible tabs do not use that `AppController`. This mixed
event-loop setup is a known integration defect and should be simplified in a
future runtime cleanup.

### 4.2 Receiver data path (second tab)

1. `ReceiverF9pTab` calls `SdrGnssController.connect_zed_f9p(port, baudrate)`.
2. The controller opens a PySerial connection and starts a daemon reader
   thread.
3. The reader decodes incoming lines as ASCII and passes `$`-prefixed sentences
   to `decode_nmea_sentence`.
4. The decoder updates `Zedf9pFixState` based on talker and sentence type.
5. `_emit_f9p` calls the UI callback. `ReceiverF9pTab` uses `after()` to apply
   the state on the Tkinter event loop.
6. Position updates reach `LiveMapWidget.set_position`.

The active decoder is a lightweight field parser and does not use `pynmea2` or
the separate `NmeaParser` module.

### 4.3 Scenario/SDR data path (first tab)

1. `SimulatorTab` reads user-entered coordinates, time, and slot settings.
2. It calls `SdrGnssController.set_location_and_time` and
   `configure_slot`.
3. Connect/start/stop actions update controller status and telemetry.
4. Starting a scenario prepares IQ data. External simulator programs are used
   only when their binaries/data are discoverable; internal generation is a
   fallback.
5. When Dry Run is disabled, the controller may launch vendor SDR tools.
   Telemetry is emitted on a background loop and applied by the tab.

This code path is capable of radio transmission. It must only be used in an
authorized, shielded laboratory environment.

## 5. File-by-file inventory

### Repository root

| File | Purpose |
|---|---|
| `.gitignore` | Excludes Python caches/environments and generated IQ outputs from version control. |
| `README.md` | Project summary, setup, receiver quick start, and links to documentation. |
| `requirements.txt` | Python dependency declarations. |
| `run.sh` | Linux/macOS launcher; sets `PYTHONPATH` to `src` and starts the Python module. |
| `generate_iq_bins.py` | Standalone NumPy-based IQ file generator. It is not invoked by the active controller. |
| `gps_l1.bin` | Present locally as a generated IQ binary; intentionally not tracked. |
| `sec_l1.bin` | Present locally as a generated IQ binary; intentionally not tracked. |

### Configuration

| File | Purpose |
|---|---|
| `config/app.yaml` | Stores application, serial, map, and default-coordinate values. The active startup path does not currently load it. |

### Python package root

| File | Purpose |
|---|---|
| `src/gnss_lab/__init__.py` | Declares the package and its version string. |
| `src/gnss_lab/main.py` | Application entry point; logging, Qt application/controller construction, Tkinter window creation, and event-loop start. The mixed Qt/Tk loop is a known integration defect. |
| `src/gnss_lab/app_controller.py` | Older PySide6 controller coordinating `MockSimulator` and `SerialReceiver`; not connected to the active Tkinter tabs. |

### Domain, parser, service, and simulator packages

| File | Purpose |
|---|---|
| `src/gnss_lab/domain/__init__.py` | Domain package marker. |
| `src/gnss_lab/domain/enums.py` | Enum values for device state, backends, fix quality, constellations, and simulator status. |
| `src/gnss_lab/domain/models.py` | Dataclasses for scenario inputs and parsed GNSS position state. |
| `src/gnss_lab/gnss/__init__.py` | GNSS package marker. |
| `src/gnss_lab/gnss/nmea_parser.py` | Checksum-validating `pynmea2` parser for GGA/RMC/GSA/GSV; used by the older receiver pipeline, not the active ZED-F9P tab. |
| `src/gnss_lab/services/__init__.py` | Services package marker. |
| `src/gnss_lab/services/time_service.py` | Helper for local time, UTC time, and display formatting; not used by the active tab/controller path. |
| `src/gnss_lab/simulator/__init__.py` | Simulator package marker. |
| `src/gnss_lab/simulator/mock_simulator.py` | Simple connect/start/stop mock scenario state machine; used by the older `AppController`, not the active SDR controller. |

### Hardware package

| File | Purpose |
|---|---|
| `src/gnss_lab/hardware/__init__.py` | Hardware package marker. |
| `src/gnss_lab/hardware/sdr_gnss_controller.py` | Active controller for scenario coordinates/time, two SDR slot states, IQ generation, optional external SDR command execution, telemetry, serial receiver connection, and basic NMEA decoding for the second tab. |
| `src/gnss_lab/hardware/serial_receiver.py` | Older serial/mock NMEA receiver, thread reader, and mock-sentence generator used by `AppController`. |

### GUI package

| File | Purpose |
|---|---|
| `src/gnss_lab/gui/__init__.py` | GUI package marker. |
| `src/gnss_lab/gui/main_window.py` | Active Tkinter top-level window; assembles `SimulatorTab` and `ReceiverF9pTab` as tabs and shares an `SdrGnssController`. |
| `src/gnss_lab/gui/simulator_tab.py` | Active first tab: coordinate/time inputs, SDR slot setup, dry-run/connect/start/stop controls, telemetry labels, and target map. |
| `src/gnss_lab/gui/map_widget.py` | Active map and receiver UI: `LiveMapWidget` and second-tab `ReceiverF9pTab`; includes optional tile/map rendering and serial receiver status display. |
| `src/gnss_lab/gui/receiver_tab.py` | Older PySide6 receiver UI backed by `AppController`; currently not imported by the active window and imports `MapPanel`, which is not defined in `map_widget.py`. |
| `src/gnss_lab/gui/styles.py` | PySide6 dark-theme stylesheet string; not applied by the active Tkinter window. |

### Assets

| Path | Purpose |
|---|---|
| `assets/logos/app_logo.png` | Application logo used by the active window icon/header. |
| `assets/logos/customer_logo.png` | Customer/organization logo displayed by the active window when present. |
| `assets/logos/agency_logo.png` | Agency logo displayed by the active window when present. |
| `assets/logos/app_logo.svg` | Vector application logo asset; not loaded by the active Tkinter window. |
| `assets/logos/app_logo_128.png` | Alternate-size application logo; not loaded by the active Tkinter window. |
| `assets/logos/app_logo_256.png` | Alternate-size application logo; not loaded by the active Tkinter window. |
| `assets/logos/logo.jpeg` | Additional logo artwork; not loaded by the active Tkinter window. |
| `assets/logos/logo.png` | Additional logo artwork; not loaded by the active Tkinter window. |
| `assets/tiles/tile.jpeg` | Map tile image asset; the current map widgets fetch map tiles from configured network providers rather than loading this file. |

## 6. External dependencies and integration caveats

- `PySide6` is used by the older `AppController` and `ReceiverTab` path and is
  also imported in the current entry point. The visible window and tabs are
  Tkinter.
- `pyserial` is needed for actual serial port access. The active second tab
  uses the controller's direct line parser.
- `pynmea2` is used only by the older `NmeaParser`.
- NumPy is used for IQ generation. Pillow and optional `tkintermapview` support
  richer map rendering.
- Hardware paths may call external SDR CLI tools. Availability and compatibility
  are not guaranteed by the Python package install.
- The source contains no automated tests.
