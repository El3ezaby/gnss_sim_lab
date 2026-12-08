"""Lightweight NMEA parser focused on GGA / RMC / GSA / GSV."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Dict, Optional

import pynmea2

from gnss_lab.domain.enums import Constellation, FixQuality
from gnss_lab.domain.models import GnssPosition

logger = logging.getLogger(__name__)

TALKER_TO_CONSTELLATION: Dict[str, Constellation] = {
    "GP": Constellation.GPS,
    "GL": Constellation.GLONASS,
    "BD": Constellation.BEIDOU,
    "GB": Constellation.BEIDOU,
    "GA": Constellation.GALILEO,
    "GN": Constellation.MULTI,
}


def _checksum_ok(line: str) -> bool:
    if "*" not in line:
        return False
    try:
        body, csum = line[1:].split("*", 1)
        calc = 0
        for ch in body:
            calc ^= ord(ch)
        return f"{calc:02X}" == csum.strip()[:2].upper()
    except Exception:
        return False


class NmeaParser:
    def __init__(self, stale_threshold_s: float = 5.0):
        self.stale_threshold_s = stale_threshold_s
        self._position = GnssPosition()
        self._last_update: Optional[datetime] = None
        self._talkers_seen: set[str] = set()

    @property
    def position(self) -> GnssPosition:
        pos = self._position
        if self._last_update:
            age = (datetime.now(timezone.utc) - self._last_update).total_seconds()
            pos.data_age_s = age
            if age > self.stale_threshold_s:
                pos.valid = False
        return pos

    def parse_line(self, line: str) -> Optional[GnssPosition]:
        line = line.strip()
        if not line.startswith("$"):
            return None
        if not _checksum_ok(line):
            return None
        try:
            msg = pynmea2.parse(line)
        except Exception:
            return None

        talker = getattr(msg, "talker", "") or line[1:3]
        self._talkers_seen.add(talker)
        constellation = TALKER_TO_CONSTELLATION.get(talker, Constellation.UNKNOWN)

        if isinstance(msg, pynmea2.types.talker.GGA):
            self._handle_gga(msg, constellation)
        elif isinstance(msg, pynmea2.types.talker.RMC):
            self._handle_rmc(msg)
        elif isinstance(msg, pynmea2.types.talker.GSA):
            self._handle_gsa(msg)
        elif isinstance(msg, pynmea2.types.talker.GSV):
            self._handle_gsv(msg)
        else:
            return None

        self._last_update = datetime.now(timezone.utc)
        self._position.data_age_s = 0.0
        self._position.raw_talkers = sorted(self._talkers_seen)

        # Resolve multi-constellation if several talkers present
        if len(self._talkers_seen) > 1:
            self._position.constellation = Constellation.MULTI

        return self.position

    def _handle_gga(self, msg, constellation: Constellation) -> None:
        try:
            lat = msg.latitude
            lon = msg.longitude
            alt = float(msg.altitude) if msg.altitude else None
            sats = int(msg.num_sats) if msg.num_sats else 0
            hdop = float(msg.horizontal_dil) if msg.horizontal_dil else None
            fix_q = int(msg.gps_qual) if msg.gps_qual else 0
        except Exception:
            return

        quality_map = {
            0: FixQuality.NO_FIX,
            1: FixQuality.GPS_FIX,
            2: FixQuality.DGPS_FIX,
            4: FixQuality.RTK_FIX,
            5: FixQuality.FLOAT_RTK,
            6: FixQuality.ESTIMATED,
            7: FixQuality.MANUAL,
            8: FixQuality.SIMULATION,
        }
        self._position.latitude = lat
        self._position.longitude = lon
        self._position.altitude_m = alt
        self._position.satellites_used = sats
        self._position.hdop = hdop
        self._position.fix_quality = quality_map.get(fix_q, FixQuality.NO_FIX)
        self._position.valid = fix_q > 0 and lat is not None and lon is not None
        if constellation != Constellation.UNKNOWN:
            self._position.constellation = constellation

    def _handle_rmc(self, msg) -> None:
        try:
            if msg.datetime:
                self._position.utc_time = msg.datetime.replace(tzinfo=timezone.utc)
            if msg.status == "A" and msg.latitude and msg.longitude:
                self._position.latitude = msg.latitude
                self._position.longitude = msg.longitude
                self._position.valid = True
        except Exception:
            pass

    def _handle_gsa(self, msg) -> None:
        try:
            mode = getattr(msg, "mode", None)
            if mode:
                self._position.fix_type = str(mode)  # type: ignore[attr-defined]
        except Exception:
            pass

    def _handle_gsv(self, msg) -> None:
        try:
            if msg.num_sv_in_view:
                self._position.satellites_in_view = int(msg.num_sv_in_view)
        except Exception:
            pass

    def reset(self) -> None:
        self._position = GnssPosition()
        self._last_update = None
        self._talkers_seen.clear()
