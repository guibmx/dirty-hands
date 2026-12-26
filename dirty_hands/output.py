import logging
import queue
import threading
import time

from .events import Event
from .motion import Desktop, MotionDriver

TICK_SECONDS = 1 / 120
LONGEST_TICK = 0.05

log = logging.getLogger(__name__)


class OutputThread(threading.Thread):
    def __init__(self, desktop: Desktop):
        super().__init__(name="output", daemon=True)
        self._driver = MotionDriver(desktop)
        self._events = queue.SimpleQueue()
        self._stopping = threading.Event()
        self._heartbeat = time.perf_counter()
        self.interrupted = threading.Event()

    def submit(self, events: list[Event]) -> None:
        self._heartbeat = time.perf_counter()
        for event in events:
            self._events.put(event)

    def stop(self) -> None:
        self._stopping.set()

    def run(self) -> None:
        try:
            self._loop()
        except Exception:
            log.exception("Falha ao controlar o mouse")
        finally:
            self._driver.release()
            self.interrupted.set()

    def _loop(self) -> None:
        previous = time.perf_counter()
        while not self._stopping.is_set():
            time.sleep(TICK_SECONDS)
            now = time.perf_counter()
            self._driver.heartbeat(self._heartbeat)
            self._drain(now)
            if self._driver.tick(now, min(now - previous, LONGEST_TICK)):
                self.interrupted.set()
            previous = now

    def _drain(self, now: float) -> None:
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                return
            self._driver.handle(event, now)
