import json
from pathlib import Path

import numpy as np

from dirty_hands.events import LeftButton, RightClick, ScrollBy, TurnPage
from dirty_hands.gestures import GestureEngine, State
from dirty_hands.hand import HandObservation, describe
from dirty_hands.settings import Settings

CLIPS = json.loads((Path(__file__).parent / "recorded_hand.json").read_text())


def replay(clip):
    engine = GestureEngine(Settings())
    engine.state = State.POINT
    events = []
    for sample in CLIPS[clip]:
        hand = HandObservation(np.array(sample["image"]), np.array(sample["world"]), sample["hand"])
        events += engine.step(describe(hand), sample["t"])
    return events


def count(events, kind):
    return sum(isinstance(event, kind) for event in events)


def test_four_quick_taps_are_four_clicks():
    events = replay("four quick taps")
    assert events.count(LeftButton(True)) == 4
    assert events.count(LeftButton(False)) == 4
    assert count(events, RightClick) == 0


def test_opening_and_closing_the_fist_does_nothing():
    events = replay("opening and closing the fist")
    assert count(events, LeftButton) == 0
    assert count(events, RightClick) == 0
    assert count(events, TurnPage) == 0


def test_three_fingers_together_scroll():
    events = replay("three finger scroll")
    assert count(events, ScrollBy) > 20
    assert count(events, LeftButton) == 0


def test_long_pinch_is_a_single_press():
    events = replay("long pinch")
    assert events.count(LeftButton(True)) == 1
