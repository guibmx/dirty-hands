import math
from collections import deque
from dataclasses import dataclass
from enum import Enum, auto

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
from .hand import HandPose
from .pointer import HandMotion, HandMotionFilter, pointer_delta
from .settings import Settings

ENGAGE_MAX_SPEED = 0.8
ENGAGE_DROPOUT = 0.12
FIST_CONFIRMATION = 0.1
PINCH_CONFIRMATION_FRAMES = 2
UNARMED_CONFIRMATION = 0.2
APPROACH_CONFIRMATION = 0.12
INDEX_ONLY_CONFIRMATION = 0.15
UNMISTAKABLE_RATIO = 0.22
RELEASE_CONFIRMATION_FRAMES = 2
WIDE_OPEN_RATIO = 0.6
AIM_MEMORY = 0.25
AIM_MAX_CORRECTION = 60.0
PINCH_CLOSING_RATIO = 0.55
PINCH_CLOSING_SPEED = 1.0
CLOSING_POINTER_FACTOR = 0.15
POST_CLICK_HOLD = 0.15
MIN_DRAG_DELAY = 0.2
FLING_MIN_SPEED = 1.2


class State(Enum):
    IDLE = auto()
    POINT = auto()
    CLUTCH = auto()
    PRESS = auto()
    DRAG = auto()
    MIDDLE = auto()
    SCROLL = auto()
    PAGE = auto()


@dataclass(frozen=True)
class Status:
    state: State = State.IDLE
    engage_progress: float = 0.0
    pinch_closeness: float = 0.0


