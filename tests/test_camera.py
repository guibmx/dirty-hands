from dirty_hands.camera import CameraDevice, usable_cameras


def test_named_camera_comes_first_and_virtual_ones_are_never_a_fallback():
    names = ["Windows Virtual Camera", "Phone Link", "Integrated Webcam", "USB Camera"]
    devices = [CameraDevice(name, number, 0) for number, name in enumerate(names)]
    ranked = [device.name for device in usable_cameras(devices, "usb")]
    assert ranked == ["USB Camera", "Integrated Webcam"]
    assert usable_cameras(devices, "phone")[0].name == "Phone Link"
