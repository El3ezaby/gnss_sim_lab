# Test Execution Report

## Summary

- **Run date:** 2026-12-09
- **Base revision:** `c16705b` (`main`); test files and this report were added
  in the current working tree.
- **Environment:** Windows, Python 3.13.2.
- **Automated smoke tests:** **6 passed, 0 failed**.
- **Python compilation:** **Passed**.
- **Shell syntax checks:** **Passed** using Git for Windows Bash.
- **Overall qualification:** **Incomplete**. The desktop UI, physical serial
  receiver, connected SDR hardware, live map tiles, and live ephemeris download
  were not tested in this run.

The pass result applies only to checks executed below. It is not evidence that
all hardware, UI, or external-service behaviors have passed.

## Executed results

| ID | Check | Result | Evidence |
|---|---|---|---|
| AUTO-01 | `python -m unittest discover -s tests -v` | PASS | Six smoke tests passed: GGA decoding, enabled-slot constellation selection, mocked device-output parsing, missing-tool placeholder behavior, ephemeris network-failure reporting, and theme palette structure. |
| STATIC-01 | `python -m compileall -q src tests` | PASS | Python source and test modules compiled without syntax errors. |
| STATIC-02 | `bash -n run.sh setup_gnss_lab.sh` | PASS | Both shell scripts parsed successfully; neither script was executed by this check. |
| DEP-01 | Imports for declared runtime packages | PASS | `PySide6`, `pyserial`, `PyYAML`, `pynmea2`, NumPy, and Pillow were importable after installing the two initially missing declared dependencies (`pyserial` and `pynmea2`). |

The smoke suite mocks external calls. The ephemeris test deliberately verifies
the unavailable-network failure path, not a successful live download. The
device tests parse mocked CLI output and do not establish that physical
hardware is connected.

## Not run

| ID | Check | Status | Reason |
|---|---|---|---|
| GUI-01 / GUI-02 | Launch and manually exercise all tabs and appearance controls | NOT RUN | No desktop interaction test was performed during this report run. |
| MAP-01 / MAP-02 | Verify target and receiver maps with fallback and online tiles | NOT RUN | Requires GUI interaction; online tile availability was not tested. |
| SDR-01 | Scan actual connected HackRF/bladeRF devices | NOT RUN | Hardware was not attached/qualified for this run. Mock CLI parsing was tested. |
| SDR-02 | Dry Run scenario and generated IQ output | NOT RUN | IQ generation can consume substantial disk space; no isolated output test environment was configured. |
| SDR-03 | Non-Dry-Run SDR operation | NOT RUN | Requires explicitly authorized, shielded laboratory conditions; no transmission was attempted. |
| RX-01 | Connect to a physical serial GNSS receiver | NOT RUN | No receiver/serial port test was performed. |
| EPH-01 | Successful live ephemeris refresh through the UI | NOT RUN | The automated check mocked network failure; no live download was attempted. |
| EPH-02 | Execute setup helper and download ephemeris | NOT RUN | Only shell syntax was checked; the installer and network downloads were not run. |
| LEG-01 | Exercise the legacy PySide receiver path | NOT RUN | It is outside the active UI and has a documented unresolved `MapPanel` reference. |

## Conclusion

All six automated offline smoke tests and both static syntax checks passed.
Full system acceptance is not established until the applicable manual cases in
[TESTING.md](TESTING.md) are executed and recorded, especially GUI behavior,
serial receiver operation, ephemeris success handling, and safe hardware
qualification.
