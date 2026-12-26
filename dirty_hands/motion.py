import math
from collections import deque
from typing import Protocol

from .events import (
    Engaged,
    Event,
    Fling,
    LeftButton,
    MoveBy,
    Released,
    RightClick,
    ScrollBy,
    StopScroll,
    TurnPage,
)

SHORTEST_GLIDE = 0.012
LONGEST_GLIDE = 0.045
USUAL_GLIDE = 0.033
GLIDE_FRACTION = 0.9
GLIDE_MEMORY = 0.2
WHEEL_TIME_CONSTANT = 0.03
FLING_TIME_CONSTANT = 0.325
FLING_MIN_SPEED = 60.0
FLING_MAX_SPEED = 6000.0
WHEEL_STEP = 30
MAX_PENDING_WHEEL = 2400.0
DOUBLE_CLICK_SECONDS = 0.5
DOUBLE_CLICK_RADIUS = 40.0
REFERENCE_SCREEN_HEIGHT = 1080.0
FOREIGN_MOVE_TOLERANCE = 12.0
FOREIGN_MOVE_MEMORY = 0.27
RECENT_POSITIONS = 8
STALE_INPUT_SECONDS = 0.6


class Desktop(Protocol):
    def cursor(self) -> tuple[int, int] | None: ...
    def clamp(self, x: float, y: float) -> tuple[float, float]: ...
    def primary_height(self) -> int: ...
    def move(self, x: int, y: int) -> None: ...
    def left_button(self, down: bool) -> None: ...
    def right_click(self) -> None: ...
    def wheel(self, units: int) -> None: ...
    def turn_page(self, forward: bool) -> None: ...
    def is_typing(self) -> bool: ...


