import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

import cv2
import numpy as np

from .camera import BACKENDS, NATIVE_FORMAT, configure, list_cameras, usable_cameras
from .settings import Settings

WARM_UP_SECONDS = 1.2
MEASURE_SECONDS = 1.8
OPEN_TIMEOUT = 5.0
SATISFYING_FPS = 28
MIN_BRIGHTNESS = 55
FPS_TOLERANCE = 1.5
MANUAL_EXPOSURES = (-5.0, -6.0)
MODES = (
    ("dshow", "MJPG", 1280, 720, 30),
    ("dshow", "MJPG", 1280, 720, 60),
    ("dshow", "MJPG", 640, 480, 30),
    ("dshow", "MJPG", 640, 480, 60),
    ("dshow", NATIVE_FORMAT, 640, 480, 30),
    ("msmf", "MJPG", 1280, 720, 30),
    ("msmf", "MJPG", 640, 480, 30),
    ("msmf", NATIVE_FORMAT, 640, 480, 30),
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Measurement:
    backend: str
    image_format: str
    width: int
    height: int
    requested_fps: int
    exposure: float
    fps: float
    brightness: float

    def __str__(self) -> str:
        exposure = f"exposição {self.exposure:.0f}" if self.exposure else "exposição automática"
        size = f"{self.width}x{self.height}"
        return (
            f"{self.fps:.1f} fps: {self.backend} {self.image_format} {size}, "
            f"pedindo {self.requested_fps}, {exposure}, brilho {self.brightness:.0f}"
        )

    def apply_to(self, settings: Settings) -> Settings:
        return replace(
            settings,
            camera_backend=self.backend,
            camera_format=self.image_format,
            camera_width=self.width,
            camera_height=self.height,
            camera_fps=self.requested_fps,
            camera_exposure=self.exposure,
        )


def find_fastest_mode(settings: Settings, report: Callable[[str], None]) -> Measurement | None:
    found = []

    def measure(backend, image_format, width, height, fps, exposure=0.0) -> None:
        measurement = _measure(settings, backend, image_format, width, height, fps, exposure)
        if measurement is not None:
            found.append(measurement)
            log.info("Teste: %s", measurement)
            report(str(measurement))

    for mode in MODES:
        measure(*mode)
    best = choose(found)
    if best is not None and best.fps < SATISFYING_FPS:
        for exposure in MANUAL_EXPOSURES:
            measure("dshow", "MJPG", best.width, best.height, 30, exposure)
        _restore_automatic_exposure(settings)
    return choose(found)


def choose(measurements: list[Measurement]) -> Measurement | None:
    usable = [
        item for item in measurements if not item.exposure or item.brightness > MIN_BRIGHTNESS
    ]
    if not usable:
        return None
    fastest = max(item.fps for item in usable)
    close = [item for item in usable if item.fps >= fastest - FPS_TOLERANCE]
    return max(close, key=lambda item: (not item.exposure, item.height, item.fps))


def _open(settings: Settings) -> cv2.VideoCapture | None:
    backend = BACKENDS[settings.camera_backend]
    devices = [device for device in list_cameras() if device.backend == backend]
    for device in usable_cameras(devices, settings.camera_name, backend):
        capture = cv2.VideoCapture(device.index, device.backend)
        if capture.isOpened():
            configure(capture, settings)
            return capture
        capture.release()
    return None


def _measure(settings, backend, image_format, width, height, fps, exposure) -> Measurement | None:
    wanted = replace(
        settings,
        camera_backend=backend,
        camera_format=image_format,
        camera_width=width,
        camera_height=height,
        camera_fps=fps,
        camera_exposure=exposure,
    )
    capture = _open(wanted)
    if capture is None:
        return None
    try:
        arrivals, image = _read_frames(capture)
    finally:
        capture.release()
    if len(arrivals) < 5:
        return None
    rate = (len(arrivals) - 1) / (arrivals[-1] - arrivals[0])
    height, width = image.shape[:2]
    brightness = float(np.mean(image[::8, ::8]))
    return Measurement(backend, image_format, width, height, fps, exposure, rate, brightness)


def _read_frames(capture: cv2.VideoCapture) -> tuple[list[float], np.ndarray | None]:
    arrivals, image = [], None
    started = time.perf_counter()
    first = None
    while True:
        captured, frame = capture.read()
        now = time.perf_counter()
        if captured:
            image = frame
            first = first or now
            if now - first > WARM_UP_SECONDS:
                arrivals.append(now)
        else:
            time.sleep(0.02)
        if first is None and now - started > OPEN_TIMEOUT:
            return arrivals, image
        if first is not None and now - first > WARM_UP_SECONDS + MEASURE_SECONDS:
            return arrivals, image


def _restore_automatic_exposure(settings: Settings) -> None:
    capture = _open(replace(settings, camera_backend="dshow", camera_exposure=0.0))
    if capture is not None:
        capture.set(cv2.CAP_PROP_AUTO_EXPOSURE, 1)
        capture.read()
        capture.release()
