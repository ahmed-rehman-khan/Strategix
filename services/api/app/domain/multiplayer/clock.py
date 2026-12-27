"""Game clocks for online matches: each player has a time budget plus an increment added after each of their moves.

A clock is stored as plain JSON: {"base": s, "inc": s, "left": [ms, ms], "running": seat | None, "since": epoch s | None}.
"left" is each seat's time when its clock last stopped; the running seat's real time is left minus the time since
"since". Clocks start after the first move, so nobody loses time before the opponent has even arrived. Pure: the
caller passes the current time.
"""
from typing import Any

TIME_CONTROLS: dict[str, tuple[int, int] | None] = {"none": None, "1+1": (60, 1), "3+2": (180, 2), "5+3": (300, 3), "10+5": (600, 5)}

Clock = dict[str, Any]


def new(control: str) -> Clock | None:
    tc = TIME_CONTROLS[control]
    if tc is None:
        return None
    base, inc = tc
    return {"base": base, "inc": inc, "left": [base * 1000, base * 1000], "running": None, "since": None}


def control_of(clock: Clock | None) -> str:
    if clock is None:
        return "none"
    return f"{clock['base'] // 60}+{clock['inc']}"


def remaining(clock: Clock, seat: int, now: float) -> int:
    """Milliseconds left for `seat` right now (never below zero)."""
    left = int(clock["left"][seat])
    if clock["running"] == seat and clock["since"] is not None:
        left -= int((now - clock["since"]) * 1000)
    return max(0, left)


def expired(clock: Clock | None, now: float) -> int | None:
    """The seat whose time has run out, if any."""
    if clock is None or clock["running"] is None:
        return None
    seat = int(clock["running"])
    return seat if remaining(clock, seat, now) <= 0 else None


def after_move(clock: Clock, seat: int, now: float) -> Clock:
    """`seat` has just moved: charge its thinking time, add the increment (never above the starting time) and
    start the opponent's clock."""
    left = list(clock["left"])
    if clock["running"] == seat:
        left[seat] = min(clock["base"] * 1000, remaining(clock, seat, now) + clock["inc"] * 1000)
    return {**clock, "left": left, "running": 1 - seat, "since": now}


def stop(clock: Clock | None, now: float) -> Clock | None:
    """Freeze both clocks at the end of the game."""
    if clock is None or clock["running"] is None:
        return clock
    left = list(clock["left"])
    seat = int(clock["running"])
    left[seat] = remaining(clock, seat, now)
    return {**clock, "left": left, "running": None, "since": None}
