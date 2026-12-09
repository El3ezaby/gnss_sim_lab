from __future__ import annotations

from pathlib import Path
import threading
import tkinter as tk
from tkinter import ttk
from typing import Optional

from gnss_lab.gui.map_widget import ReceiverF9pTab
from gnss_lab.gui.simulator_tab import SimulatorTab
from gnss_lab.gui.splash_screen import EphemerisSplashScreen
from gnss_lab.gui.theme import COLORS, THEMES, apply_theme, draw_subtle_texture
from gnss_lab.hardware.sdr_gnss_controller import SdrGnssController, SdrTelemetry

try:
    from PIL import Image, ImageTk  # type: ignore
except ImportError:
    Image = None
    ImageTk = None


def _assets_logos_dir() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / "assets" / "logos"
        if cand.is_dir():
            return cand
    return here.parents[3] / "assets" / "logos"


def _build_app_logo_fallback(parent: tk.Widget) -> tk.Frame:
    """Fallback 'GNSS Sim Lab' badge if app_logo.png is missing."""
    badge = tk.Frame(
        parent,
        bg="#132238",
        highlightbackground="#2B6CB0",
        highlightthickness=1,
        bd=0,
    )

    accent = tk.Frame(badge, bg="#38BDF8", width=5)
    accent.pack(side="left", fill="y", padx=(7, 8), pady=5)

    text_col = tk.Frame(badge, bg="#132238")
    text_col.pack(side="left", padx=(0, 12), pady=4)

    title_lbl = tk.Label(
        text_col,
        text="GNSS Sim Lab",
        bg="#132238",
        fg="#F8FAFC",
        font=("TkDefaultFont", 12, "bold"),
    )
    title_lbl.pack(anchor="w")

    sub_lbl = tk.Label(
        text_col,
        text="SDR & F9P LAB",
        bg="#132238",
        fg="#7DD3FC",
        font=("TkDefaultFont", 8, "bold"),
    )
    sub_lbl.pack(anchor="w")

    return badge


class AppearanceTab(ttk.Frame):
    """Tab 3: Dark theme presets, background texture selector, font scale, and ephemeris updater."""

    def __init__(self, parent: tk.Widget, main_window: "MainWindow") -> None:
        super().__init__(parent, padding=14)
        self.main_window = main_window
        self.theme_var = tk.StringVar(value=main_window.current_theme_name)
        self.texture_var = tk.StringVar(value=main_window.current_texture_name)
        self.font_scale_var = tk.IntVar(value=main_window.current_font_scale)
        self.eph_status_var = tk.StringVar(value="Ephemeris ready. Click button below to download/refresh.")

        box = ttk.LabelFrame(self, text="Theme, Texture & UI Controls", padding=12)
        box.pack(fill="x", pady=(0, 12))

        ttk.Label(box, text="Dark Theme:").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=6)
        theme_cb = ttk.Combobox(
            box,
            textvariable=self.theme_var,
            values=list(THEMES.keys()),
            state="readonly",
            width=22,
        )
        theme_cb.grid(row=0, column=1, sticky="w", pady=6)
        theme_cb.bind("<<ComboboxSelected>>", lambda _e: self._apply_ui_settings())

        ttk.Label(box, text="Background Texture:").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=6)
        tex_cb = ttk.Combobox(
            box,
            textvariable=self.texture_var,
            values=["Grid", "Dots", "Diagonal", "None"],
            state="readonly",
            width=22,
        )
        tex_cb.grid(row=1, column=1, sticky="w", pady=6)
        tex_cb.bind("<<ComboboxSelected>>", lambda _e: self._apply_ui_settings())

        ttk.Label(box, text="Font Size Offset:").grid(row=2, column=0, sticky="w", padx=(0, 10), pady=6)
        scale_cb = ttk.Combobox(
            box,
            textvariable=self.font_scale_var,
            values=[-1, 0, 1, 2],
            state="readonly",
            width=22,
        )
        scale_cb.grid(row=2, column=1, sticky="w", pady=6)
        scale_cb.bind("<<ComboboxSelected>>", lambda _e: self._apply_ui_settings())

        eph_box = ttk.LabelFrame(self, text="Broadcast Ephemeris Manager", padding=12)
        eph_box.pack(fill="x")

        ttk.Button(
            eph_box,
            text="Update Ephemeris (Splash)",
            command=self.main_window.trigger_ephemeris_update_with_splash,
        ).pack(anchor="w", pady=(0, 8))

        ttk.Label(eph_box, textvariable=self.eph_status_var, wraplength=540).pack(anchor="w")

    def _apply_ui_settings(self) -> None:
        self.main_window.apply_ui_appearance(
            theme_name=self.theme_var.get(),
            texture_name=self.texture_var.get(),
            font_scale=int(self.font_scale_var.get()),
        )


