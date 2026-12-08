"""Simplified application controller."""

from __future__ import annotations

import logging
from typing import List, Optional

from PySide6.QtCore import QObject, Signal

from gnss_lab.domain.enums import SimulatorStatus
from gnss_lab.domain.models import GnssPosition, GnssScenario
from gnss_lab.hardware.serial_receiver import SerialReceiver
from gnss_lab.simulator.mock_simulator import MockSimulator

logger = logging.getLogger(__name__)


class AppController(QObject):
    simulator_status = Signal(str)
    scenario_updated = Signal(object)  # GnssScenario
    gnss_position = Signal(object)  # GnssPosition
    nmea_line = Signal(str)
    status_message = Signal(str)

    def __init__(self):
        super().__init__()
        self.simulator = MockSimulator()
        self.receiver = SerialReceiver()
        self._scenario: Optional[GnssScenario] = None

        self.receiver.set_callbacks(
            on_position=self._emit_position,
            on_line=self._emit_nmea,
        )

    # ── Simulator ─────────────────────────────────────────────
    def connect_simulator(self, backend: str) -> bool:
        # Backend is recorded for display; all backends use the mock
        # authorized-simulator abstraction in this compact edition.
        ok = self.simulator.connect()
        if ok:
            self.simulator_status.emit(SimulatorStatus.CONNECTED.value)
            self.status_message.emit(f"Simulator connected ({backend})")
        return ok

    def start_scenario(self, scenario: GnssScenario) -> bool:
        ok = self.simulator.start(scenario)
        if ok:
            self._scenario = scenario
            self.scenario_updated.emit(scenario)
            self.simulator_status.emit(SimulatorStatus.RUNNING.value)
            self.status_message.emit(
                f"Generating at {scenario.latitude:.5f}, {scenario.longitude:.5f}"
            )
            # Keep mock receiver in sync if it is running
            self.receiver.update_mock_scenario(scenario)
        return ok

    def stop_scenario(self) -> None:
        self.simulator.stop()
        self.simulator_status.emit(SimulatorStatus.STOPPED.value)
        self.status_message.emit("Scenario stopped")

    def get_scenario(self) -> Optional[GnssScenario]:
        return self._scenario

    # ── Receiver ──────────────────────────────────────────────
    def list_serial_ports(self) -> List[str]:
        return self.receiver.list_ports()

    def connect_receiver(self, port: str, baud: int) -> bool:
        return self.receiver.connect_serial(port, baud)

    def connect_receiver_mock(self) -> bool:
        return self.receiver.connect_mock(self._scenario)

    def disconnect_receiver(self) -> None:
        self.receiver.disconnect()
        self.status_message.emit("Receiver disconnected")

    def _emit_position(self, pos: GnssPosition) -> None:
        self.gnss_position.emit(pos)

    def _emit_nmea(self, line: str) -> None:
        self.nmea_line.emit(line)

    def shutdown(self) -> None:
        self.stop_scenario()
        self.simulator.disconnect()
        self.receiver.disconnect()
        logger.info("Controller shut down")