class MotionDriver:
    def __init__(self, desktop: Desktop):
        self._desktop = desktop
        self._engaged = False
        self._has_failed_to_engage = False
        self._is_left_down = False
        self._last_heartbeat = 0.0
        self._last_click = None
        self._reset_motion()

    @property
    def is_engaged(self) -> bool:
        return self._engaged

    @property
    def is_left_down(self) -> bool:
        return self._is_left_down

    def _reset_motion(self) -> None:
        self._position = self._target = (0.0, 0.0)
        self._recent = deque(maxlen=RECENT_POSITIONS)
        self._foreign_move = (0.0, 0.0)
        self._glide_seconds = USUAL_GLIDE
        self._glide_left = 0.0
        self._moved_at = None
        self._stop_scroll()

    def _stop_scroll(self) -> None:
        self._wheel_pending = self._wheel_ready = self._fling_speed = 0.0

    def heartbeat(self, now: float) -> None:
        self._last_heartbeat = now

    def handle(self, event: Event, now: float) -> None:
        if isinstance(event, Engaged):
            self._engage()
            return
        if isinstance(event, Released):
            self.release()
            return
        if not self._engaged:
            return
        match event:
            case MoveBy(dx, dy):
                scale = self._desktop.primary_height() / REFERENCE_SCREEN_HEIGHT
                x, y = self._target
                self._target = self._desktop.clamp(x + dx * scale, y + dy * scale)
                self._plan_glide(now)
            case LeftButton(True):
                self._press_left(now)
            case LeftButton(False):
                self._release_left()
            case RightClick():
                self._settle()
                self._desktop.right_click()
            case ScrollBy(units):
                self._fling_speed = 0.0
                pending = self._wheel_pending + units
                self._wheel_pending = max(-MAX_PENDING_WHEEL, min(MAX_PENDING_WHEEL, pending))
            case Fling(speed):
                self._fling_speed = max(-FLING_MAX_SPEED, min(FLING_MAX_SPEED, speed))
            case StopScroll():
                self._stop_scroll()
            case TurnPage(forward):
                self._desktop.turn_page(forward)

    def tick(self, now: float, dt: float) -> bool:
        if self._has_failed_to_engage:
            self._has_failed_to_engage = False
            return True
        if not self._engaged:
            return False
        if self._was_interrupted_by_user(dt) or now - self._last_heartbeat > STALE_INPUT_SECONDS:
            self._yield_to_user()
            return True
        self._glide(dt)
        self._roll_wheel(dt)
        return False

    def release(self) -> None:
        self._engaged = False
        self._stop_scroll()
        self._release_left()

    def _yield_to_user(self) -> None:
        self._target = self._position
        self._engaged = False
        self._stop_scroll()
        self._lift_left()

    def _engage(self) -> None:
        self._reset_motion()
        cursor = self._desktop.cursor()
        if cursor is None:
            self._engaged = False
            self._has_failed_to_engage = True
            return
        self._position = self._target = (float(cursor[0]), float(cursor[1]))
        self._recent.append(cursor)
        self._engaged = True

    def _press_left(self, now: float) -> None:
        if self._last_click is not None:
            clicked_at, position = self._last_click
            is_recent = now - clicked_at < DOUBLE_CLICK_SECONDS
            if is_recent and math.dist(position, self._target) < DOUBLE_CLICK_RADIUS:
                self._target = position
        self._settle()
        self._last_click = (now, self._target)
        self._is_left_down = True
        self._desktop.left_button(True)

    def _release_left(self) -> None:
        if self._is_left_down:
            self._settle()
            self._lift_left()

    def _lift_left(self) -> None:
        if self._is_left_down:
            self._desktop.left_button(False)
            self._is_left_down = False

    def _was_interrupted_by_user(self, dt: float) -> bool:
        cursor = self._desktop.cursor()
        if cursor is None or self._desktop.is_typing():
            return True
        nearest = min(self._recent, key=lambda known: math.dist(cursor, known))
        memory = math.exp(-dt / FOREIGN_MOVE_MEMORY)
        self._foreign_move = tuple(
            moved * memory + here - expected
            for moved, here, expected in zip(self._foreign_move, cursor, nearest)
        )
        if cursor != nearest:
            self._recent.append(cursor)
        return math.hypot(*self._foreign_move) > FOREIGN_MOVE_TOLERANCE

    def _settle(self) -> None:
        self._position = self._target
        self._send_position()

    def _plan_glide(self, now: float) -> None:
        if self._moved_at is not None and now - self._moved_at < 2 * LONGEST_GLIDE:
            wanted = GLIDE_FRACTION * (now - self._moved_at)
            self._glide_seconds += GLIDE_MEMORY * (wanted - self._glide_seconds)
        self._moved_at = now
        self._glide_left = min(LONGEST_GLIDE, max(SHORTEST_GLIDE, self._glide_seconds))

    def _glide(self, dt: float) -> None:
        if self._position == self._target:
            return
        blend = 1.0 if dt >= self._glide_left else dt / self._glide_left
        self._glide_left -= dt
        self._position = tuple(
            here + blend * (there - here) for here, there in zip(self._position, self._target)
        )
        if math.dist(self._position, self._target) < 0.05:
            self._position = self._target
        self._send_position()

    def _send_position(self) -> None:
        pixel = (round(self._position[0]), round(self._position[1]))
        if self._recent and pixel == self._recent[-1]:
            return
        self._recent.append(pixel)
        self._desktop.move(*pixel)

    def _roll_wheel(self, dt: float) -> None:
        if self._fling_speed:
            self._wheel_pending += self._fling_speed * dt
            self._fling_speed *= math.exp(-dt / FLING_TIME_CONSTANT)
            if abs(self._fling_speed) < FLING_MIN_SPEED:
                self._fling_speed = 0.0
        released = self._wheel_pending * (1 - math.exp(-dt / WHEEL_TIME_CONSTANT))
        self._wheel_pending -= released
        self._wheel_ready += released
        steps = int(self._wheel_ready / WHEEL_STEP)
        if steps:
            self._wheel_ready -= steps * WHEEL_STEP
            self._desktop.wheel(steps * WHEEL_STEP)