class GestureEngine:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.state = State.IDLE
        self._motion_filter = HandMotionFilter(settings)
        self._handlers = {
            State.IDLE: self._idle,
            State.POINT: self._point,
            State.CLUTCH: self._clutch,
            State.PRESS: self._press,
            State.DRAG: self._drag,
            State.MIDDLE: self._middle,
            State.SCROLL: self._scroll,
            State.PAGE: self._page,
        }
        self._clear()

    def _clear(self) -> None:
        self._entered_at = 0.0
        self._last_seen_at = None
        self._engage_since = self._engage_seen_at = None
        self._fist_since = self._open_since = None
        self._index_armed = self._middle_armed = False
        self._candidate = None
        self._candidate_frames = 0
        self._candidate_since = 0.0
        self._open_frames = 0
        self._came_from_fist = False
        self._recent_moves = deque(maxlen=30)
        self._origin = (0.0, 0.0)
        self._previous_ratio = self._previous_time = None
        self._pointer_held_until = 0.0
        self._scroll_speed = 0.0
        self._pinch_closeness = 0.0
        self._motion_filter.reset()

    def update_settings(self, settings: Settings) -> None:
        self.settings = settings
        self._motion_filter = HandMotionFilter(settings)

    def status(self, time: float) -> Status:
        progress = 0.0
        if self.state is State.IDLE and self._engage_since is not None:
            progress = min(1.0, (time - self._engage_since) / self.settings.engage_seconds)
        return Status(self.state, progress, self._pinch_closeness)

    def disengage(self) -> list[Event]:
        was_active = self.state is not State.IDLE
        self.state = State.IDLE
        self._clear()
        return [Released()] if was_active else []

    def step(self, pose: HandPose | None, time: float) -> list[Event]:
        if pose is None:
            return self._without_hand(time)
        self._last_seen_at = time
        motion = self._motion_filter.update(pose.anchor, pose.size, time)
        if motion.is_restart:
            self._origin = pose.anchor
        if self._is_acting and self._is_confirmed_fist(pose, time):
            events = self._abandon_action()
            self._enter(State.CLUTCH, time)
        else:
            events = self._handlers[self.state](pose, motion, time)
        self._previous_ratio = min(pose.index_ratio, pose.middle_ratio)
        self._previous_time = time
        return events

    @property
    def _is_acting(self) -> bool:
        return self.state not in (State.IDLE, State.POINT, State.CLUTCH)

    def _without_hand(self, time: float) -> list[Event]:
        self._candidate_frames = 0
        self._fist_since = self._open_since = None
        if self.state is State.IDLE:
            if self._engage_seen_at is None or time - self._engage_seen_at > ENGAGE_DROPOUT:
                self._engage_since = None
            return []
        missing = time - self._last_seen_at
        if missing > self.settings.lost_idle_seconds:
            return self.disengage()
        if missing > self.settings.lost_release_seconds and self.state is not State.POINT:
            events = self._abandon_action()
            self._enter(State.POINT, time)
            return events
        return []

    def _abandon_action(self) -> list[Event]:
        if self.state in (State.PRESS, State.DRAG):
            return [LeftButton(False)]
        return [StopScroll()]

    def _enter(self, state: State, time: float) -> None:
        self._came_from_fist = state is State.POINT and self.state is State.CLUTCH
        self._open_frames = 0
        self._recent_moves.clear()
        self.state = state
        self._entered_at = time
        self._candidate = None
        self._candidate_frames = 0
        self._fist_since = self._open_since = None
        if state is State.POINT:
            self._index_armed = self._middle_armed = False
            self._pinch_closeness = 0.0

    def _idle(self, pose: HandPose, motion: HandMotion, time: float) -> list[Event]:
        if pose.is_open_palm and motion.speed < ENGAGE_MAX_SPEED:
            self._engage_seen_at = time
            if self._engage_since is None:
                self._engage_since = time
        elif self._engage_seen_at is None or time - self._engage_seen_at > ENGAGE_DROPOUT:
            self._engage_since = None
        if self._engage_since is None or time - self._engage_since < self.settings.engage_seconds:
            return []
        self._engage_since = self._engage_seen_at = None
        self._enter(State.POINT, time)
        return [Engaged()]

    def _point(self, pose: HandPose, motion: HandMotion, time: float) -> list[Event]:
        if self._is_confirmed_fist(pose, time):
            self._enter(State.CLUTCH, time)
            return [StopScroll()]
        self._arm_pinches(pose)
        self._pinch_closeness = self._closeness(pose)
        pinch = self._confirmed_pinch(pose, time)
        if pinch is not None:
            aim = self._aim_correction(time)
            self._origin = pose.anchor
            self._enter(pinch, time)
            pressed = [LeftButton(True)] if pinch is State.PRESS else []
            return [StopScroll(), *aim, *pressed]
        if pose.is_fist or time < self._pointer_held_until:
            return []
        dx, dy = pointer_delta(motion, self.settings)
        if self._is_closing_pinch(pose, time):
            dx, dy = dx * CLOSING_POINTER_FACTOR, dy * CLOSING_POINTER_FACTOR
        if not (dx or dy):
            return []
        self._recent_moves.append((time, dx, dy))
        return [MoveBy(dx, dy)]

    def _aim_correction(self, time: float) -> list[Event]:
        recent = [
            (dx, dy) for moved_at, dx, dy in self._recent_moves if time - moved_at < AIM_MEMORY
        ]
        dx, dy = sum(move[0] for move in recent), sum(move[1] for move in recent)
        if not recent or math.hypot(dx, dy) > AIM_MAX_CORRECTION:
            return []
        return [MoveBy(-dx, -dy)]

    def _clutch(self, pose: HandPose, motion: HandMotion, time: float) -> list[Event]:
        if pose.is_fist:
            self._open_since = None
            if time - self._entered_at > self.settings.clutch_timeout_seconds:
                return self.disengage()
            return []
        if self._open_since is None:
            self._open_since = time
        if time - self._open_since >= FIST_CONFIRMATION:
            self._enter(State.POINT, time)
        return []

    def _press(self, pose: HandPose, motion: HandMotion, time: float) -> list[Event]:
        if self._has_opened(pose.index_ratio, self.settings.index_release):
            return self._release_left(time)
        moved = max(abs(value) for value in self._travel(pose))
        if moved > self.settings.drag_threshold and time - self._entered_at > MIN_DRAG_DELAY:
            self._enter(State.DRAG, time)
        return []

    def _drag(self, pose: HandPose, motion: HandMotion, time: float) -> list[Event]:
        if self._has_opened(pose.index_ratio, self.settings.index_release):
            return self._release_left(time)
        dx, dy = pointer_delta(motion, self.settings)
        return [MoveBy(dx, dy)] if dx or dy else []

    def _release_left(self, time: float) -> list[Event]:
        self._enter(State.POINT, time)
        self._pointer_held_until = time + POST_CLICK_HOLD
        return [LeftButton(False)]

    def _middle(self, pose: HandPose, motion: HandMotion, time: float) -> list[Event]:
        across, down = self._travel(pose)
        if self._has_opened(pose.middle_ratio, self.settings.middle_release):
            return self._finish_middle(pose, across, time)
        self._open_since = None
        if abs(across) > self.settings.page_threshold and abs(across) > 2 * abs(down):
            self._enter(State.PAGE, time)
            return [TurnPage(forward=across < 0)]
        if abs(down) > self.settings.scroll_threshold and abs(down) > abs(across):
            self._scroll_speed = 0.0
            self._enter(State.SCROLL, time)
        return []

    def _finish_middle(self, pose: HandPose, across: float, time: float) -> list[Event]:
        if self._open_since is None:
            self._open_since = time
        was_brief = self._open_since - self._entered_at <= self.settings.right_click_seconds
        was_tap = was_brief and abs(across) < self.settings.scroll_threshold
        if was_tap and self._is_index_still_pinching(pose):
            if time - self._open_since < INDEX_ONLY_CONFIRMATION:
                return []
            self._enter(State.PRESS, time)
            return [LeftButton(True)]
        self._enter(State.POINT, time)
        self._pointer_held_until = time + POST_CLICK_HOLD
        return [RightClick()] if was_tap else []

    def _is_index_still_pinching(self, pose: HandPose) -> bool:
        return pose.is_index_reaching and pose.index_ratio < self.settings.index_release

    def _scroll(self, pose: HandPose, motion: HandMotion, time: float) -> list[Event]:
        if self._has_opened(pose.middle_ratio, self.settings.middle_release):
            self._enter(State.POINT, time)
            self._pointer_held_until = time + POST_CLICK_HOLD
            if abs(self._scroll_speed) > FLING_MIN_SPEED:
                return [Fling(self._scroll_speed * self.settings.scroll_gain)]
            return []
        self._scroll_speed += 0.4 * (motion.vy - self._scroll_speed)
        return [ScrollBy(motion.dy * self.settings.scroll_gain)] if motion.dy else []

    def _page(self, pose: HandPose, motion: HandMotion, time: float) -> list[Event]:
        if self._has_opened(pose.middle_ratio, self.settings.middle_release):
            self._enter(State.POINT, time)
            self._pointer_held_until = time + POST_CLICK_HOLD
        return []

    def _travel(self, pose: HandPose) -> tuple[float, float]:
        return tuple((now - start) / pose.size for now, start in zip(pose.anchor, self._origin))

    def _is_confirmed_fist(self, pose: HandPose, time: float) -> bool:
        if not pose.is_fist:
            self._fist_since = None
            return False
        if self._fist_since is None:
            self._fist_since = time
        return time - self._fist_since >= FIST_CONFIRMATION

    def _arm_pinches(self, pose: HandPose) -> None:
        if pose.index_ratio > self.settings.index_release:
            self._index_armed = True
        if not pose.is_middle_joined(self.settings.middle_release):
            self._middle_armed = True

    def _confirmed_pinch(self, pose: HandPose, time: float) -> State | None:
        candidate = self._pinch_candidate(pose)
        if candidate is not self._candidate:
            self._candidate_frames, self._candidate_since = 0, time
        self._candidate_frames += 1
        self._candidate = candidate
        if candidate is None:
            return None
        held = time - self._candidate_since
        is_armed = self._index_armed if candidate is State.PRESS else self._middle_armed
        if not is_armed:
            return candidate if self._came_from_fist and held >= UNARMED_CONFIRMATION else None
        if candidate is State.PRESS and self._is_middle_approaching(pose):
            return candidate if held >= APPROACH_CONFIRMATION else None
        if candidate is State.PRESS and self._is_unmistakable(pose):
            return candidate
        return candidate if self._candidate_frames >= PINCH_CONFIRMATION_FRAMES else None

    def _pinch_candidate(self, pose: HandPose) -> State | None:
        if pose.is_fist:
            return None
        if pose.is_middle_joined(self.settings.middle_press):
            return State.MIDDLE
        if pose.is_index_reaching and pose.index_ratio < self.settings.index_press:
            return State.PRESS
        return None

    def _is_middle_approaching(self, pose: HandPose) -> bool:
        return pose.is_middle_joined(self.settings.middle_release)

    def _is_unmistakable(self, pose: HandPose) -> bool:
        return pose.is_index_clearly_reaching and pose.index_ratio < UNMISTAKABLE_RATIO

    def _has_opened(self, ratio: float, release: float) -> bool:
        if ratio <= release:
            self._open_frames = 0
            return False
        self._open_frames += 1
        return self._open_frames >= RELEASE_CONFIRMATION_FRAMES or ratio > WIDE_OPEN_RATIO

    def _closeness(self, pose: HandPose) -> float:
        ratios = [
            ratio
            for ratio, armed in (
                (pose.index_ratio, self._index_armed),
                (pose.middle_ratio, self._middle_armed),
            )
            if armed
        ]
        if not ratios or pose.is_fist:
            return 0.0
        press = self.settings.index_press
        return min(1.0, max(0.0, 1 - (min(ratios) - press) / (0.7 - press)))

    def _is_closing_pinch(self, pose: HandPose, time: float) -> bool:
        ratio = min(pose.index_ratio, pose.middle_ratio)
        if self._previous_ratio is None or ratio > PINCH_CLOSING_RATIO:
            return False
        elapsed = max(time - self._previous_time, 1e-3)
        is_closing = (self._previous_ratio - ratio) / elapsed > PINCH_CLOSING_SPEED
        is_armed = self._index_armed or self._middle_armed
        return is_armed and (is_closing or self._candidate is not None)
