from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

from .hand import HandObservation

MODEL_PATH = Path(__file__).parent / "assets" / "hand_landmarker.task"


class HandTracker:
    def __init__(self):
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=MODEL_PATH.read_bytes()),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.6,
            min_hand_presence_confidence=0.6,
            min_tracking_confidence=0.6,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)
        self._last_timestamp = -1

    def track(self, mirrored_bgr: np.ndarray, time: float) -> HandObservation | None:
        rgb = cv2.cvtColor(mirrored_bgr, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        timestamp = max(int(time * 1000), self._last_timestamp + 1)
        self._last_timestamp = timestamp
        result = self._landmarker.detect_for_video(image, timestamp)
        if not result.hand_landmarks:
            return None
        height, width = mirrored_bgr.shape[:2]
        aspect = width / height
        return HandObservation(
            image_points=np.array([(p.x * aspect, p.y) for p in result.hand_landmarks[0]]),
            world_points=np.array([(p.x, p.y, p.z) for p in result.hand_world_landmarks[0]]),
            handedness=result.handedness[0][0].category_name,
        )

    def close(self) -> None:
        self._landmarker.close()
