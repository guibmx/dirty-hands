import tkinter as tk
from dataclasses import replace

import cv2

from . import windows
from .camera import CameraThread
from .gestures import State
from .output import OutputThread
from .settings import save_settings
from .vision import PREVIEW_SIZE, Snapshot, VisionThread

REFRESH_MS = 16
PANEL_REFRESH_TICKS = 5
MONITOR_REFRESH_TICKS = 180
LOW_FRAME_RATE = 25
RING_SIZE = 72
RING_CENTER = RING_SIZE // 2
TRANSPARENT = "#010203"
BACKGROUND = "#14161a"
SURFACE = "#22262d"
TEXT = "#f2f4f7"
MUTED = "#a3abb8"
WARNING = "#ffb454"

STATE_LABELS = {
    State.IDLE: "Em espera",
    State.POINT: "Movendo o cursor",
    State.CLUTCH: "Punho: reposicione a mão",
    State.PRESS: "Clique",
    State.DRAG: "Arrastando",
    State.MIDDLE: "Pinça de três dedos",
    State.SCROLL: "Rolando a página",
    State.PAGE: "Página virada",
}
STATE_COLORS = {
    State.IDLE: "#8b93a1",
    State.POINT: "#4cc2ff",
    State.CLUTCH: "#8b93a1",
    State.PRESS: "#5ee08a",
    State.DRAG: "#5ee08a",
    State.MIDDLE: "#ffb454",
    State.SCROLL: "#ffb454",
    State.PAGE: "#ffb454",
}
GUIDE = (
    ("Palma aberta por 0,5 s", "liga o controle"),
    ("Mover a mão", "move o cursor"),
    ("Fechar o punho", "solta o cursor para reposicionar"),
    ("Polegar + indicador", "clica; segure e mova para arrastar"),
    ("Polegar + indicador + médio", "botão direito; suba ou desça para rolar"),
    ("Os três dedos para o lado", "vira a página"),
    ("Mouse, teclado ou Ctrl+Alt+G", "desliga na hora"),
)
BONES = (
    (0, 1, 2, 3, 4),
    (0, 5, 6, 7, 8),
    (5, 9, 10, 11, 12),
    (9, 13, 14, 15, 16),
    (13, 17, 18, 19, 20),
    (0, 17),
)


class CursorRing:
    def __init__(self, root: tk.Tk, desktop: windows.WindowsDesktop):
        self._desktop = desktop
        self._is_visible = False
        self._window = tk.Toplevel(root, bg=TRANSPARENT)
        self._window.withdraw()
        self._window.overrideredirect(True)
        self._window.attributes("-topmost", True)
        self._window.attributes("-transparentcolor", TRANSPARENT)
        self._canvas = tk.Canvas(
            self._window, width=RING_SIZE, height=RING_SIZE, bg=TRANSPARENT, highlightthickness=0
        )
        self._canvas.pack()
        self._ring = self._canvas.create_oval(0, 0, 0, 0, width=3)
        self._arc = self._canvas.create_arc(
            6, 6, RING_SIZE - 6, RING_SIZE - 6, style="arc", width=4, outline=TEXT, start=90
        )
        self._window.update_idletasks()
        self._ignore_clicks()

    def refresh(self, snapshot: Snapshot) -> None:
        status = snapshot.status
        is_engaging = status.state is State.IDLE and status.engage_progress > 0
        if snapshot.is_paused or (status.state is State.IDLE and not is_engaging):
            self._hide()
            return
        cursor = self._desktop.cursor()
        if cursor is None:
            self._hide()
            return
        self._draw(status.state, status.pinch_closeness, status.engage_progress)
        self._window.geometry(f"+{cursor[0] - RING_CENTER}+{cursor[1] - RING_CENTER}")
        if not self._is_visible:
            self._window.deiconify()
            self._ignore_clicks()
            self._is_visible = True

    def _ignore_clicks(self) -> None:
        windows.make_click_through(self._window.winfo_id())

    def _hide(self) -> None:
        if self._is_visible:
            self._window.withdraw()
            self._is_visible = False

    def _draw(self, state: State, closeness: float, progress: float) -> None:
        is_pressed = state in (State.PRESS, State.DRAG, State.MIDDLE, State.SCROLL, State.PAGE)
        radius = 12 if is_pressed else 28 - 14 * closeness
        low, high = RING_CENTER - radius, RING_CENTER + radius
        self._canvas.coords(self._ring, low, low, high, high)
        self._canvas.itemconfigure(
            self._ring, outline=STATE_COLORS[state], width=6 if is_pressed else 3
        )
        self._canvas.itemconfigure(self._arc, extent=-359.9 * progress)


