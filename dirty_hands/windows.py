import ctypes
from ctypes import wintypes

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSE_MOVE = 0x0001
MOUSE_LEFT_DOWN = 0x0002
MOUSE_LEFT_UP = 0x0004
MOUSE_RIGHT_DOWN = 0x0008
MOUSE_RIGHT_UP = 0x0010
MOUSE_WHEEL = 0x0800
MOUSE_VIRTUAL_DESK = 0x4000
MOUSE_ABSOLUTE = 0x8000
KEY_EXTENDED = 0x0001
KEY_UP = 0x0002

VIRTUAL_LEFT, VIRTUAL_TOP, VIRTUAL_WIDTH, VIRTUAL_HEIGHT = 76, 77, 78, 79
PRIMARY_HEIGHT = 1
SWAPPED_BUTTONS = 23

VK_CONTROL, VK_ALT, VK_LEFT, VK_RIGHT, VK_G = 0x11, 0x12, 0x25, 0x27, 0x47
TYPING_KEYS = [key for key in range(0x08, 0xFF) if key not in (VK_LEFT, VK_RIGHT)]

EXTENDED_STYLE = -20
STYLE_LAYERED = 0x00080000
STYLE_CLICK_THROUGH = 0x00000020
STYLE_NO_ACTIVATE = 0x08000000
STYLE_TOOL_WINDOW = 0x00000080
ROOT_WINDOW = 2
PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
SYNCHRONIZE_ALREADY_EXISTS = 183


class MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("data", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("extra", ctypes.c_size_t),
    ]


class KeyboardInput(ctypes.Structure):
    _fields_ = [
        ("key", wintypes.WORD),
        ("scan", wintypes.WORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("extra", ctypes.c_size_t),
    ]


class InputPayload(ctypes.Union):
    _fields_ = [("mouse", MouseInput), ("keyboard", KeyboardInput)]


class Input(ctypes.Structure):
    _fields_ = [("kind", wintypes.DWORD), ("payload", InputPayload)]


user32 = ctypes.WinDLL("user32", use_last_error=True)
winmm = ctypes.WinDLL("winmm")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

MonitorCallback = ctypes.WINFUNCTYPE(
    wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
)

user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.EnumDisplayMonitors.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    MonitorCallback,
    wintypes.LPARAM,
]
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE


def enable_dpi_awareness() -> None:
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)
    except AttributeError:
        user32.SetProcessDPIAware()


def request_precise_timers() -> None:
    winmm.timeBeginPeriod(1)


def acquire_single_instance() -> int | None:
    handle = kernel32.CreateMutexW(None, False, "DirtyHandsSingleInstance")
    return None if ctypes.get_last_error() == SYNCHRONIZE_ALREADY_EXISTS else handle


def make_click_through(window_id: int) -> None:
    window = user32.GetAncestor(window_id, ROOT_WINDOW) or window_id
    style = user32.GetWindowLongPtrW(window, EXTENDED_STYLE)
    style |= STYLE_LAYERED | STYLE_CLICK_THROUGH | STYLE_NO_ACTIVATE | STYLE_TOOL_WINDOW
    user32.SetWindowLongPtrW(window, EXTENDED_STYLE, style)


def is_key_down(key: int) -> bool:
    return bool(user32.GetAsyncKeyState(key) & 0x8000)


def is_pause_hotkey_down() -> bool:
    return is_key_down(VK_CONTROL) and is_key_down(VK_ALT) and is_key_down(VK_G)


class WindowsDesktop:
    def __init__(self):
        self.refresh_monitors()

    def refresh_monitors(self) -> None:
        self._monitors = _monitor_rectangles()

    def cursor(self) -> tuple[int, int] | None:
        point = wintypes.POINT()
        return (point.x, point.y) if user32.GetCursorPos(ctypes.byref(point)) else None

    def clamp(self, x: float, y: float) -> tuple[float, float]:
        candidates = [
            (min(max(x, left), right - 1.0), min(max(y, top), bottom - 1.0))
            for left, top, right, bottom in self._monitors
        ]
        if not candidates:
            return x, y
        return min(candidates, key=lambda point: (point[0] - x) ** 2 + (point[1] - y) ** 2)

    def primary_height(self) -> int:
        return user32.GetSystemMetrics(PRIMARY_HEIGHT)

    def move(self, x: int, y: int) -> None:
        left = user32.GetSystemMetrics(VIRTUAL_LEFT)
        top = user32.GetSystemMetrics(VIRTUAL_TOP)
        width = user32.GetSystemMetrics(VIRTUAL_WIDTH)
        height = user32.GetSystemMetrics(VIRTUAL_HEIGHT)
        flags = MOUSE_MOVE | MOUSE_ABSOLUTE | MOUSE_VIRTUAL_DESK
        _send_mouse(flags, _normalized(x - left, width), _normalized(y - top, height))

    def left_button(self, down: bool) -> None:
        if user32.GetSystemMetrics(SWAPPED_BUTTONS):
            _send_mouse(MOUSE_RIGHT_DOWN if down else MOUSE_RIGHT_UP)
        else:
            _send_mouse(MOUSE_LEFT_DOWN if down else MOUSE_LEFT_UP)

    def right_click(self) -> None:
        if user32.GetSystemMetrics(SWAPPED_BUTTONS):
            _send_mouse(MOUSE_LEFT_DOWN)
            _send_mouse(MOUSE_LEFT_UP)
        else:
            _send_mouse(MOUSE_RIGHT_DOWN)
            _send_mouse(MOUSE_RIGHT_UP)

    def wheel(self, units: int) -> None:
        _send_mouse(MOUSE_WHEEL, data=units)

    def turn_page(self, forward: bool) -> None:
        key = VK_RIGHT if forward else VK_LEFT
        _send_key(key, KEY_EXTENDED)
        _send_key(key, KEY_EXTENDED | KEY_UP)

    def is_typing(self) -> bool:
        return any(is_key_down(key) for key in TYPING_KEYS)


def _normalized(offset: int, extent: int) -> int:
    return (offset * 65536 + 32768) // max(extent, 1)


def _monitor_rectangles() -> list[tuple[int, int, int, int]]:
    rectangles = []

    def remember(_monitor, _context, rectangle, _data):
        area = rectangle.contents
        rectangles.append((area.left, area.top, area.right, area.bottom))
        return True

    user32.EnumDisplayMonitors(None, None, MonitorCallback(remember), 0)
    return rectangles


def _send_mouse(flags: int, x: int = 0, y: int = 0, data: int = 0) -> None:
    mouse = MouseInput(x, y, data & 0xFFFFFFFF, flags, 0, 0)
    _send(Input(INPUT_MOUSE, InputPayload(mouse=mouse)))


def _send_key(key: int, flags: int) -> None:
    _send(Input(INPUT_KEYBOARD, InputPayload(keyboard=KeyboardInput(key, 0, flags, 0, 0))))


def _send(event: Input) -> None:
    user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(Input))