class MainWindow(tk.Tk):
    """Main application window with top-left app icon & app_logo.png, right-aligned logos,
    dark textured surface, Tab 1 (TX & Logs), Tab 2 (ZED-F9P), and Tab 3 (UI & Ephemeris).
    """

    def __init__(self, controller: Optional[object] = None) -> None:
        super().__init__()
        self.title("GNSS Sim Lab - bladeRF, HackRF & ZED-F9P")
        self.geometry("1200x760")
        self.minsize(980, 640)

        self.current_theme_name = "Slate Instrument"
        self.current_texture_name = "Grid"
        self.current_font_scale = 0

        apply_theme(self, self.current_theme_name, self.current_font_scale)
        self._photo_refs = []

        self.app_controller = controller
        self.controller = SdrGnssController(on_update=self._on_controller_telemetry)

        if self.app_controller is not None and hasattr(self.app_controller, "on_position_update"):
            self.app_controller.on_position_update = self._on_external_position

        self._build_header_and_tabs()
        self._apply_window_icon()
        self._redraw_texture()

    def _load_tk_image(self, img_path: Path, max_size: tuple[int, int]) -> Optional[object]:
        if not img_path.exists():
            return None
        try:
            if Image is not None and ImageTk is not None:
                pil = Image.open(img_path).convert("RGBA")
                pil.thumbnail(max_size, Image.Resampling.LANCZOS)
                tk_img = ImageTk.PhotoImage(pil)
                self._photo_refs.append(tk_img)
                return tk_img

            raw = tk.PhotoImage(file=str(img_path))
            w, h = raw.width(), raw.height()
            scale = max(1, max(w // max_size[0], h // max_size[1]))
            thumb = raw.subsample(scale, scale) if scale > 1 else raw
            self._photo_refs.extend([raw, thumb])
            return thumb
        except Exception as exc:
            print(f"[Logo Warning] Could not load {img_path}: {exc}", flush=True)
            return None

    def _apply_window_icon(self) -> None:
        app_icon_path = _assets_logos_dir() / "app_logo.png"
        tk_icon = self._load_tk_image(app_icon_path, (48, 48))
        if tk_icon is not None:
            self.wm_iconphoto(True, tk_icon)
            self.update_idletasks()

    def _build_header_and_tabs(self) -> None:
        self.header = ttk.Frame(self, style="Header.TFrame", padding=(14, 8, 14, 8))
        self.header.pack(fill="x")

        self._load_logos()

        self.bg_canvas = tk.Canvas(self, highlightthickness=0, bd=0, bg=COLORS["bg"])
        self.bg_canvas.place(relx=0, rely=0, relwidth=1, relheight=1)
        tk.Misc.lower(self.bg_canvas)
        self.bg_canvas.bind("<Configure>", lambda _e: self._redraw_texture())

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(4, 10))

        self.tx_tab = SimulatorTab(self.notebook, controller=self.controller)
        self.f9p_tab = ReceiverF9pTab(self.notebook, controller=self.controller)
        self.ui_tab = AppearanceTab(self.notebook, main_window=self)

        self.notebook.add(self.tx_tab, text="1. TX Signals, Gain & Map")
        self.notebook.add(self.f9p_tab, text="2. ZED-F9P Auto-Decode & Map")
        self.notebook.add(self.ui_tab, text="3. UI & Ephemeris")

    def _redraw_texture(self) -> None:
        self.bg_canvas.configure(bg=COLORS["bg"])
        self.bg_canvas.delete("bg_texture")
        draw_subtle_texture(self.bg_canvas, self.current_texture_name, COLORS["texture_fg"])

    def apply_ui_appearance(self, theme_name: str, texture_name: str, font_scale: int) -> None:
        self.current_theme_name = theme_name
        self.current_texture_name = texture_name
        self.current_font_scale = font_scale
        apply_theme(self, theme_name, font_scale)
        self._redraw_texture()

    def trigger_ephemeris_update_with_splash(self) -> None:
        splash = EphemerisSplashScreen(self)
        try:
            splash.deiconify()
        except Exception:
            pass
        splash.lift()
        splash.attributes("-topmost", True)
        splash.update_idletasks()
        splash.update()

        def _worker() -> None:
            ok, msg = self.controller.update_ephemeris(on_progress=splash.set_status)
            self.after(900, lambda: self._finish_ephemeris_splash(splash, ok, msg))

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_ephemeris_splash(self, splash: EphemerisSplashScreen, ok: bool, msg: str) -> None:
        try:
            splash.attributes("-topmost", False)
        except Exception:
            pass
        splash.close()
        self.ui_tab.eph_status_var.set(msg)
        self.tx_tab.status_var.set(f"Status: {msg}" if ok else f"Status: {msg}")

    def show(self) -> None:
        self.update_idletasks()
        self._apply_window_icon()
        self.mainloop()

    def _load_logos(self) -> None:
        logos_dir = _assets_logos_dir()
        app_logo_img = self._load_tk_image(logos_dir / "app_logo.png", (180, 44))
        if app_logo_img is not None:
            ttk.Label(self.header, image=app_logo_img, style="HeaderIcon.TLabel").pack(side="left")
        else:
            _build_app_logo_fallback(self.header).pack(side="left")

        for filename in ("agency_logo.png", "customer_logo.png"):
            thumb = self._load_tk_image(logos_dir / filename, (38, 38))
            if thumb is not None:
                ttk.Label(self.header, image=thumb, style="HeaderIcon.TLabel").pack(side="right", padx=(12, 0))

    def _on_external_position(self, lat: float, lon: float, alt_m: float = 0.0) -> None:
        self.controller.set_location_and_time(lat, lon, alt_m)

    def _on_controller_telemetry(self, telemetry: SdrTelemetry) -> None:
        self.after(0, lambda: self.tx_tab._apply_telemetry(telemetry))
