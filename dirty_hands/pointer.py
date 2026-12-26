import math
from dataclasses import dataclass

from .settings import Settings

LONGEST_CONTINUOUS_GAP = 0.12
LARGEST_CONTINUOUS_JUMP = 1.2
SIZE_TIME_CONSTANT = 0.6


def smoothing_factor(cutoff: float, dt: float) -> float:
    rate = 2 * math.pi * cutoff * dt
    return rate / (rate + 1)


def smoothstep(value: float, low: float, high: float) -> float:
    position = min(1.0, max(0.0, (value - low) / (high - low)))
    return position * position * (3 - 2 * position)


@dataclass(frozen=True)
class HandMotion:
    dx: float = 0.0
    dy: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    is_restart: bool = False

    @property
    def speed(self) -> float:
        return math.hypot(self.vx, self.vy)


class HandMotionFilter:
    def __init__(self, settings: Settings):
        self._settings = settings
        self.reset()

    def reset(self) -> None:
        self._time = None
        self._raw = self._position = (0.0, 0.0)
        self._velocity = (0.0, 0.0)
        self._size = 0.0

    def update(self, anchor: tuple[float, float], size: float, time: float) -> HandMotion:
        if self._is_discontinuous(anchor, size, time):
            self.reset()
            self._time, self._raw, self._position, self._size = time, anchor, anchor, size
            return HandMotion(is_restart=True)

        dt = max(time - self._time, 1e-3)
        settings = self._settings
        slope = smoothing_factor(settings.filter_derivative_cutoff, dt)
        self._velocity = tuple(
            old + slope * ((new - raw) / dt - old)
            for old, new, raw in zip(self._velocity, anchor, self._raw)
        )
        cutoff = settings.filter_min_cutoff + settings.filter_beta * math.hypot(*self._velocity)
        blend = smoothing_factor(cutoff, dt)
        previous = self._position
        self._position = tuple(old + blend * (new - old) for old, new in zip(previous, anchor))
        self._size += (1 - math.exp(-dt / SIZE_TIME_CONSTANT)) * (size - self._size)
        self._raw, self._time = anchor, time
        dx, dy = ((new - old) / self._size for new, old in zip(self._position, previous))
        return HandMotion(dx, dy, dx / dt, dy / dt)

    def _is_discontinuous(self, anchor, size, time) -> bool:
        if self._time is None or time - self._time > LONGEST_CONTINUOUS_GAP:
            return True
        return math.dist(anchor, self._raw) > LARGEST_CONTINUOUS_JUMP * size


def pointer_delta(motion: HandMotion, settings: Settings) -> tuple[float, float]:
    acceleration = smoothstep(motion.speed, settings.slow_hand_speed, settings.fast_hand_speed)
    gain = settings.slow_gain + (settings.fast_gain - settings.slow_gain) * acceleration
    gain *= settings.pointer_speed
    return motion.dx * gain, motion.dy * gain