class Panel:
    def __init__(
        self,
        desktop: windows.WindowsDesktop,
        camera: CameraThread,
        vision: VisionThread,
        output: OutputThread,
    ):
        self._desktop = desktop
        self._camera = camera
        self._vision = vision
        self._output = output
        self._ticks = 0
        self._was_hotkey_down = False
        self._pending_save = None
        self._shown_preview = None
        self._root = tk.Tk()
        self._root.title("Dirty Hands")
        self._root.configure(bg=BACKGROUND, padx=16, pady=16)
        self._root.resizable(False, False)
        self._root.protocol("WM_DELETE_WINDOW", self._root.destroy)
        self._build()
        self._ring = CursorRing(self._root, desktop)

    def run(self) -> None:
        self._refresh()
        try:
            self._root.mainloop()
        finally:
            if self._pending_save is not None:
                self._save()

    def _build(self) -> None:
        width, height = PREVIEW_SIZE
        self._preview = tk.Canvas(
            self._root, width=width, height=height, bg="#000000", highlightthickness=0
        )
        self._preview.pack()
        self._image_item = self._preview.create_image(0, 0, anchor="nw")
        self._state = self._label("", TEXT, 15, "bold", pady=(12, 0))
        self._detail = self._label("", MUTED, 10)
        self._speed = tk.Scale(
            self._root,
            label="Velocidade do cursor",
            from_=0.4,
            to=2.5,
            resolution=0.1,
            orient="horizontal",
            command=self._change_speed,
            bg=BACKGROUND,
            fg=TEXT,
            troughcolor=SURFACE,
            activebackground=MUTED,
            highlightthickness=0,
            bd=0,
            font=("Segoe UI", 10),
        )
        self._speed.set(self._vision.settings.pointer_speed)
        self._speed.pack(fill="x", pady=(8, 8))
        self._build_buttons()
        self._build_guide()

    def _build_buttons(self) -> None:
        row = tk.Frame(self._root, bg=BACKGROUND)
        row.pack(fill="x", pady=(0, 12))
        self._pause_button = self._button(row, "Pausar", self._vision.toggle_pause)
        self._button(row, "Calibrar", self._vision.request_calibration)
        self._button(row, "Sair", self._root.destroy)

    def _build_guide(self) -> None:
        guide = tk.Frame(self._root, bg=BACKGROUND)
        guide.pack(fill="x")
        for number, (gesture, effect) in enumerate(GUIDE):
            for column, (text, color) in enumerate(((gesture, TEXT), (effect, MUTED))):
                tk.Label(
                    guide,
                    text=text,
                    fg=color,
                    bg=BACKGROUND,
                    font=("Segoe UI", 9),
                    anchor="w",
                    justify="left",
                    wraplength=PREVIEW_SIZE[0] // 2 - 8,
                ).grid(row=number, column=column, sticky="nw", padx=(0, 8), pady=2)

    def _label(self, text, color, size, weight="normal", pady=(0, 0)) -> tk.Label:
        label = tk.Label(
            self._root,
            text=text,
            fg=color,
            bg=BACKGROUND,
            font=("Segoe UI", size, weight),
            anchor="w",
            justify="left",
            wraplength=PREVIEW_SIZE[0],
        )
        label.pack(fill="x", pady=pady)
        return label

    def _button(self, parent, text, command) -> tk.Button:
        button = tk.Button(
            parent,
            text=text,
            command=command,
            fg=TEXT,
            bg=SURFACE,
            activeforeground=TEXT,
            activebackground="#323844",
            relief="flat",
            bd=0,
            pady=8,
            font=("Segoe UI", 10),
        )
        button.pack(side="left", expand=True, fill="x", padx=(0, 6))
        return button

    def _change_speed(self, value: str) -> None:
        speed = float(value)
        if abs(speed - self._vision.settings.pointer_speed) < 0.01:
            return
        self._vision.request_settings(replace(self._vision.settings, pointer_speed=speed))
        if self._pending_save is not None:
            self._root.after_cancel(self._pending_save)
        self._pending_save = self._root.after(600, self._save)

    def _save(self) -> None:
        self._pending_save = None
        save_settings(self._vision.settings)

    def _refresh(self) -> None:
        try:
            self._refresh_once()
        finally:
            self._root.after(REFRESH_MS, self._refresh)

    def _refresh_once(self) -> None:
        self._ticks += 1
        self._check_hotkey()
        snapshot = self._vision.snapshot
        self._ring.refresh(snapshot)
        if self._ticks % PANEL_REFRESH_TICKS == 0:
            self._show(snapshot)
        if self._ticks % MONITOR_REFRESH_TICKS == 0:
            self._desktop.refresh_monitors()

    def _check_hotkey(self) -> None:
        is_down = windows.is_pause_hotkey_down()
        if is_down and not self._was_hotkey_down:
            self._vision.toggle_pause()
        self._was_hotkey_down = is_down

    def _show(self, snapshot: Snapshot) -> None:
        self._show_preview(snapshot)
        self._pause_button.configure(text="Continuar" if snapshot.is_paused else "Pausar")
        title, color = self._headline(snapshot)
        self._state.configure(text=title, fg=color)
        detail, color = self._details(snapshot)
        self._detail.configure(text=detail, fg=color)

    def _headline(self, snapshot: Snapshot) -> tuple[str, str]:
        if self._vision.failure:
            return f"Erro: {self._vision.failure}", WARNING
        if not self._output.is_alive():
            return "Erro ao controlar o mouse. Veja o log.", WARNING
        if snapshot.message:
            return snapshot.message, TEXT
        if not self._camera.is_connected:
            return self._camera.description, WARNING
        if snapshot.is_paused:
            return "Pausado", MUTED
        if snapshot.status.state is State.IDLE:
            if snapshot.is_hand_visible:
                return "Mostre a palma aberta para começar", TEXT
            return "Em espera: nenhuma mão", MUTED
        return STATE_LABELS[snapshot.status.state], STATE_COLORS[snapshot.status.state]

    def _details(self, snapshot: Snapshot) -> tuple[str, str]:
        if not self._camera.is_connected:
            return "", MUTED
        rate = snapshot.frames_per_second
        detail = f"{self._camera.description} · {rate:.0f} fps · {snapshot.latency_ms:.0f} ms"
        if 0 < rate < LOW_FRAME_RATE:
            return f"{detail}\nPoucos quadros por segundo: melhore a luz do ambiente", WARNING
        return detail, MUTED

    def _show_preview(self, snapshot: Snapshot) -> None:
        if snapshot.preview is None:
            return
        if snapshot.preview is not self._shown_preview:
            self._shown_preview = snapshot.preview
            encoded = cv2.imencode(".ppm", snapshot.preview)[1].tobytes()
            self._photo = tk.PhotoImage(data=encoded, format="PPM")
            self._preview.itemconfigure(self._image_item, image=self._photo)
        self._preview.delete("hand")
        if snapshot.hand_points is None:
            return
        color = STATE_COLORS[snapshot.status.state]
        for bone in BONES:
            path = [float(value) for joint in bone for value in snapshot.hand_points[joint]]
            self._preview.create_line(*path, fill=color, width=2, tags="hand")
