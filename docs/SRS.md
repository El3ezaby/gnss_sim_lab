# Software Requirements Specification (SRS)

## 1. Introduction

### 1.1 Purpose

This specification describes the current GNSS Simulation Lab desktop
application, its externally visible behavior, constraints, and implementation
boundaries. It is based on the source currently in this repository; it does not
represent unimplemented roadmap features as delivered functionality.

### 1.2 Scope

The system provides:

- A desktop UI for entering a GNSS scenario and configuring two SDR slots.
- A Dry Run mode and controller status/telemetry display.
- An optional hardware-control path that invokes external SDR utilities when
  Dry Run is disabled.
- An independent second tab for monitoring serial GNSS receiver NMEA output,
  displaying decoded fix data, and plotting a valid position.

The system does not configure GNSS receiver settings, guarantee signal/fix
acquisition, provide a validated GNSS simulator by itself, or perform a
certified safety function.

### 1.3 Intended users

- Engineers and researchers operating an authorized GNSS/SDR laboratory.
- Developers evaluating receiver NMEA output and desktop visualization.

Hardware transmission is restricted to lawful, authorized, shielded laboratory
testing. No public or operational over-the-air use is an intended use.

### 1.4 Definitions

| Term | Meaning |
|---|---|
| SDR | Software-defined radio device selected in the scenario tab. |
| NMEA | Text sentence protocol emitted by many GNSS receivers. |
| Talker | NMEA sentence prefix used to identify a source/system, such as GP or GL. |
| Dry Run | Controller mode that avoids launching the external SDR transmit tools. |
| Fix | Position solution reported by the receiver and inferred from its NMEA data. |
| IQ | Interleaved in-phase/quadrature sample data; generated output is not proof of a valid navigation signal. |

## 2. Overall description

### 2.1 Product perspective

The active desktop UI is Tkinter-based. Its two tabs share the
`SdrGnssController` instance created by `MainWindow`:

- **Tab 1:** scenario/SDR controls and status.
- **Tab 2:** serial receiver connection, NMEA decoding, receiver telemetry, and
  map display.

The source tree also contains an older PySide6 application path
(`AppController`, `SerialReceiver`, `NmeaParser`, and `ReceiverTab`). That path
is not connected to the active tabs and is not considered part of the working
user interface for these requirements.

### 2.2 Operating environment

- Python 3.10 or newer.
- Desktop OS with a working Tkinter installation.
- Python dependencies in `requirements.txt`.
- Optional serial GNSS receiver and compatible serial interface.
- Optional SDR devices and vendor command-line tools for hardware operations.
- Internet access for online map tiles.

### 2.3 User characteristics

Users are expected to understand serial ports/baud rates and, if using SDR
hardware, relevant radio regulations and safe laboratory practices.

### 2.4 Constraints and assumptions

- The receiver tab expects NMEA ASCII sentences on a serial port.
- Receiver baud rate and sentence output are controlled externally.
- Serial and SDR hardware support depends on device drivers and external tools.
- Map tile data is provided by external services and may be unavailable.
- Configuration defaults in `config/app.yaml` are not currently loaded by the
  active application.
- IQ outputs are generated at runtime; they are not source-of-truth test
  fixtures.

## 3. Functional requirements

### 3.1 Application startup and navigation

| ID | Requirement |
|---|---|
| FR-001 | The system shall launch a desktop window with a scenario/SDR tab and a GNSS receiver tab. |
| FR-002 | The system shall label the receiver tab as a receiver-monitoring workflow and keep it usable independently from scenario generation. |
| FR-003 | The system shall provide status text for scenario and receiver operations. |

### 3.2 Scenario and SDR controls

| ID | Requirement |
|---|---|
| FR-010 | The system shall allow entry of target latitude, longitude, altitude, and simulation time. |
| FR-011 | The system shall provide a control to copy the computer's current UTC time into the scenario. |
| FR-012 | The system shall provide two configurable SDR slots with device, constellation, enable, gain, auto-gain, and serial-number fields. |
| FR-013 | The system shall allow the user to request connect, start, and stop operations. |
| FR-014 | Dry Run shall be enabled by default in the UI. |
| FR-015 | In Dry Run, the controller shall avoid launching external SDR transmit commands. |
| FR-016 | When non-Dry-Run operation is selected, the controller may invoke installed external SDR utilities; missing required tools detected during connection shall be reported in controller status. |
| FR-017 | The system shall display scenario location, connection/transmission status, and slot telemetry reported by the controller. |
| FR-018 | The system shall update the target map marker when the entered location changes. |

### 3.3 GNSS receiver tab (second tab)

