"""Serial NMEA receiver + mock NMEA stream generator."""

from __future__ import annotations

import logging
import random
import threading
import time
from datetime import datetime, timezone
from typing import Callable, List, Optional

from gnss_lab.domain.enums import Constellation
from gnss_lab.domain.models import GnssScenario
from gnss_lab.gnss.nmea_parser import NmeaParser

logger = logging.getLogger(__name__)


def _checksum(body: str) -> str:
    c = 0
    for ch in body:
        c ^= ord(ch)
    return f"{c:02X}"


def _nmea(sentence: str) -> str:
    body = sentence.lstrip("$")
    return f"${body}*{_checksum(body)}"


class MockNmeaGenerator:
    """Generates realistic NMEA sentences from a scenario."""

    def __init__(self):
        self._scenario: Optional[GnssScenario] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._callback: Optional[Callable[[str], None]] = None
        self._sats = 8

    def set_scenario(self, scenario: GnssScenario) -> None:
        self._scenario = scenario
        self._sats = 6 + len(scenario.constellations) * 2

    def start(self, callback: Callable[[str], None], interval_s: float = 1.0) -> None:
        self._callback = callback
        self._running = True
        self._thread = threading.Thread(target=self._loop, args=(interval_s,), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _loop(self, interval_s: float) -> None:
        while self._running:
            if self._scenario and self._callback:
                for line in self._build_sentences():
                    self._callback(line)
            time.sleep(interval_s)

    def _build_sentences(self) -> List[str]:
        sc = self._scenario
        if not sc:
            return []
        now = datetime.now(timezone.utc)
        t = now.strftime("%H%M%S.00")
        d = now.strftime("%d%m%y")
        lat = abs(sc.latitude)
        lon = abs(sc.longitude)
        ns = "N" if sc.latitude >= 0 else "S"
        ew = "E" if sc.longitude >= 0 else "W"
        lat_dm = f"{int(lat):02d}{(lat - int(lat)) * 60:07.4f}"
        lon_dm = f"{int(lon):03d}{(lon - int(lon)) * 60:07.4f}"
        alt = sc.altitude_m
        sats = self._sats + random.randint(-1, 1)
        hdop = round(0.8 + random.random() * 0.6, 1)

        talkers = []
        if Constellation.GPS in sc.constellations:
            talkers.append("GP")
        if Constellation.GLONASS in sc.constellations:
            talkers.append("GL")
        if Constellation.BEIDOU in sc.constellations:
            talkers.append("BD")
        if not talkers:
            talkers = ["GP"]
        # Prefer multi-talker when several constellations selected
        primary = "GN" if len(talkers) > 1 else talkers[0]

        lines = [
            _nmea(
                f"{primary}GGA,{t},{lat_dm},{ns},{lon_dm},{ew},1,{sats},{hdop},{alt:.1f},M,0.0,M,,"
            ),
            _nmea(
                f"{primary}RMC,{t},A,{lat_dm},{ns},{lon_dm},{ew},0.0,0.0,{d},,,A"
            ),
            _nmea(f"{primary}GSA,A,3,01,02,03,04,05,06,07,08,,,,,1.2,0.9,0.8"),
        ]
        # Extra constellation-specific GSV for realism
        for tk in talkers:
            lines.append(_nmea(f"{tk}GSV,1,1,{sats},01,45,123,42,02,30,045,38,03,55,200,40,04,20,310,35"))
        return lines


class SerialReceiver:
    """Real serial port reader or mock generator."""

    def __init__(self):
        self._port = None
        self._parser = NmeaParser()
        self._mock_gen = MockNmeaGenerator()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._use_mock = True
        self._on_position: Optional[Callable] = None
        self._on_line: Optional[Callable[[str], None]] = None

    def list_ports(self) -> List[str]:
        try:
            from serial.tools import list_ports
            return [p.device for p in list_ports.comports()]
        except Exception:
            return []

    def connect_mock(self, scenario: Optional[GnssScenario] = None) -> bool:
        self.disconnect()
        self._use_mock = True
        self._parser.reset()
        if scenario:
            self._mock_gen.set_scenario(scenario)
        self._running = True
        self._mock_gen.start(self._on_mock_line, interval_s=1.0)
        logger.info("Mock NMEA receiver started")
        return True

    def connect_serial(self, port: str, baud: int = 9600) -> bool:
        self.disconnect()
        self._use_mock = False
        try:
            import serial
            self._port = serial.Serial(port, baud, timeout=1.0)
            self._parser.reset()
            self._running = True
            self._thread = threading.Thread(target=self._read_loop, daemon=True)
            self._thread.start()
            logger.info("Serial connected: %s @ %d", port, baud)
            return True
        except Exception as exc:
            logger.error("Serial connect failed: %s", exc)
            return False

    def disconnect(self) -> None:
        self._running = False
        self._mock_gen.stop()
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None
        if self._port:
            try:
                self._port.close()
            except Exception:
                pass
            self._port = None
        logger.info("Receiver disconnected")

    def set_callbacks(
        self,
        on_position: Optional[Callable] = None,
        on_line: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._on_position = on_position
        self._on_line = on_line

    def update_mock_scenario(self, scenario: GnssScenario) -> None:
        self._mock_gen.set_scenario(scenario)

    def _on_mock_line(self, line: str) -> None:
        if self._on_line:
            self._on_line(line)
        pos = self._parser.parse_line(line)
        if pos and self._on_position:
            pos.is_mock = True
            self._on_position(pos)

    def _read_loop(self) -> None:
        while self._running and self._port:
            try:
                raw = self._port.readline()
                if not raw:
                    continue
                line = raw.decode("ascii", errors="ignore").strip()
                if self._on_line:
                    self._on_line(line)
                pos = self._parser.parse_line(line)
                if pos and self._on_position:
                    pos.is_mock = False
                    self._on_position(pos)
            except Exception as exc:
                if self._running:
                    logger.debug("Serial read error: %s", exc)
                time.sleep(0.1)
