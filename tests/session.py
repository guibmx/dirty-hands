import numpy as np

from dirty_hands.events import Engaged
from dirty_hands.gestures import GestureEngine, State
from dirty_hands.settings import Settings

from .simulated_hand import pose


class Session:
    def __init__(self, fps: float = 30, noise: float = 0.0, settings: Settings | None = None):
        self.engine = GestureEngine(settings or Settings())
        self.interval = 1 / fps
        self.noise = noise
        self.random = np.random.default_rng(1)
        self.time = 100.0
        self.x, self.y = 0.9, 0.5
        self.events = []

    def show(self, gesture, seconds, dx=0.0, dy=0.0, closure=(1.0, 1.0), **options) -> list:
        frames = max(1, round(seconds / self.interval))
        produced = []
        start_x, start_y = self.x, self.y
        for frame in range(1, frames + 1):
            progress = frame / frames
            self.x, self.y = start_x + dx * progress, start_y + dy * progress
            amount = closure[0] + (closure[1] - closure[0]) * progress
            hand = pose(
                gesture,
                self.x,
                self.y,
                amount,
                noise=self.noise,
                random=self.random,
                **options,
            )
            self.time += self.interval
            produced += self.engine.step(hand, self.time)
        self.events += produced
        return produced

    def hide(self, seconds) -> list:
        produced = []
        for _ in range(round(seconds / self.interval)):
            self.time += self.interval
            produced += self.engine.step(None, self.time)
        self.events += produced
        return produced

    def engage(self) -> None:
        assert Engaged() in self.show("open", 0.8)
        assert self.engine.state is State.POINT

    def pinch(self, finger="index", hold=0.1, dx=0.0, dy=0.0) -> list:
        gesture = f"{finger} pinch"
        closing = self.show(gesture, 0.2, closure=(0.0, 1.0))
        holding = self.show(gesture, hold, dx=dx, dy=dy)
        return closing + holding + self.show(gesture, 0.2, closure=(1.0, 0.0))