| ID | Requirement |
|---|---|
| FR-020 | The receiver tab shall allow selection or entry of a serial port and baud rate. |
| FR-021 | The receiver tab shall provide a port-refresh action and connect/disconnect controls. |
| FR-022 | After connection, the system shall read serial data asynchronously so the UI remains responsive during normal receiver I/O. |
| FR-023 | The system shall decode supported GGA, GLL, RMC, and GSV NMEA sentence types from receiver output. |
| FR-024 | The system shall display connection status, fix quality, recognized constellation source, satellite count, position, UTC time, decoded sentence count, and latest NMEA sentence when present. |
| FR-025 | The system shall update the map marker when the decoder reports latitude and longitude. |
| FR-026 | The system shall map recognized talker identifiers to GPS, GLONASS, BeiDou, or Galileo labels where implemented. |
| FR-027 | The system shall display the receiver connection state and the fix-quality state supplied by the decoder. |
| FR-028 | The system shall report serial connection/read errors through the receiver status state. |

### 3.4 Mapping

| ID | Requirement |
|---|---|
| FR-030 | The system shall visualize the configured target location in the scenario tab. |
| FR-031 | The system shall visualize the latest available receiver location in the receiver tab. |
| FR-032 | The system should use an installed map widget where available and provide a fallback visualization when the optional widget is unavailable. |
| FR-033 | The system shall tolerate unavailable online map tiles without blocking serial decoding or scenario control. |

## 4. External interface requirements

### 4.1 User interface

The active interface is a Tkinter window with two tabs. The scenario tab presents
scenario inputs, SDR slot configuration, controls, telemetry, and target map.
The receiver tab presents serial controls, decoded receiver status, latest NMEA,
and live position map.

### 4.2 Hardware interfaces

- **Receiver:** serial/USB interface readable by PySerial; the receiver must
  output NMEA ASCII data at the selected baud rate.
- **SDR:** optional vendor-supported hardware and command-line utilities.
  Actual operation is outside the software-only Dry Run boundary.

### 4.3 Software interfaces

- Python dependencies listed in `requirements.txt`.
- Optional map package(s) and tile provider services.
- Optional external SDR command-line programs and navigation/simulator data.

## 5. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-001 | The receiver serial read loop shall run outside Tkinter's UI event loop. |
| NFR-002 | The UI shall schedule background receiver updates onto the Tkinter event loop. |
| NFR-003 | The application shall be usable without SDR hardware in its default Dry Run mode. |
| NFR-004 | Loss of map-tile network access shall not stop receiver sentence decoding. |
| NFR-005 | Serial disconnection and connection failures shall be communicated visibly. |
| NFR-006 | Hardware transmission shall never be implied by Dry Run status; the UI and documentation shall identify Dry Run as the default simulation boundary. |
| NFR-007 | Documentation shall distinguish mock/fallback IQ generation from validated receiver-compatible GNSS simulation. |
| NFR-008 | Runtime-generated IQ binaries, Python bytecode, and local environments shall not be included in source-control commits. |

## 6. Safety, security, and operational constraints

This application contains code paths that can launch SDR transmit processes.
Only operate these paths with explicit authorization and in a controlled,
properly shielded environment. The project is not certified for safety-critical
or operational navigation use. Users must comply with local radio laws and
institutional procedures.

The receiver monitor should be treated as a display/diagnostic tool. Its parsed
NMEA output is not independently authenticated and should not be used as the
sole input to a safety-critical decision.

## 7. Acceptance criteria

1. The application opens with two tabs and the receiver workflow is the second
   tab.
2. A user can select a receiver port/baud and request a serial connection.
3. Supported NMEA GGA/GLL/RMC/GSV data updates receiver labels and, when valid
   coordinates exist, the receiver map marker.
4. Serial connection errors and disconnect state are represented in the UI.
5. Scenario location/time and SDR slot fields can be edited; Dry Run starts
   enabled.
6. Documentation identifies external dependencies, current architectural
   limitations, and the hardware-transmission safety boundary.

## 8. Known gaps

- No automated tests are currently included.
- Receiver NMEA parsing is implemented directly in `SdrGnssController` for the
  active UI. The older `NmeaParser`/`SerialReceiver` path is separate.
- The PySide6 receiver tab is not integrated and references an unavailable
  `MapPanel` symbol.
- The active map and tile fallback behavior depends on optional packages and
  external network services.
- Receiver position/fix state is not fully reset on every no-fix or disconnect
  transition, so the display may retain the last decoded coordinates.
- The active controller's fallback IQ generation is not a validated GNSS
  simulator. Hardware operation requires independent verification and
  authorization.
