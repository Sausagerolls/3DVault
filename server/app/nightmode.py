"""Night mode: between a printer's night hours, a print runs at the slowest speed (Silent on a
Bambu Lab printer), and once they end it goes back to the speed it had.

A print started during the night hours is slowed too. If someone sets a faster speed during the
night, that print is left at it. Speeds can only be changed while printing, so a print that
ends during the night needs nothing more.
"""

import logging
from datetime import datetime, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .drivers import Driver, DriverError, Status
from .models import Machine, PrintJob

log = logging.getLogger("vault.print")

SLOWEST = 1
NORMAL = 2
PRINTING = ("printing", "paused")


def parse_hhmm(value: str) -> time | None:
    try:
        h, m = value.strip().split(":")
        return time(int(h), int(m))
    except (ValueError, AttributeError):
        return None


def zone(name: str):
    try:
        return ZoneInfo(name) if name else None
    except (ZoneInfoNotFoundError, ValueError):
        return None


def in_window(now: time, start: time, end: time) -> bool:
    """Whether now falls in start..end, which may run past midnight (22:00 to 07:00)."""
    if start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end


def is_night(machine: Machine, now: datetime | None = None) -> bool:
    start, end = parse_hhmm(machine.night_start), parse_hhmm(machine.night_end)
    if not machine.night_mode or start is None or end is None:
        return False
    now = now or datetime.now(zone(machine.night_tz))
    if now.tzinfo is None:
        now = now.astimezone()
    tz = zone(machine.night_tz)
    local = now.astimezone(tz) if tz else now
    return in_window(local.time().replace(second=0, microsecond=0), start, end)


def apply(machine: Machine, status: Status, job: PrintJob | None, driver: Driver, now: datetime | None = None) -> None:
    """Slow the running print down when the night hours start, and put it back when they end."""
    if status.speed is None:
        return
    night = is_night(machine, now)
    printing = status.state in PRINTING and job is not None
    if night and printing and machine.night_job != job.id:
        before = status.speed
        if before != SLOWEST:
            try:
                driver.set_speed(SLOWEST)
            except DriverError as e:
                log.warning("night mode couldn't slow printer %s: %s", machine.id, e)
                return
            log.info("night mode: printer %s slowed from speed %s", machine.id, before)
        machine.night_job, machine.night_restore = job.id, before
        return
    if night or machine.night_job is None:
        return
    # The night is over.
    restore = machine.night_restore or NORMAL
    if printing and job.id == machine.night_job and status.speed == SLOWEST and restore != SLOWEST:
        try:
            driver.set_speed(restore)
        except DriverError as e:
            log.warning("night mode couldn't restore printer %s's speed: %s", machine.id, e)
            return
        log.info("night mode over: printer %s back to speed %s", machine.id, restore)
    machine.night_job = machine.night_restore = None
