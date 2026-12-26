from dataclasses import dataclass


@dataclass(frozen=True)
class Engaged:
    pass


@dataclass(frozen=True)
class Released:
    pass


@dataclass(frozen=True)
class MoveBy:
    dx: float
    dy: float


@dataclass(frozen=True)
class LeftButton:
    down: bool


@dataclass(frozen=True)
class RightClick:
    pass


@dataclass(frozen=True)
class ScrollBy:
    units: float


@dataclass(frozen=True)
class Fling:
    units_per_second: float


@dataclass(frozen=True)
class StopScroll:
    pass


@dataclass(frozen=True)
class TurnPage:
    forward: bool


Event = (
    Engaged | Released | MoveBy | LeftButton | RightClick | ScrollBy | Fling | StopScroll | TurnPage
)
