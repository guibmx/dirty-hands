import json
from dataclasses import replace

from dirty_hands.calibration import (
    PREPARE_SECONDS,
    RECORD_SECONDS,
    Calibration,
    thresholds_from,
)
from dirty_hands.settings import Settings, load_settings, save_settings

from .simulated_hand import pose


def test_round_trip(tmp_path):
    path = tmp_path / "nested" / "settings.json"
    changed = replace(Settings(), pointer_speed=1.7, camera_name="logitech")
    save_settings(changed, path)
    assert load_settings(path) == changed
    assert len(json.loads(path.read_text())) == 2


def test_bad_values_fall_back_to_defaults(tmp_path):
    path = tmp_path / "settings.json"
    assert load_settings(path) == Settings()
    path.write_text("{oops")
    assert load_settings(path) == Settings()
    path.write_text("[]")
    assert load_settings(path) == Settings()
    path.write_text('{"pointer_speed": -3, "index_press": "x", "unknown": 1, "slow_gain": 300}')
    assert load_settings(path) == replace(Settings(), slow_gain=300.0)


def test_thresholds_need_a_real_pinch():
    assert thresholds_from([0.2, 0.9] * 5) is None
    assert thresholds_from([0.7] * 100) is None


def test_barely_opening_between_pinches_is_enough():
    found = thresholds_from([0.15, 0.2, 0.3, 0.35] * 25)
    assert 0.25 <= found.press <= 0.35
    assert found.release >= 0.42


def test_calibration_never_makes_the_pinch_easy_to_drop():
    found = thresholds_from([0.11, 0.55] * 50)
    assert found.press >= 0.25
    assert found.release >= 0.42


def test_full_calibration_updates_both_fingers():
    calibration, time = Calibration(0.0), 0.0
    for finger in ("index", "middle"):
        while time < (1 if finger == "index" else 2) * (PREPARE_SECONDS + RECORD_SECONDS):
            time += 1 / 30
            closure = abs((time % 1) * 2 - 1)
            calibration.add(pose(f"{finger} pinch", closure=closure), time)
    while not calibration.is_finished:
        time += 1 / 30
        calibration.add(None, time)
    settings, message = calibration.apply_to(Settings())
    assert message == "Calibração salva"
    assert settings.index_press < settings.index_release
    assert settings.middle_press < settings.middle_release


def test_failed_calibration_explains_why_and_keeps_the_settings():
    calibration, time = Calibration(0.0), 0.0
    while not calibration.is_finished:
        time += 1 / 30
        calibration.add(None, time)
    settings, message = calibration.apply_to(Settings())
    assert settings == Settings()
    assert "quase não vi a mão" in message
