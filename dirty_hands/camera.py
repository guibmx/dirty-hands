import logging
import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np
from cv2_enumerate_cameras import enumerate_cameras

from .settings import Settings

VIRTUAL_CAMERA_HINTS = ("virtual", "phone", "link", "obs", "droidcam", "celular")
FIRST_FRAME_TIMEOUT = 3.0
RETRY_SECONDS = 2.0
MAX_CONSECUTIVE_FAILURES = 15
BACKENDS = {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF}
NATIVE_FORMAT = "nativo"
CLOCK_CORRECTION = 0.1
PERIOD_CORRECTION = 0.02
LARGEST_CLOCK_ERROR = 0.06
SHORTEST_CLOCK_STEP = 0.001

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CameraFrame:
    image: np.ndarray
    time: float
    number: int


@dataclass(frozen=True)
class CameraDevice:
    name: str
    index: int
    backend: int


class FrameClock:
    def __init__(self):
        self._time = None
        self._period = None

    def stamp(self, arrival: float) -> float:
        if self._time is None:
            self._time = arrival
            return arrival
        if self._period is None:
            self._period = arrival - self._time
            self._time = arrival
            return arrival
        expected = self._time + self._period
        error = arrival - expected
        if abs(error) > LARGEST_CLOCK_ERROR:
            self._time = max(arrival, self._time + SHORTEST_CLOCK_STEP)
            return self._time
        self._period += PERIOD_CORRECTION * error
        self._time = expected + CLOCK_CORRECTION * error
        return self._time


def configure(capture: cv2.VideoCapture, settings: Settings) -> None:
    if settings.camera_format != NATIVE_FORMAT:
        capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter.fourcc(*settings.camera_format))
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, settings.camera_width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.camera_height)
    capture.set(cv2.CAP_PROP_FPS, settings.camera_fps)
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if settings.camera_exposure:
        capture.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0)
        capture.set(cv2.CAP_PROP_EXPOSURE, settings.camera_exposure)


def list_cameras() -> list[CameraDevice]:
    return [
        CameraDevice(info.name, info.index, info.backend)
        for backend in BACKENDS.values()
        for info in enumerate_cameras(backend)
    ]


def usable_cameras(
    devices: list[CameraDevice], preferred_name: str, preferred_backend: int = cv2.CAP_DSHOW
) -> list[CameraDevice]:
    def is_preferred(device: CameraDevice) -> bool:
        return preferred_name.lower() in device.name.lower()

    def is_virtual(device: CameraDevice) -> bool:
        return any(hint in device.name.lower() for hint in VIRTUAL_CAMERA_HINTS)

    usable = [device for device in devices if is_preferred(device) or not is_virtual(device)]
    return sorted(
        usable,
        key=lambda device: (
            not is_preferred(device),
            is_virtual(device),
            device.backend != preferred_backend,
        ),
    )


class CameraThread(threading.Thread):
    def __init__(self, settings: Settings):
        super().__init__(name="camera", daemon=True)
        self._settings = settings
        self._stopping = threading.Event()
        self._ready = threading.Condition()
        self._latest = None
        self.description = "Procurando câmera"
        self.is_connected = False

    def stop(self) -> None:
        self._stopping.set()

    def wait_for_frame(self, after: int, timeout: float) -> CameraFrame | None:
        with self._ready:
            self._ready.wait_for(
                lambda: self._latest is not None and self._latest.number > after, timeout
            )
            latest = self._latest
        return latest if latest is not None and latest.number > after else None

    def run(self) -> None:
        number = 0
        while not self._stopping.is_set():
            try:
                capture = self._open_best_camera()
                if capture is None:
                    self.is_connected = False
                    self.description = "Nenhuma câmera USB disponível. Outro programa está usando?"
                    self._stopping.wait(RETRY_SECONDS)
                    continue
                number = self._stream(capture, number)
            except Exception:
                log.exception("Falha na câmera")
                self._stopping.wait(RETRY_SECONDS)

    def _stream(self, capture: cv2.VideoCapture, number: int) -> int:
        self.is_connected = True
        failures = 0
        clock = FrameClock()
        try:
            while not self._stopping.is_set() and failures < MAX_CONSECUTIVE_FAILURES:
                captured, image = capture.read()
                if not captured:
                    failures += 1
                    time.sleep(0.02)
                    continue
                arrival = time.perf_counter()
                failures = 0
                number += 1
                with self._ready:
                    self._latest = CameraFrame(image, clock.stamp(arrival), number)
                    self._ready.notify_all()
        finally:
            capture.release()
            self.is_connected = False
            self.description = "Câmera desconectada"
        return number

    def _open_best_camera(self) -> cv2.VideoCapture | None:
        backend = BACKENDS.get(self._settings.camera_backend, cv2.CAP_DSHOW)
        for device in usable_cameras(list_cameras(), self._settings.camera_name, backend):
            if self._stopping.is_set():
                return None
            capture = self._open(device)
            if capture is not None:
                self.description = device.name
                log.info(
                    "Câmera %s aberta em %dx%d a %.0f fps",
                    device.name,
                    capture.get(cv2.CAP_PROP_FRAME_WIDTH),
                    capture.get(cv2.CAP_PROP_FRAME_HEIGHT),
                    capture.get(cv2.CAP_PROP_FPS),
                )
                return capture
        return None

    def _open(self, device: CameraDevice) -> cv2.VideoCapture | None:
        capture = cv2.VideoCapture(device.index, device.backend)
        if capture.isOpened():
            configure(capture, self._settings)
            deadline = time.perf_counter() + FIRST_FRAME_TIMEOUT
            while time.perf_counter() < deadline and not self._stopping.is_set():
                if capture.read()[0]:
                    return capture
                time.sleep(0.05)
        log.warning("Câmera %s não entregou imagem", device.name)
        capture.release()
        return None
