"""Domain models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional, Set

from .enums import Constellation, FixQuality


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class GnssScenario:
    latitude: float = 30.0444
    longitude: float = 31.2357
    altitude_m: float = 75.0
    scenario_name: str = "Default"
    utc_time: Optional[datetime] = None
    constellations: Set[Constellation] = field(
        default_factory=lambda: {Constellation.GPS}
    )
    backend: str = "Mock"


@dataclass
class GnssPosition:
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    altitude_m: Optional[float] = None
    fix_quality: FixQuality = FixQuality.NO_FIX
    satellites_used: int = 0
    satellites_in_view: int = 0
    hdop: Optional[float] = None
    utc_time: Optional[datetime] = None
    data_age_s: float = 999.0
    constellation: Constellation = Constellation.UNKNOWN
    valid: bool = False
    is_mock: bool = False
    raw_talkers: List[str] = field(default_factory=list)
