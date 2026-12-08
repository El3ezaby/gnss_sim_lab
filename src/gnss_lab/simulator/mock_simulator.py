"""Mock GNSS scenario generator (authorized external simulator abstraction)."""

from __future__ import annotations

import logging
from typing import Optional, Set

from gnss_lab.domain.enums import Constellation, SimulatorStatus
from gnss_lab.domain.models import GnssScenario

logger = logging.getLogger(__name__)


class MockSimulator:
    """Simulates an authorized external GNSS simulator."""

    def __init__(self):
        self._status = SimulatorStatus.DISCONNECTED
        self._scenario: Optional[GnssScenario] = None
        self._model = "Mock GNSS Simulator v2.0"

    def connect(self) -> bool:
        self._status = SimulatorStatus.CONNECTED
        logger.info("Mock simulator connected")
        return True

    def disconnect(self) -> None:
        self._status = SimulatorStatus.DISCONNECTED
        self._scenario = None
        logger.info("Mock simulator disconnected")

    @property
    def status(self) -> SimulatorStatus:
        return self._status

    def start(self, scenario: GnssScenario) -> bool:
        if self._status == SimulatorStatus.DISCONNECTED:
            logger.warning("Cannot start — simulator not connected")
            return False
        self._scenario = scenario
        self._status = SimulatorStatus.RUNNING
        logger.info(
            "Scenario running: (%.6f, %.6f, %.1f m) constellations=%s",
            scenario.latitude,
            scenario.longitude,
            scenario.altitude_m,
            [c.value for c in scenario.constellations],
        )
        return True

    def stop(self) -> None:
        if self._status == SimulatorStatus.RUNNING:
            self._status = SimulatorStatus.STOPPED
            logger.info("Simulator stopped")

    def get_scenario(self) -> Optional[GnssScenario]:
        return self._scenario

    def supported_constellations(self) -> Set[Constellation]:
        return {Constellation.GPS, Constellation.GLONASS, Constellation.BEIDOU}
