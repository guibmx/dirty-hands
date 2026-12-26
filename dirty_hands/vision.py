import json
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .calibration import Calibration
from .camera import CameraThread
from .gestures import GestureEngine, Status
from .hand import HandObservation, HandPose, describe
from .output import OutputThread
from .settings import Settings, save_settings
from .tracker import HandTracker

FRAME_WAIT_SECONDS = 0.1
RATE_WINDOW = 45
PREVIEW_SIZE = (352, 198)
PREVIEW_INTERVAL = 1 / 12
MESSAGE_SECONDS = 5.0

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Snapshot:
    status: Status = Status()
    message: str = ""
    is_paused: bool = False
    is_hand_visible: bool = False
    frames_per_second: float = 0.0
    latency_ms: float = 0.0
    preview: np.ndarray | None = None
    hand_points: np.ndarray | None = None


def preview_margin(image: np.ndarray) -> int:
    height, width = image.shape[:2]
    return (PREVIEW_SIZE[0] - round(PREVIEW_SIZE[1] * width / height)) // 2


def fit_preview(image: np.ndarray) -> np.ndarray:
    margin = max(0, preview_margin(image))
    inner = (PREVIEW_SIZE[0] - 2 * margin, PREVIEW_SIZE[1])
    small = cv2.resize(image, inner, interpolation=cv2.INTER_AREA)
    return cv2.copyMakeBorder(small, 0, 0, margin, margin, cv2.BORDER_CONSTANT)


class VisionThread(threading.Thread):
    def __init__(
        self,
        settings: Settings,
        camera: CameraThread,
        output: OutputThread,
        recording_path: Path | None = None,
    ):
        super().__init__(name="vision", daemon=True)
        self._settings = settings
        self._camera = camera
        self._output = output
        self._recording_path = recording_path
        self._engine = GestureEngine(settings)
        self._stopping = threading.Event()
        self._paused = threading.Event()
        self._calibration_requested = threading.Event()
        self._requested_settings = None
        self._calibration = None
        self._message = ""
        self._message_until = 0.0
        self._arrivals = deque(maxlen=RATE_WINDOW)
        self._latencies = deque(maxlen=RATE_WINDOW)
        self._preview = None
        self._preview_at = 0.0
        self._preview_margin = 0
        self.failure = None
        self.snapshot = Snapshot()

    @property
    def settings(self) -> Settings:
        return self._settings

    def stop(self) -> None:
        self._stopping.set()

    def toggle_pause(self) -> None:
        if self._paused.is_set():
            self._paused.clear()
        else:
            self._paused.set()

    def request_calibration(self) -> None:
        self._calibration_requested.set()

    def request_settings(self, settings: Settings) -> None:
        self._requested_settings = settings

    def run(self) -> None:
        try:
            tracker = HandTracker()
            try:
                self._loop(tracker)
            finally:
                tracker.close()
        except Exception as error:
            log.exception("Falha no rastreamento da mão")
            self.failure = str(error) or type(error).__name__
        finally:
            self._output.submit(self._engine.disengage())

    def _loop(self, tracker: HandTracker) -> None:
        number = 0
        recording = self._recording_path and self._recording_path.open("a", encoding="utf-8")
        try:
            while not self._stopping.is_set():
                self._apply_requests()
                frame = self._camera.wait_for_frame(number, FRAME_WAIT_SECONDS)
                if frame is None:
                    self._advance(None, time.perf_counter())
                    self._publish(None, time.perf_counter())
                    continue
                number = frame.number
                image = cv2.flip(frame.image, 1)
                hand = tracker.track(image, frame.time)
                pose = describe(hand) if hand is not None else None
                self._advance(pose, frame.time)
                if recording and hand is not None:
                    self._record(recording, hand, frame.time)
                self._measure(frame.time)
                self._update_preview(image, frame.time)
                self._publish(hand, frame.time)
        finally:
            if recording:
                recording.close()

    def _apply_requests(self) -> None:
        requested, self._requested_settings = self._requested_settings, None
        if requested is not None:
            self._settings = requested
            self._engine.update_settings(requested)
        if self._calibration_requested.is_set():
            self._calibration_requested.clear()
            self._output.submit(self._engine.disengage())
            self._calibration = Calibration(time.perf_counter())
        if self._output.interrupted.is_set():
            self._output.interrupted.clear()
            self._output.submit(self._engine.disengage())

    def _advance(self, pose: HandPose | None, now: float) -> None:
        if self._calibration is not None:
            self._calibrate(pose, now)
            return
        if self._paused.is_set():
            self._output.submit(self._engine.disengage())
            return
        self._output.submit(self._engine.step(pose, now))

    def _calibrate(self, pose: HandPose | None, now: float) -> None:
        self._calibration.add(pose, now)
        self._say(self._calibration.instruction(now), now)
        if not self._calibration.is_finished:
            return
        self._settings, result = self._calibration.apply_to(self._settings)
        self._calibration = None
        self._engine.update_settings(self._settings)
        self._say(result, now)
        log.info("%s: %s", result, self._settings)
        try:
            save_settings(self._settings)
        except OSError:
            log.exception("Não foi possível salvar a calibração")
            self._say("Calibração aplicada, mas não foi salva", now)

    def _say(self, message: str, now: float) -> None:
        self._message, self._message_until = message, now + MESSAGE_SECONDS

    def _measure(self, captured_at: float) -> None:
        self._arrivals.append(captured_at)
        self._latencies.append((time.perf_counter() - captured_at) * 1000)

    def _update_preview(self, image: np.ndarray, now: float) -> None:
        if now - self._preview_at >= PREVIEW_INTERVAL:
            self._preview = fit_preview(image)
            self._preview_margin = preview_margin(image)
            self._preview_at = now

    def _publish(self, hand: HandObservation | None, now: float) -> None:
        points = None
        if hand is not None and self._preview is not None:
            points = hand.image_points * PREVIEW_SIZE[1] + (self._preview_margin, 0)
        self.snapshot = Snapshot(
            status=self._engine.status(now),
            message=self._message if now < self._message_until else "",
            is_paused=self._paused.is_set(),
            is_hand_visible=hand is not None,
            frames_per_second=self._frames_per_second(),
            latency_ms=float(np.median(self._latencies)) if self._latencies else 0.0,
            preview=self._preview,
            hand_points=points,
        )

    def _frames_per_second(self) -> float:
        if len(self._arrivals) < 2:
            return 0.0
        return (len(self._arrivals) - 1) / max(self._arrivals[-1] - self._arrivals[0], 1e-3)

    def _record(self, recording, hand: HandObservation, now: float) -> None:
        sample = {
            "t": round(now, 4),
            "state": self._engine.state.name,
            "hand": hand.handedness,
            "image": hand.image_points.round(5).tolist(),
            "world": hand.world_points.round(5).tolist(),
        }
        recording.write(json.dumps(sample) + "\n")
