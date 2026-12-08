"""PC system time and UTC handling."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Tuple


class TimeService:
    @staticmethod
    def now_utc() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def now_local() -> datetime:
        return datetime.now().astimezone()

    @staticmethod
    def pc_time_pair() -> Tuple[datetime, datetime]:
        """Return (local, utc)."""
        local = datetime.now().astimezone()
        utc = local.astimezone(timezone.utc)
        return local, utc

    @staticmethod
    def format_display(dt: datetime) -> str:
        return dt.strftime("%Y-%m-%d %H:%M:%S %Z")
