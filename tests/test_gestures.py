import pytest

from dirty_hands.events import (
    Fling,
    LeftButton,
    MoveBy,
    Released,
    RightClick,
    ScrollBy,
    TurnPage,
)
from dirty_hands.gestures import State

from .session import Session

RATES = pytest.mark.parametrize("fps", [15, 30, 60])


def of_type(events, kind):
    return [event for event in events if isinstance(event, kind)]


def travel(events):
    moves = of_type(events, MoveBy)
    return sum(move.dx for move in moves), sum(move.dy for move in moves)


def engaged(fps=30, noise=0.0):
    session = Session(fps, noise)
    session.engage()
    return session


@pytest.mark.parametrize("gesture", ["relaxed", "fist", "pointing", "index pinch", "middle pinch"])
def test_nothing_happens_before_engaging(gesture):
    session = Session()
    assert session.show(gesture, 3, dx=0.6) == []


def test_waving_an_open_hand_does_not_engage():
    session = Session()
    for direction in (1, -1, 1, -1):
        assert session.show("open", 0.4, dx=0.5 * direction) == []


def test_back_of_the_hand_does_not_engage():
    assert Session().show("open", 2, palm=False) == []


@RATES
def test_pointing_never_scrolls_clicks_or_turns_pages(fps):
    session = engaged(fps, noise=0.0012)
    events = session.show("pointing", 2) + session.show("open", 0.4, dx=0.7)
    events += session.show("open", 0.4, dx=-0.7) + session.show("relaxed", 2)
    assert {type(event) for event in events} == {MoveBy}


@RATES
def test_pinch_is_one_click(fps):
    session = engaged(fps, noise=0.0012)
    session.show("relaxed", 0.5)
    events = session.pinch(hold=0.15)
    assert of_type(events, LeftButton) == [LeftButton(True), LeftButton(False)]


def test_pinch_barely_moves_the_cursor():
    session = engaged()
    session.show("relaxed", 0.5)
    dx, dy = travel(session.pinch())
    assert abs(dx) < 4
    assert abs(dy) < 4


def test_held_pinch_does_not_repeat_the_click():
    session = engaged()
    events = session.pinch(hold=5)
    assert of_type(events, LeftButton) == [LeftButton(True), LeftButton(False)]


@RATES
def test_pinch_and_move_drags(fps):
    session = engaged(fps)
    session.show("relaxed", 0.3)
    events = session.pinch(hold=0.8, dx=0.4)
    assert of_type(events, LeftButton) == [LeftButton(True), LeftButton(False)]
    pressed, released = events.index(LeftButton(True)), events.index(LeftButton(False))
    assert travel(events[pressed:released])[0] > 150


@RATES
def test_middle_pinch_tap_is_a_right_click(fps):
    session = engaged(fps, noise=0.0012)
    session.show("relaxed", 0.3)
    events = session.pinch("middle")
    assert of_type(events, RightClick) == [RightClick()]
    assert not of_type(events, LeftButton)


@RATES
def test_middle_pinch_vertical_scrolls_with_the_hand(fps):
    session = engaged(fps)
    session.show("relaxed", 0.3)
    events = session.pinch("middle", hold=0.8, dy=-0.3)
    assert sum(event.units for event in of_type(events, ScrollBy)) < -300
    assert not of_type(events, RightClick)
    assert not of_type(events, TurnPage)
    assert not of_type(events, LeftButton)


def test_fast_scroll_release_flings_in_the_same_direction():
    session = engaged()
    session.show("relaxed", 0.3)
    session.show("middle pinch", 0.2, closure=(0, 1))
    session.show("middle pinch", 0.3, dy=-0.4)
    flings = of_type(session.show("middle pinch", 0.1, dy=-0.1, closure=(1, 0)), Fling)
    assert len(flings) == 1
    assert flings[0].units_per_second < 0


@pytest.mark.parametrize(("dx", "forward"), [(-0.3, True), (0.3, False)])
@RATES
def test_middle_pinch_sideways_turns_exactly_one_page(fps, dx, forward):
    session = engaged(fps)
    session.show("relaxed", 0.3)
    session.show("middle pinch", 0.2, closure=(0, 1))
    events = session.show("middle pinch", 0.5, dx=dx) + session.show("middle pinch", 0.5, dx=-dx)
    events += session.show("middle pinch", 0.2, closure=(1, 0))
    assert of_type(events, TurnPage) == [TurnPage(forward)]


def test_fist_freezes_the_cursor_and_reopening_does_not_jump():
    session = engaged()
    session.show("fist", 0.3)
    assert session.engine.state is State.CLUTCH
    assert session.show("fist", 0.5, dx=-0.5) == []
    dx, dy = travel(session.show("relaxed", 0.4))
    assert abs(dx) < 3
    assert abs(dy) < 3
    assert session.engine.state is State.POINT


@RATES
def test_closing_a_fist_never_clicks(fps):
    session = engaged(fps, noise=0.0012)
    for _ in range(10):
        session.show("relaxed", 0.3)
        session.show("fist", 0.4)
    assert not of_type(session.events, LeftButton)
    assert not of_type(session.events, RightClick)


