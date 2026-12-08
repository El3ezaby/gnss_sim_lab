from __future__ import annotations

from pathlib import Path
import tkinter as tk
from tkinter import ttk
from typing import Optional

from gnss_lab.gui.map_widget import ReceiverF9pTab
from gnss_lab.gui.simulator_tab import SimulatorTab
from gnss_lab.hardware.sdr_gnss_controller import SdrGnssController, SdrTelemetry


def _assets_logos_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "assets" / "logos"


class MainWindow(tk.Tk):
    """Main application window with clean styling, logos, Tab 1 (SDR/TX/Map), and Tab 2 (ZED-F9P Auto-Decode/Map)."""

    def __init__(self, controller: Optional[object] = None) -> None:
        super().__init__()
        self.title("GNSS Sim Lab - bladeRF, HackRF & ZED-F9P")
        self.geometry("1180x740")
        self.minsize(960, 620)

        self._configure_theme()
        self._photo_refs = []
        self._load_logos()

        self.app_controller = controller
        self.controller = SdrGnssController(on_update=self._on_controller_telemetry)

        if self.app_controller is not None and hasattr(self.app_controller, "on_position_update"):
            self.app_controller.on_position_update = self._on_external_position

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=(4, 10))

        self.tx_tab = SimulatorTab(notebook, controller=self.controller)
        self.f9p_tab = ReceiverF9pTab(notebook, controller=self.controller)

        notebook.add(self.tx_tab, text="1. TX Signals, Gain & Map")
        notebook.add(self.f9p_tab, text="2. ZED-F9P Auto-Decode & Map")

    def _configure_theme(self) -> None:
        style = ttk.Style(self)
        for theme_name in ("clam", "alt", "default"):
            if theme_name in style.theme_names():
                style.theme_use(theme_name)
                break
        style.configure("TLabelframe", padding=6)
        style.configure("TLabelframe.Label", font=("TkDefaultFont", 9, "bold"))
        style.configure("TButton", padding=(8, 4))

    def show(self) -> None:
        self.mainloop()

    def _load_logos(self) -> None:
        logos_dir = _assets_logos_dir()
        app_icon_path = logos_dir / "app_logo.png"
        if app_icon_path.exists():
            icon_img = tk.PhotoImage(file=str(app_icon_path))
            self.iconphoto(True, icon_img)
            self._photo_refs.append(icon_img)

        header = ttk.Frame(self, padding=(12, 8, 12, 2))
        header.pack(fill="x")

        for filename, label_text in [
            ("app_logo.png", "GNSS Sim Lab"),
            ("customer_logo.png", "Agency"),
            ("agency_logo.png", "User"),
        ]:
            img_path = logos_dir / filename
            if img_path.exists():
                raw = tk.PhotoImage(file=str(img_path))
                w, h = raw.width(), raw.height()
                scale = max(1, max(w // 36, h // 36))
                thumb = raw.subsample(scale, scale)
                self._photo_refs.extend([raw, thumb])
                ttk.Label(header, image=thumb, text=f"  {label_text}", compound="left").pack(
                    side="left", padx=(0, 22)
                )

    def _on_external_position(self, lat: float, lon: float, alt_m: float = 0.0) -> None:
        self.controller.set_location_and_time(lat, lon, alt_m)

    def _on_controller_telemetry(self, telemetry: SdrTelemetry) -> None:
        self.after(0, lambda: self.tx_tab._apply_telemetry(telemetry))
