import numpy as np

from dirty_hands.hand import HandObservation, describe

KNUCKLES = {5: (-25, 90, 0), 9: (0, 95, 0), 13: (20, 88, 0), 17: (38, 78, 0)}
BONES = {5: (43, 25, 18), 9: (47, 29, 19), 13: (43, 27, 19), 17: (34, 20, 17)}
SPREAD = (8, 0, -6, -14)
CAMERA_DISTANCE = 600

STRAIGHT = (5, 5, 5)
RELAXED = (30, 40, 22)
CURLED = (85, 100, 55)
INDEX_PINCH = (45, 50, 20)
MIDDLE_PINCH = (55, 48, 20)

FINGERS = {
    "open": [STRAIGHT] * 4,
    "relaxed": [RELAXED] * 4,
    "fist": [CURLED] * 4,
    "pointing": [STRAIGHT, CURLED, CURLED, CURLED],
    "index pinch": [INDEX_PINCH, RELAXED, RELAXED, RELAXED],
    "pointing pinch": [INDEX_PINCH, CURLED, CURLED, CURLED],
    "joined pinch": [INDEX_PINCH, MIDDLE_PINCH, RELAXED, RELAXED],
    "middle pinch": [(15, 20, 10), MIDDLE_PINCH, RELAXED, RELAXED],
}
OPEN_THUMB = np.array((-85, 85, 10), float)
FIST_THUMB = np.array((-5, 88, 48), float)


def hand_points(gesture: str, closure: float = 1.0) -> np.ndarray:
    start = [STRAIGHT, CURLED, CURLED, CURLED] if gesture == "pointing pinch" else [RELAXED] * 4
    opened, closed = np.array(start, float), np.array(FINGERS[gesture], float)
    angles = opened + _finger_closures(gesture, closure)[:, None] * (closed - opened)
    points = np.zeros((21, 3))
    for knuckle, bend, spread in zip(KNUCKLES, angles, SPREAD, strict=True):
        points[knuckle : knuckle + 4] = _finger(knuckle, bend, spread)
    points[1], points[2] = (-28, 22, 8), (-45, 48, 18)
    points[4] = _thumb_tip(gesture, points, closure)
    points[3] = (points[2] + points[4]) / 2
    return points


def pose(
    gesture: str,
    x: float = 0.9,
    y: float = 0.5,
    closure: float = 1.0,
    scale: float = 0.0029,
    noise: float = 0.0,
    palm: bool = True,
    random: np.random.Generator | None = None,
):
    points = hand_points(gesture, closure)
    depth = CAMERA_DISTANCE - points[:, 2]
    flat = points[:, :2] * (CAMERA_DISTANCE / depth)[:, None] * scale
    flat[:, 1] *= -1
    image = flat - flat[[0, 5, 9, 13, 17]].mean(axis=0) + (x, y)
    if noise:
        image = image + random.normal(0, noise, image.shape)
    return describe(HandObservation(image, points / 1000, "Left" if palm else "Right"))


def _finger(knuckle, bend, spread) -> list:
    joint = np.array(KNUCKLES[knuckle], float)
    joints, angle = [joint], 0.0
    for length, flexion in zip(BONES[knuckle], bend, strict=True):
        angle += np.radians(flexion)
        sideways = np.radians(spread)
        direction = (
            np.sin(sideways) * np.cos(angle),
            np.cos(sideways) * np.cos(angle),
            np.sin(angle),
        )
        joints.append(joints[-1] + length * np.array(direction))
    return joints


def _finger_closures(gesture, closure) -> np.ndarray:
    if "pinch" in gesture:
        return np.full(4, closure)
    if gesture != "fist":
        return np.ones(4)
    return np.clip(closure * 1.5 - np.array((0.5, 0.3, 0.15, 0.0)), 0, 1)


def _thumb_tip(gesture, points, closure) -> np.ndarray:
    if gesture == "fist":
        return OPEN_THUMB + closure * (FIST_THUMB - OPEN_THUMB)
    if "pinch" not in gesture:
        return OPEN_THUMB
    tips = {"middle pinch": [12], "joined pinch": [8, 12]}.get(gesture, [8])
    tip = points[tips].mean(axis=0)
    return OPEN_THUMB + closure * (tip + np.array((-6, -6, 8)) - OPEN_THUMB)
