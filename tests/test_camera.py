import numpy as np

from dirty_hands.camera import CameraDevice, FrameClock, usable_cameras
from dirty_hands.camera_test import Measurement, choose


def test_named_camera_comes_first_and_virtual_ones_are_never_a_fallback():
    names = ["Windows Virtual Camera", "Phone Link", "Integrated Webcam", "USB Camera"]
    devices = [CameraDevice(name, number, 0) for number, name in enumerate(names)]
    ranked = [device.name for device in usable_cameras(devices, "usb")]
    assert ranked == ["USB Camera", "Integrated Webcam"]
    assert usable_cameras(devices, "phone")[0].name == "Phone Link"


def test_clock_removes_timer_jitter_from_a_steady_camera():
    clock, arrival, stamps = FrameClock(), 10.0, []
    for number in range(200):
        arrival += 0.032 if number % 2 else 0.048
        stamps.append(clock.stamp(arrival))
    gaps = np.diff(stamps[60:])
    assert np.ptp(gaps) < 0.003
    assert abs(gaps.mean() - 0.04) < 0.0005
    assert abs(stamps[-1] - arrival) < 0.02


def test_clock_follows_pauses_and_always_moves_forward():
    clock = FrameClock()
    random = np.random.default_rng(2)
    arrivals = np.cumsum(random.choice([0.016, 0.033, 0.04, 0.066, 0.5], 500))
    stamps = [clock.stamp(float(arrival)) for arrival in arrivals]
    assert min(np.diff(stamps)) > 0
    assert max(abs(np.array(stamps) - arrivals)) < 0.1


def measurement(fps, height=720, exposure=0.0, brightness=120.0):
    return Measurement("dshow", "MJPG", 1280, height, 30, exposure, fps, brightness)


def test_chooses_speed_then_resolution_and_avoids_dark_images():
    assert choose([measurement(25), measurement(30, 480)]).height == 480
    assert choose([measurement(30), measurement(30.5, 480)]).height == 720
    assert choose([measurement(25), measurement(30, exposure=-6.0, brightness=20)]).fps == 25
    assert choose([measurement(25), measurement(30, exposure=-6.0)]).exposure == -6.0
    assert choose([]) is None
