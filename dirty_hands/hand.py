from dataclasses import dataclass

import numpy as np

WRIST = 0
THUMB_TIP = 4
INDEX_KNUCKLE = 5
INDEX_TIP = 8
MIDDLE_KNUCKLE = 9
MIDDLE_TIP = 12
PINKY_KNUCKLE = 17
FINGERTIPS = [8, 12, 16, 20]
PALM = [0, 5, 9, 13, 17]

FIST_REACH = 1.2
INDEX_PINCH_REACH = 1.25
CLEAR_INDEX_REACH = 1.35
MIDDLE_PINCH_REACH = 1.17
OPEN_REACH = 1.4
PALM_WIDTH_TO_LENGTH = 1.6


@dataclass(frozen=True)
class HandObservation:
    image_points: np.ndarray
    world_points: np.ndarray
    handedness: str


@dataclass(frozen=True)
class HandPose:
    anchor: tuple[float, float]
    size: float
    index_ratio: float
    middle_ratio: float
    reach: tuple[float, float, float, float]
    palm_facing_camera: bool
    upright: bool

    @property
    def is_fist(self) -> bool:
        return max(self.reach) < FIST_REACH

    @property
    def is_open_palm(self) -> bool:
        return (
            min(self.reach) > OPEN_REACH
            and self.palm_facing_camera
            and self.upright
            and min(self.index_ratio, self.middle_ratio) > 0.45
        )

    def is_middle_joined(self, limit: float) -> bool:
        return self.middle_ratio < limit and self.reach[1] > MIDDLE_PINCH_REACH

    @property
    def is_index_reaching(self) -> bool:
        return self.reach[0] > INDEX_PINCH_REACH

    @property
    def is_index_clearly_reaching(self) -> bool:
        return self.reach[0] > CLEAR_INDEX_REACH


def describe(hand: HandObservation) -> HandPose | None:
    image, world = hand.image_points, hand.world_points
    length = _distance(image, WRIST, MIDDLE_KNUCKLE)
    width = _distance(image, INDEX_KNUCKLE, PINKY_KNUCKLE)
    size = max(length, PALM_WIDTH_TO_LENGTH * width)
    world_length = _distance(world, WRIST, MIDDLE_KNUCKLE)
    if size < 1e-3 or world_length < 1e-4 or not np.isfinite(image).all():
        return None
    anchor = image[PALM].mean(axis=0)
    return HandPose(
        anchor=(float(anchor[0]), float(anchor[1])),
        size=size,
        index_ratio=_distance(image, THUMB_TIP, INDEX_TIP) / size,
        middle_ratio=_distance(image, THUMB_TIP, MIDDLE_TIP) / size,
        reach=tuple(_distance(world, tip, WRIST) / world_length for tip in FINGERTIPS),
        palm_facing_camera=_palm_faces_camera(image, hand.handedness, size),
        upright=bool(image[WRIST][1] - image[MIDDLE_KNUCKLE][1] > 0.5 * size),
    )


def _distance(points: np.ndarray, first: int, second: int) -> float:
    return float(np.linalg.norm(points[first] - points[second]))


def _palm_faces_camera(image: np.ndarray, handedness: str, size: float) -> bool:
    to_index = image[INDEX_KNUCKLE] - image[WRIST]
    to_pinky = image[PINKY_KNUCKLE] - image[WRIST]
    winding = (to_index[0] * to_pinky[1] - to_index[1] * to_pinky[0]) / size**2
    return bool(winding < -0.2 if handedness == "Right" else winding > 0.2)
