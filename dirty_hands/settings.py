import json
import logging
import math
import os
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    camera_name: str = "usb"
    camera_width: int = 1280
    camera_height: int = 720
    camera_fps: int = 30
    camera_backend: str = "dshow"
    camera_format: str = "MJPG"
    camera_exposure: float = 0.0

    pointer_speed: float = 1.0
    slow_gain: float = 250.0
    fast_gain: float = 1200.0
    slow_hand_speed: float = 0.35
    fast_hand_speed: float = 3.2
    filter_min_cutoff: float = 1.5
    filter_beta: float = 12.0
    filter_derivative_cutoff: float = 3.0

    index_press: float = 0.28
    index_release: float = 0.42
    middle_press: float = 0.30
    middle_release: float = 0.45

    engage_seconds: float = 0.5
    clutch_timeout_seconds: float = 4.0
    lost_release_seconds: float = 0.3
    lost_idle_seconds: float = 1.5
    drag_threshold: float = 0.16
    scroll_threshold: float = 0.12
    page_threshold: float = 0.45
    right_click_seconds: float = 0.45
    scroll_gain: float = 900.0


def data_directory() -> Path:
    base = os.environ.get("APPDATA")
    return Path(base) / "dirty-hands" if base else Path.home() / ".dirty-hands"


def settings_path() -> Path:
    return data_directory() / "settings.json"


def load_settings(path: Path | None = None) -> Settings:
    path = path or settings_path()
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError):
        log.exception("Configuração ilegível em %s; usando valores padrão", path)
        return Settings()
    if not isinstance(stored, dict):
        log.error("Configuração inválida em %s; usando valores padrão", path)
        return Settings()
    return replace(Settings(), **_valid_values(stored))


def save_settings(settings: Settings, path: Path | None = None) -> None:
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    defaults = asdict(Settings())
    changed = {name: value for name, value in asdict(settings).items() if value != defaults[name]}
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(changed, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def _valid_values(stored: dict) -> dict:
    valid = {}
    for field in fields(Settings):
        if field.name not in stored:
            continue
        value = stored[field.name]
        if field.type is str and isinstance(value, str):
            valid[field.name] = value
        elif field.name == "camera_exposure" and _is_number(value):
            valid[field.name] = float(value)
        elif field.type is not str and _is_number(value) and 0 < value < 1e6:
            valid[field.name] = field.type(value)
        else:
            log.warning("Valor ignorado em %s: %r", field.name, value)
    return valid


def _is_number(value) -> bool:
    is_numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
    return is_numeric and math.isfinite(value)
