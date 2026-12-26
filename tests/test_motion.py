import math

import pytest

from dirty_hands.events import (
    Engaged,
    Fling,
    LeftButton,
    MoveBy,
    Released,
    ScrollBy,
    StopScroll,
)
from dirty_hands.motion import MotionDriver

TICK = 1 / 120


class FakeDesktop:
    def __init__(self):
        self.position = (500, 500)
        self.actions = []
        self.typing = False

    def cursor(self):
        return self.position

    def clamp(self, x, y):
        return min(max(x, 0.0), 1919.0), min(max(y, 0.0), 1079.0)

    def primary_height(self):
        return 1080

    def move(self, x, y):
        self.position = (x, y)
        self.actions.append(("move", x, y))

    def left_button(self, down):
        self.actions.append(("left", down, self.position))

    def right_click(self):
        self.actions.append(("right", self.position))

    def wheel(self, units):
        self.actions.append(("wheel", units))

    def turn_page(self, forward):
        self.actions.append(("page", forward))

    def is_typing(self):
        return self.typing


class Rig:
    def __init__(self):
        self.desktop = FakeDesktop()
        self.driver = MotionDriver(self.desktop)
        self.now = 10.0
        self.send(Engaged())

    def send(self, *events):
        for event in events:
            self.driver.handle(event, self.now)

    def run(self, seconds, alive=True):
        interrupted = False
        for _ in range(round(seconds / TICK)):
            self.now += TICK
            if alive:
                self.driver.heartbeat(self.now)
            interrupted |= self.driver.tick(self.now, TICK)
        return interrupted

    def count(self, kind):
        return [action for action in self.desktop.actions if action[0] == kind]


def test_cursor_glides_to_the_target():
    rig = Rig()
    rig.send(MoveBy(100, 40))
    assert not rig.run(0.2)
    moves = rig.count("move")
    assert rig.desktop.position == (600, 540)
    assert len(moves) >= 3


def test_small_movements_accumulate():
    rig = Rig()
    for _ in range(100):
        rig.send(MoveBy(0.1, 0))
        rig.run(TICK)
    rig.run(0.2)
    assert rig.desktop.position == (510, 500)


def test_click_happens_at_the_final_target():
    rig = Rig()
    rig.send(MoveBy(100, 0), LeftButton(True), LeftButton(False))
    assert rig.count("left") == [("left", True, (600, 500)), ("left", False, (600, 500))]


def test_second_quick_click_snaps_to_the_first():
    rig = Rig()
    rig.send(LeftButton(True), LeftButton(False))
    rig.run(0.2)
    rig.send(MoveBy(9, 7))
    rig.run(0.1)
    rig.send(LeftButton(True), LeftButton(False))
    assert {action[2] for action in rig.count("left")} == {(500, 500)}


def test_target_stays_inside_the_screen():
    rig = Rig()
    rig.send(MoveBy(9000, 0), MoveBy(-10, 0))
    rig.run(0.3)
    assert rig.desktop.position == (1909, 500)


@pytest.mark.parametrize("cause", ["mouse", "keyboard", "stalled"])
def test_interruptions_release_the_button(cause):
    rig = Rig()
    rig.send(LeftButton(True))
    rig.run(0.05)
    if cause == "mouse":
        rig.desktop.position = (700, 700)
    rig.desktop.typing = cause == "keyboard"
    assert rig.run(1, alive=cause != "stalled")
    assert [action[1] for action in rig.count("left")] == [True, False]
    assert not rig.driver.is_engaged
    rig.send(MoveBy(50, 0), LeftButton(True))
    assert len(rig.count("left")) == 2


def test_release_event_lifts_the_button_once():
    rig = Rig()
    rig.send(LeftButton(True), Released(), Released())
    assert [action[1] for action in rig.count("left")] == [True, False]


def test_scroll_delivers_everything_requested():
    rig = Rig()
    for _ in range(10):
        rig.send(ScrollBy(-60))
        rig.run(1 / 30)
    rig.run(0.5)
    total = sum(action[1] for action in rig.count("wheel"))
    assert math.isclose(total, -600, abs_tol=30)


def test_fling_slows_down_and_stops():
    rig = Rig()
    rig.send(Fling(-2000))
    rig.run(3)
    amount = len(rig.count("wheel"))
    rig.run(1)
    assert len(rig.count("wheel")) == amount
    assert -750 < sum(action[1] for action in rig.count("wheel")) < -500


def test_stop_scroll_cancels_a_fling():
    rig = Rig()
    rig.send(Fling(3000), StopScroll())
    rig.run(1)
    assert not rig.count("wheel")


@pytest.mark.parametrize("speed", [100, 300, 600])
def test_slow_physical_mouse_wins_over_a_moving_hand(speed):
    rig = Rig()
    rig.send(LeftButton(True))
    carried = 0.0
    for _ in range(120):
        rig.send(MoveBy(1.5, 0))
        carried += speed * TICK
        whole = int(carried)
        carried -= whole
        x, y = rig.desktop.position
        rig.desktop.position = (x, y + whole)
        if rig.run(TICK):
            break
    assert not rig.driver.is_engaged
    assert [action[1] for action in rig.count("left")] == [True, False]


def test_tiny_desk_vibration_does_not_interrupt():
    rig = Rig()
    for shift in (1, -1) * 60:
        x, y = rig.desktop.position
        rig.desktop.position = (x + shift, y)
        assert not rig.run(TICK)


def test_interruption_leaves_the_cursor_with_the_user():
    rig = Rig()
    rig.send(LeftButton(True), MoveBy(600, 0))
    rig.run(0.02)
    rig.desktop.position = (100, 900)
    assert rig.run(0.1)
    assert rig.desktop.position == (100, 900)


def test_failing_to_read_the_cursor_reports_an_interruption():
    rig = Rig()
    rig.desktop.position = None
    rig.send(Engaged())
    assert rig.run(TICK)
    assert not rig.run(TICK)


def test_cursor_moves_evenly_between_slow_camera_frames():
    rig = Rig()
    positions = []
    for _ in range(40):
        rig.send(MoveBy(20, 0))
        for _ in range(5):
            rig.run(TICK)
            positions.append(rig.desktop.position[0])
    steps = [after - before for before, after in zip(positions[100:], positions[101:])]
    assert max(steps) <= 8
    assert min(steps) >= 1
