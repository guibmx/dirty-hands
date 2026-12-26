import time

from dirty_hands.events import Engaged, LeftButton
from dirty_hands.output import OutputThread

from .test_motion import FakeDesktop


def test_stopping_the_output_releases_the_button():
    desktop = FakeDesktop()
    output = OutputThread(desktop)
    output.start()
    output.submit([Engaged(), LeftButton(True)])
    time.sleep(0.1)
    output.stop()
    output.join(1)
    assert [action[1] for action in desktop.actions if action[0] == "left"] == [True, False]


def test_a_desktop_failure_is_reported():
    desktop = FakeDesktop()
    output = OutputThread(desktop)
    desktop.is_typing = None
    output.start()
    output.submit([Engaged()])
    output.join(1)
    assert not output.is_alive()
    assert output.interrupted.is_set()