def test_long_fist_disengages():
    session = engaged()
    assert Released() in session.show("fist", 4.5)
    assert session.engine.state is State.IDLE


def test_short_tracking_loss_keeps_the_drag():
    session = engaged()
    session.show("relaxed", 0.3)
    session.show("index pinch", 0.2, closure=(0, 1))
    session.show("index pinch", 0.5, dx=0.3)
    assert session.hide(0.2) == []
    assert session.engine.state is State.DRAG
    assert not of_type(session.show("index pinch", 0.2), LeftButton)


def test_long_tracking_loss_releases_the_button_once():
    session = engaged()
    session.show("relaxed", 0.3)
    session.show("index pinch", 0.2, closure=(0, 1))
    session.show("index pinch", 0.5, dx=0.3)
    events = session.hide(3)
    assert of_type(events, LeftButton) == [LeftButton(False)]
    assert events[-1] == Released()


def test_hand_returning_elsewhere_does_not_move_the_cursor():
    session = engaged()
    session.hide(0.5)
    session.x = 0.2
    dx, _ = travel(session.show("relaxed", 0.3))
    assert abs(dx) < 3


def test_pinch_held_through_tracking_loss_does_not_click_again():
    session = engaged()
    session.show("relaxed", 0.3)
    session.show("index pinch", 0.2, closure=(0, 1))
    session.hide(0.5)
    assert not of_type(session.show("index pinch", 1), LeftButton)


@RATES
def test_still_hand_keeps_the_cursor_still(fps):
    session = engaged(fps, noise=0.0012)
    x = positions = 0.0
    positions = []
    for event in of_type(session.show("relaxed", 5), MoveBy):
        x += event.dx
        positions.append(x)
    assert max(positions) - min(positions) < 6


def test_slow_movement_has_no_visible_steps():
    session = engaged(30, noise=0.0008)
    moves = of_type(session.show("relaxed", 3, dx=0.15), MoveBy)
    assert max(abs(move.dx) for move in moves) < 6
    assert travel(moves)[0] > 100


def test_distance_from_camera_does_not_change_the_feel():
    results = []
    for scale in (0.0018, 0.0036):
        session = engaged()
        session.show("relaxed", 2, scale=scale)
        results.append(
            travel(session.show("relaxed", 0.6, dx=0.25 * scale / 0.0029, scale=scale))[0]
        )
    assert results[0] == pytest.approx(results[1], rel=0.1)


@RATES
@pytest.mark.parametrize("seconds", [0.15, 0.3, 0.5])
def test_fingers_closing_one_by_one_never_click(fps, seconds):
    session = engaged(fps, noise=0.0012)
    for _ in range(20):
        session.show("relaxed", 0.3)
        session.show("fist", seconds, closure=(0, 1))
        session.show("fist", 0.2)
        session.show("fist", seconds, closure=(1, 0))
    assert not of_type(session.events, LeftButton)
    assert not of_type(session.events, RightClick)


@RATES
def test_pinching_from_a_pointing_hand_clicks_once(fps):
    session = engaged(fps, noise=0.0012)
    session.show("pointing", 0.5)
    events = session.pinch("pointing", hold=0.2)
    assert of_type(events, LeftButton) == [LeftButton(True), LeftButton(False)]


@pytest.mark.parametrize("finger", ["index", "middle"])
def test_fist_in_the_middle_of_a_pinch_lets_go(finger):
    session = engaged()
    session.show("relaxed", 0.3)
    session.show(f"{finger} pinch", 0.2, closure=(0, 1))
    session.show(f"{finger} pinch", 0.5, dy=0.2)
    events = session.show("fist", 5)
    assert of_type(events, LeftButton) == ([LeftButton(False)] if finger == "index" else [])
    assert session.engine.state is State.IDLE


@pytest.mark.parametrize("finger", ["index", "middle"])
def test_hand_reappearing_elsewhere_mid_pinch_does_nothing(finger):
    session = engaged()
    session.show("relaxed", 0.3)
    session.show(f"{finger} pinch", 0.2, closure=(0, 1))
    session.hide(0.2)
    session.x -= 0.3
    assert session.show(f"{finger} pinch", 0.3) == []


@RATES
def test_three_fingers_together_tap_is_a_right_click(fps):
    session = engaged(fps, noise=0.0012)
    session.show("relaxed", 0.3)
    events = session.pinch("joined", hold=0.15)
    assert of_type(events, RightClick) == [RightClick()]
    assert not of_type(events, LeftButton)


@RATES
def test_quick_tap_from_a_pointing_hand_clicks(fps):
    session = engaged(fps, noise=0.0012)
    session.show("pointing", 0.4)
    session.show("pointing pinch", 0.07, closure=(0, 1))
    session.show("pointing pinch", 0.07)
    session.show("pointing", 0.3)
    assert of_type(session.events, LeftButton) == [LeftButton(True), LeftButton(False)]


def test_pinch_right_after_a_fist_is_accepted():
    session = engaged()
    session.show("fist", 0.3)
    events = session.show("pointing pinch", 0.6)
    assert of_type(events, LeftButton) == [LeftButton(True)]
