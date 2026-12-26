import json
from pathlib import Path

import numpy as np
import pytest

from dirty_hands.hand import HandObservation, describe

PHOTOS = json.loads((Path(__file__).parent / "photo_landmarks.json").read_text())


def photo_poses(name):
    return [
        describe(HandObservation(np.array(h["image"]), np.array(h["world"]), h["hand"]))
        for h in PHOTOS[name]
    ]


@pytest.mark.parametrize("name", ["fist", "thumb_up"])
def test_closed_hands_in_photos_are_fists(name):
    pose = photo_poses(name)[0]
    assert pose.is_fist
    assert not pose.is_index_reaching
    assert not pose.is_middle_joined(1.0)


@pytest.mark.parametrize("name", ["pointing_up", "victory", "left_hands", "right_hands"])
def test_extended_fingers_in_photos_are_not_fists(name):
    assert not any(pose.is_fist for pose in photo_poses(name))


@pytest.mark.parametrize("name", ["left_hands", "right_hands"])
def test_back_of_the_hand_in_photos_does_not_engage(name):
    assert not any(pose.is_open_palm for pose in photo_poses(name))


@pytest.mark.parametrize("name", ["left_hands", "right_hands"])
def test_same_photos_engage_when_seen_from_the_palm(name):
    mirrored = [
        describe(
            HandObservation(
                np.array(h["image"]) * (-1, 1), np.array(h["world"]) * (-1, 1, 1), h["hand"]
            )
        )
        for h in PHOTOS[name]
    ]
    assert any(pose.is_open_palm for pose in mirrored)


def test_degenerate_points_are_rejected():
    assert describe(HandObservation(np.zeros((21, 2)), np.zeros((21, 3)), "Left")) is None
