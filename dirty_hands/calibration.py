from dataclasses import dataclass, replace

import numpy as np

from .hand import HandPose
from .settings import Settings

PREPARE_SECONDS = 3.0
RECORD_SECONDS = 7.0
MIN_SAMPLES = 40
MIN_RATIO_RANGE = 0.3
PRESS_FRACTION = 0.3
RELEASE_FRACTION = 0.55
PRESS_LIMITS = (0.18, 0.35)
RELEASE_LIMITS = (0.34, 0.6)


@dataclass(frozen=True)
class CalibrationStep:
    finger: str
    instruction: str


STEPS = (
    CalibrationStep("index", "Abra e feche a pinça: polegar + INDICADOR"),
    CalibrationStep("middle", "Abra e feche a pinça: polegar + INDICADOR + MÉDIO juntos"),
)


@dataclass(frozen=True)
class Thresholds:
    press: float
    release: float


def thresholds_from(ratios: list[float]) -> Thresholds | None:
    if len(ratios) < MIN_SAMPLES:
        return None
    closed, opened = np.percentile(ratios, [10, 90])
    if opened - closed < MIN_RATIO_RANGE:
        return None
    span = opened - closed
    press = float(np.clip(closed + PRESS_FRACTION * span, *PRESS_LIMITS))
    release = float(np.clip(closed + RELEASE_FRACTION * span, *RELEASE_LIMITS))
    return Thresholds(round(press, 3), round(max(release, press + 0.1), 3))


class Calibration:
    def __init__(self, started_at: float):
        self._step_started_at = started_at
        self._step_number = 0
        self._ratios = {step.finger: [] for step in STEPS}

    @property
    def is_finished(self) -> bool:
        return self._step_number >= len(STEPS)

    def add(self, pose: HandPose | None, time: float) -> None:
        if self.is_finished:
            return
        elapsed = time - self._step_started_at
        if elapsed >= PREPARE_SECONDS + RECORD_SECONDS:
            self._step_number += 1
            self._step_started_at = time
        elif elapsed >= PREPARE_SECONDS and pose is not None:
            finger = STEPS[self._step_number].finger
            ratio = pose.index_ratio if finger == "index" else pose.middle_ratio
            self._ratios[finger].append(ratio)

    def instruction(self, time: float) -> str:
        if self.is_finished:
            return "Calibração concluída"
        elapsed = time - self._step_started_at
        text = STEPS[self._step_number].instruction
        if elapsed < PREPARE_SECONDS:
            return f"Prepare-se ({PREPARE_SECONDS - elapsed:.0f})\n{text}"
        return f"Agora, várias vezes ({PREPARE_SECONDS + RECORD_SECONDS - elapsed:.0f})\n{text}"

    def apply_to(self, settings: Settings) -> tuple[Settings, str]:
        index = thresholds_from(self._ratios["index"])
        middle = thresholds_from(self._ratios["middle"])
        if index is not None:
            settings = replace(settings, index_press=index.press, index_release=index.release)
        if middle is not None:
            settings = replace(settings, middle_press=middle.press, middle_release=middle.release)
        failed = [name for name, found in (("indicador", index), ("médio", middle)) if not found]
        if failed:
            return settings, f"Não deu para calibrar: {' e '.join(failed)}. Tente de novo."
        return settings, "Calibração salva"
