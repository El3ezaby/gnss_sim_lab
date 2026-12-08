from __future__ import annotations

import io
import math
import threading
import tkinter as tk
from tkinter import ttk
from typing import Dict, List, Optional
import urllib.request

try:
    from PIL import Image, ImageTk  # type: ignore
except ImportError:
    Image = None
    ImageTk = None

try:
    import tkintermapview  # type: ignore
except ImportError:
    tkintermapview = None

from gnss_lab.hardware.sdr_gnss_controller import SdrGnssController, Zedf9pFixState


GOOGLE_ROADMAP_URL = "https://mt0.google.com/vt/lyrs=m&hl=en&x={x}&y={y}&z={z}"
GOOGLE_HYBRID_URL = "https://mt0.google.com/vt/lyrs=y&hl=en&x={x}&y={y}&z={z}"
OSM_TILE_URL = "https://a.tile.openstreetmap.org/{z}/{x}/{y}.png"


class LiveMapWidget(ttk.Frame):
    """Real Google-style map widget with pins, zoom, and Street/Satellite toggle."""

    def __init__(
        self,
        parent: tk.Widget,
        lat: float = 30.2960,
        lon: float = 31.2680,
        alt_m: float = 25.0,
        marker_text: str = "Target Pin",
        pin_color: str = "#d93829",
    ) -> None:
        super().__init__(parent)
        self.lat = float(lat)
        self.lon = float(lon)
        self.alt_m = float(alt_m)
        self.marker_text = marker_text
        self.pin_color = pin_color
        self.zoom = 15
        self.map_style = tk.StringVar(value="Google Road")
        self._track: List[tuple[float, float]] = [(self.lat, self.lon)]
        self._map = None
        self._marker = None
        self._canvas: Optional[tk.Canvas] = None
        self._tile_cache: Dict[tuple[str, int, int, int], object] = {}

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 4))

        self.coord_lbl = ttk.Label(
            bar,
            text=f"{self.marker_text}: {self.lat:.6f}, {self.lon:.6f} ({self.alt_m:.1f} m)",
            font=("TkDefaultFont", 9, "bold"),
        )
        self.coord_lbl.pack(side="left")

        ttk.Button(bar, text="+", width=3, command=self._zoom_in).pack(side="right", padx=(2, 0))
        ttk.Button(bar, text="-", width=3, command=self._zoom_out).pack(side="right", padx=(4, 0))

        style_cb = ttk.Combobox(
            bar,
            textvariable=self.map_style,
            values=["Google Road", "Google Satellite", "OpenStreetMap"],
            state="readonly",
            width=15,
        )
        style_cb.pack(side="right", padx=(0, 6))
        style_cb.bind("<<ComboboxSelected>>", lambda _e: self._apply_tile_server())

        if tkintermapview is not None:
            try:
                self._map = tkintermapview.TkinterMapView(self, corner_radius=6)
                self._map.pack(fill="both", expand=True)
                self._apply_tile_server()
                self._map.set_position(self.lat, self.lon)
                self._map.set_zoom(self.zoom)
                self._marker = self._map.set_marker(self.lat, self.lon, text=self.marker_text)
            except Exception:
                self._map = None

        if self._map is None:
            self._canvas = tk.Canvas(self, bg="#e5e3df", highlightthickness=1, highlightbackground="#9aa5b1")
            self._canvas.pack(fill="both", expand=True)
            self._canvas.bind("<Configure>", lambda _e: self._render_canvas_map())
            self._render_canvas_map()

    def _current_tile_url(self) -> str:
        choice = self.map_style.get()
        if choice == "Google Satellite":
            return GOOGLE_HYBRID_URL
        if choice == "OpenStreetMap":
            return OSM_TILE_URL
        return GOOGLE_ROADMAP_URL

    def _apply_tile_server(self) -> None:
        url = self._current_tile_url()
        if self._map is not None:
            try:
                self._map.set_tile_server(url, max_zoom=20)
            except Exception:
                pass
        elif self._canvas is not None:
            self._render_canvas_map()

    def _zoom_in(self) -> None:
        self.zoom = min(19, self.zoom + 1)
        if self._map is not None:
            try:
                self._map.set_zoom(self.zoom)
            except Exception:
                pass
        else:
            self._render_canvas_map()

    def _zoom_out(self) -> None:
        self.zoom = max(3, self.zoom - 1)
        if self._map is not None:
            try:
                self._map.set_zoom(self.zoom)
            except Exception:
                pass
        else:
            self._render_canvas_map()

    def set_position(
        self,
        lat: float,
        lon: float,
        alt_m: float = 0.0,
        label: Optional[str] = None,
    ) -> None:
        self.lat = float(lat)
        self.lon = float(lon)
        self.alt_m = float(alt_m)
        if label:
            self.marker_text = label

        if not self._track or self._track[-1] != (self.lat, self.lon):
            self._track.append((self.lat, self.lon))
            if len(self._track) > 300:
                self._track.pop(0)

        self.coord_lbl.configure(
            text=f"{self.marker_text}: {self.lat:.6f}, {self.lon:.6f} ({self.alt_m:.1f} m)"
        )

        if self._map is not None:
            try:
                self._map.set_position(self.lat, self.lon)
                if self._marker is not None:
                    self._marker.set_position(self.lat, self.lon)
                    self._marker.set_text(self.marker_text)
            except Exception:
                pass
        elif self._canvas is not None:
            self._render_canvas_map()

    @staticmethod
    def _deg2num(lat_deg: float, lon_deg: float, zoom: int) -> tuple[float, float]:
        lat_rad = math.radians(lat_deg)
        n = 2.0 ** zoom
        xtile = (lon_deg + 180.0) / 360.0 * n
        ytile = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
        return xtile, ytile

    def _fetch_tile_async(self, style_name: str, z: int, x: int, y: int) -> None:
        key = (style_name, z, x, y)
        if key in self._tile_cache:
            return
        self._tile_cache[key] = None  # mark in-flight

        def _worker() -> None:
            if Image is None or ImageTk is None:
                return
            url = self._current_tile_url().format(z=z, x=x, y=y)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    data = resp.read()
                img = Image.open(io.BytesIO(data)).convert("RGBA")
                photo = ImageTk.PhotoImage(img)
                self._tile_cache[key] = photo
                self.after(0, self._render_canvas_map)
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _render_canvas_map(self) -> None:
        assert self._canvas is not None
        self._canvas.delete("all")
        w = max(self._canvas.winfo_width(), 320)
        h = max(self._canvas.winfo_height(), 220)
        cx, cy = w / 2.0, h / 2.0

        tile_size = 256
        xt_f, yt_f = self._deg2num(self.lat, self.lon, self.zoom)
        xt_c, yt_c = int(math.floor(xt_f)), int(math.floor(yt_f))
        sub_x = (xt_f - xt_c) * tile_size
        sub_y = (yt_f - yt_c) * tile_size

        cols = int(math.ceil(w / tile_size)) + 2
        rows = int(math.ceil(h / tile_size)) + 2
        style_name = self.map_style.get()
        max_tile = (1 << self.zoom) - 1

        for dx in range(-cols // 2, cols // 2 + 1):
            for dy in range(-rows // 2, rows // 2 + 1):
                tx = (xt_c + dx) % (max_tile + 1)
                ty = max(0, min(max_tile, yt_c + dy))
                draw_x = cx - sub_x + dx * tile_size
                draw_y = cy - sub_y + dy * tile_size

                key = (style_name, self.zoom, tx, ty)
                photo = self._tile_cache.get(key)
                if photo is not None:
                    self._canvas.create_image(draw_x, draw_y, anchor="nw", image=photo)
                else:
                    self._canvas.create_rectangle(
                        draw_x, draw_y, draw_x + tile_size, draw_y + tile_size,
                        fill="#e5e3df", outline="#d2cfc8"
                    )
                    self._fetch_tile_async(style_name, self.zoom, tx, ty)

        # Draw Google-style drop pin at center
        self._canvas.create_oval(cx - 12, cy - 26, cx + 12, cy - 2, fill=self.pin_color, outline="#ffffff", width=2)
        self._canvas.create_polygon(cx - 8, cy - 6, cx + 8, cy - 6, cx, cy + 5, fill=self.pin_color)
        self._canvas.create_oval(cx - 4, cy - 18, cx + 4, cy - 10, fill="#ffffff", outline="")

        badge = f" {self.marker_text}: {self.lat:.5f}, {self.lon:.5f} "
        self._canvas.create_rectangle(cx - 120, cy - 50, cx + 120, cy - 30, fill="#202124", outline="#ffffff")
        self._canvas.create_text(cx, cy - 40, text=badge, fill="#ffffff", font=("TkDefaultFont", 8, "bold"))


class ReceiverF9pTab(ttk.Frame):
    """Tab 2: ZED-F9P USB port, baudrate, automatic NMEA decoding, constellation fix sources, and live map."""

    def __init__(self, parent: tk.Widget, controller: SdrGnssController) -> None:
        super().__init__(parent, padding=10)
        self.controller = controller
        self.controller.on_f9p_update = self._schedule_f9p_update

        ports = self.controller.list_serial_ports()
        self.port_var = tk.StringVar(value=ports[0] if ports else "/dev/ttyACM0")
        self.baud_var = tk.StringVar(value="115200")

        self._build_ui()

    def _build_ui(self) -> None:
        conn_box = ttk.LabelFrame(self, text="u-blox ZED-F9P USB (Auto-Decode Stream)", padding=8)
        conn_box.pack(fill="x", pady=(0, 8))

        ttk.Label(conn_box, text="USB Port:").grid(row=0, column=0, sticky="w")
        self.port_cb = ttk.Combobox(conn_box, textvariable=self.port_var, width=20)
        self.port_cb["values"] = self.controller.list_serial_ports()
        self.port_cb.grid(row=0, column=1, padx=(4, 6))

        ttk.Button(conn_box, text="Refresh", command=self._refresh_ports).grid(row=0, column=2, padx=(0, 14))

        ttk.Label(conn_box, text="Baudrate:").grid(row=0, column=3, sticky="w")
        baud_cb = ttk.Combobox(
            conn_box,
            textvariable=self.baud_var,
            values=["9600", "38400", "115200", "230400", "460800", "921600"],
            state="readonly",
            width=10,
        )
        baud_cb.grid(row=0, column=4, padx=(4, 14))

        ttk.Button(conn_box, text="Connect & Auto-Decode", command=self._connect).grid(row=0, column=5, padx=(0, 6))
        ttk.Button(conn_box, text="Disconnect", command=self._disconnect).grid(row=0, column=6)

        main_split = ttk.Frame(self)
        main_split.pack(fill="both", expand=True)

        info_box = ttk.LabelFrame(main_split, text="GNSS Fix Source & Decoded Telemetry", padding=10)
        info_box.pack(side="left", fill="y", padx=(0, 8))

        self.status_lbl = ttk.Label(info_box, text="Status: Disconnected", wraplength=320)
        self.status_lbl.pack(anchor="w", pady=(0, 8))

        ttk.Label(info_box, text="Fix Made By (Constellations):", font=("TkDefaultFont", 9, "bold")).pack(
            anchor="w"
        )
        self.sources_lbl = ttk.Label(
            info_box,
            text="No Fix Yet",
            font=("TkDefaultFont", 11, "bold"),
            foreground="#0b5ed7",
            wraplength=320,
        )
        self.sources_lbl.pack(anchor="w", pady=(2, 10))

        self.sats_lbl = ttk.Label(
            info_box,
            text="GPS: 0  |  GLONASS: 0  |  BeiDou: 0  |  Galileo: 0",
            wraplength=320,
        )
        self.sats_lbl.pack(anchor="w", pady=(0, 8))

        self.pos_lbl = ttk.Label(info_box, text="Lat: --   Lon: --   Alt: -- m", wraplength=320)
        self.pos_lbl.pack(anchor="w", pady=(0, 4))

        self.time_lbl = ttk.Label(info_box, text="UTC Time: --:--:--   Decoded: 0", wraplength=320)
        self.time_lbl.pack(anchor="w", pady=(0, 8))

        ttk.Label(info_box, text="Latest NMEA Sentence:", font=("TkDefaultFont", 9, "bold")).pack(anchor="w")
        self.nmea_lbl = ttk.Label(info_box, text="-", wraplength=320)
        self.nmea_lbl.pack(anchor="w", pady=(2, 0))

        map_box = ttk.LabelFrame(main_split, text="ZED-F9P Live Fix Map", padding=6)
        map_box.pack(side="right", fill="both", expand=True)

        self.f9p_map = LiveMapWidget(
            map_box,
            lat=self.controller.latitude,
            lon=self.controller.longitude,
            alt_m=self.controller.altitude_m,
            marker_text="ZED-F9P Fix",
            pin_color="#0b5ed7",
        )
        self.f9p_map.pack(fill="both", expand=True)

    def _refresh_ports(self) -> None:
        ports = self.controller.list_serial_ports()
        self.port_cb["values"] = ports
        if ports and not self.port_var.get():
            self.port_var.set(ports[0])

    def _connect(self) -> None:
        self.controller.connect_zed_f9p(self.port_var.get().strip(), int(self.baud_var.get()))

    def _disconnect(self) -> None:
        self.controller.disconnect_zed_f9p()

    def _schedule_f9p_update(self, state: Zedf9pFixState) -> None:
        self.after(0, lambda: self._apply_state(state))

    def _apply_state(self, st: Zedf9pFixState) -> None:
        self.status_lbl.configure(text=f"Status: {st.status_message} | {st.fix_quality}")
        made_by = " + ".join(st.fix_sources) if st.fix_sources else "No Active Fix Source"
        self.sources_lbl.configure(text=made_by)

        cs = st.constellation_sats
        self.sats_lbl.configure(
            text=f"GPS: {cs.get('GPS', 0)}  |  GLONASS: {cs.get('GLONASS', 0)}  |  BeiDou: {cs.get('BeiDou', 0)}  |  Galileo: {cs.get('Galileo', 0)}"
        )

        lat_s = f"{st.latitude:.6f}" if st.latitude is not None else "--"
        lon_s = f"{st.longitude:.6f}" if st.longitude is not None else "--"
        alt_s = f"{st.altitude_m:.1f}" if st.altitude_m is not None else "--"
        self.pos_lbl.configure(text=f"Lat: {lat_s}   Lon: {lon_s}   Alt: {alt_s} m")
        self.time_lbl.configure(text=f"UTC Time: {st.utc_time}   Decoded: {st.decoded_count}")
        self.nmea_lbl.configure(text=st.last_sentence or "-")

        if st.latitude is not None and st.longitude is not None:
            self.f9p_map.set_position(
                st.latitude,
                st.longitude,
                st.altitude_m or 0.0,
                label=f"ZED-F9P ({made_by})",
            )
