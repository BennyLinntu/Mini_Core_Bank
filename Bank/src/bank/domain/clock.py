"""Time is passed in, never read directly. This keeps jobs and tests repeatable."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo


class Clock(Protocol):
    def now(self) -> datetime: ...

    def today(self) -> date: ...


@dataclass(frozen=True, slots=True)
class SystemClock:
    timezone: ZoneInfo

    def now(self) -> datetime:
        return datetime.now(UTC)

    def today(self) -> date:
        """The business date is the local date, not the UTC date."""
        return self.now().astimezone(self.timezone).date()


@dataclass(slots=True)
class FixedClock:
    """A clock that moves only when told to."""

    moment: datetime
    timezone: ZoneInfo

    def now(self) -> datetime:
        return self.moment

    def today(self) -> date:
        return self.moment.astimezone(self.timezone).date()
