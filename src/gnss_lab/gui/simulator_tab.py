from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Dict

from gnss_lab.hardware.sdr_gnss_controller import (
    ConstellationType,
    SdrDeviceType,
    SdrGnssController,
    SdrTelemetry,
)

try:
    import tkintermapview  # type: ignore
except ImportError:
    tkintermapview = None


class SimulatorTab(ttk.Frame):
    """Tab 1: Coordinates/PC Time, Dual-SDR (bladeRF/HackRF) TX Control with per-SDR
    Enable TX and Constellation dropdown (GPS/GLONASS/BeiDou), per-SDR Gain/Auto-Gain
    (bladeRF RX / HackRF TX mutual sense), and Target Location Map.
    """

    def __init__(self, parent: tk.Misc, controller: SdrGnssController) -> None:
        super().__init__(parent, padding=8)
        self.controller = controller
        self._map_marker = None

        self.lat_var = tk.StringVar(value=f"{self.controller.latitude:.6f}")
        self.lon_var = tk.StringVar(value=f"{self.controller.longitude:.6f}")
        self.alt_var = tk.StringVar(value=f"{self.controller.altitude_m:.1f}")
        self.time_var = tk.StringVar(value=self.controller.sim_time_utc)

        self.dry_run_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value=f"Status: {self.controller._status}")
        self.target_header_var = tk.StringVar(
            value=f"TX Target: {self.controller.latitude:.6f}, {self.controller.longitude:.6f} ({self.controller.altitude_m:.1f} m)"
        )
        self.map_provider_var = tk.StringVar(value="Google Road")

        self.slot_dev_vars: Dict[int, tk.StringVar] = {}
        self.slot_const_vars: Dict[int, tk.StringVar] = {}
        self.slot_tx_vars: Dict[int, tk.BooleanVar] = {}
        self.slot_serial_vars: Dict[int, tk.StringVar] = {}
        self.slot_gain_vars: Dict[int, tk.DoubleVar] = {}
        self.slot_gain_labels: Dict[int, tk.StringVar] = {}
        self.slot_autogain_vars: Dict[int, tk.BooleanVar] = {}
        self.slot_power_labels: Dict[int, tk.StringVar] = {}
        self.slot_bars: Dict[int, ttk.Progressbar] = {}
        self.slot_scales: Dict[int, ttk.Scale] = {}

        for s in self.controller.slots:
            self.slot_dev_vars[s.slot_id] = tk.StringVar(value=s.device_type.value)
            self.slot_const_vars[s.slot_id] = tk.StringVar(value=s.constellation.value)
            self.slot_tx_vars[s.slot_id] = tk.BooleanVar(value=s.tx_enabled)
            self.slot_serial_vars[s.slot_id] = tk.StringVar(value=s.serial_number)
            self.slot_gain_vars[s.slot_id] = tk.DoubleVar(value=s.gain_db)
            self.slot_gain_labels[s.slot_id] = tk.StringVar(value=f"{s.gain_db:.1f} dB")
            self.slot_autogain_vars[s.slot_id] = tk.BooleanVar(value=s.auto_gain_enabled)
            self.slot_power_labels[s.slot_id] = tk.StringVar(
                value=f"SDR #{s.slot_id}: -140.0 dBm | Sense: -118.0 dBm"
            )

        self._build_layout()
        self._bind_traces()

    def _build_layout(self) -> None:
        self.columnconfigure(0, weight=1, minsize=470)
        self.columnconfigure(1, weight=1, minsize=450)
        self.rowconfigure(0, weight=1)

        left_col = ttk.Frame(self)
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left_col.columnconfigure(0, weight=1)

        right_col = ttk.Frame(self)
        right_col.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right_col.columnconfigure(0, weight=1)
        right_col.rowconfigure(1, weight=1)

        # --- Coordinates & PC Time ---
        coord_box = ttk.LabelFrame(left_col, text="Coordinates & PC Time", padding=6)
        coord_box.grid(row=0, column=0, sticky="ew", pady=(0, 6))

        ttk.Label(coord_box, text="Lat:").grid(row=0, column=0, sticky="w", padx=(0, 4))
        ttk.Entry(coord_box, textvariable=self.lat_var, width=12).grid(row=0, column=1, sticky="w", padx=(0, 8))

        ttk.Label(coord_box, text="Lon:").grid(row=0, column=2, sticky="w", padx=(0, 4))
        ttk.Entry(coord_box, textvariable=self.lon_var, width=12).grid(row=0, column=3, sticky="w", padx=(0, 8))

        ttk.Label(coord_box, text="Alt (m):").grid(row=0, column=4, sticky="w", padx=(0, 4))
        ttk.Entry(coord_box, textvariable=self.alt_var, width=8).grid(row=0, column=5, sticky="w")

        ttk.Label(coord_box, text="PC Time:").grid(row=1, column=0, sticky="w", padx=(0, 4), pady=(6, 0))
        ttk.Entry(coord_box, textvariable=self.time_var, width=26).grid(
            row=1, column=1, columnspan=3, sticky="ew", padx=(0, 8), pady=(6, 0)
        )
        ttk.Button(coord_box, text="Set PC Time", command=self._on_set_pc_time).grid(
            row=1, column=4, columnspan=2, sticky="ew", pady=(6, 0)
        )

        # --- Dual SDR TX Control ---
        sdr_box = ttk.LabelFrame(left_col, text="Dual SDR & TX Control (SDR #1 & SDR #2)", padding=6)
        sdr_box.grid(row=1, column=0, sticky="ew", pady=(0, 6))

        for idx, slot in enumerate(self.controller.slots):
            sid = slot.slot_id
            row = ttk.Frame(sdr_box)
            row.pack(fill="x", pady=(0, 4 if idx == 0 else 6))

            ttk.Label(row, text=f"SDR #{sid}:", width=7).pack(side="left")

            dev_cb = ttk.Combobox(
                row,
                textvariable=self.slot_dev_vars[sid],
                values=[SdrDeviceType.BLADERF.value, SdrDeviceType.HACKRF.value],
                state="readonly",
                width=9,
            )
            dev_cb.pack(side="left", padx=(0, 6))
            dev_cb.bind("<<ComboboxSelected>>", lambda _e, s_id=sid: self._on_slot_change(s_id))

            const_cb = ttk.Combobox(
                row,
                textvariable=self.slot_const_vars[sid],
                values=[
                    ConstellationType.GPS.value,
                    ConstellationType.GLONASS.value,
                    ConstellationType.BEIDOU.value,
                ],
                state="readonly",
                width=9,
            )
            const_cb.pack(side="left", padx=(0, 6))
            const_cb.bind("<<ComboboxSelected>>", lambda _e, s_id=sid: self._on_slot_change(s_id))

            ttk.Checkbutton(
                row,
                text="Enable TX",
                variable=self.slot_tx_vars[sid],
                command=lambda s_id=sid: self._on_slot_change(s_id),
            ).pack(side="left", padx=(0, 6))

            ttk.Label(row, text="Serial:").pack(side="left", padx=(0, 2))
            ttk.Entry(row, textvariable=self.slot_serial_vars[sid], width=8).pack(side="left")

        btn_row = ttk.Frame(sdr_box)
        btn_row.pack(fill="x")
        ttk.Checkbutton(btn_row, text="Dry Run", variable=self.dry_run_var).pack(side="left", padx=(0, 10))
        ttk.Button(btn_row, text="Connect", command=self._on_connect).pack(side="left", padx=(0, 6))
        ttk.Button(btn_row, text="Start", command=self._on_start).pack(side="left", padx=(0, 6))
        ttk.Button(btn_row, text="Stop", command=self._on_stop).pack(side="left")

        # --- Per-SDR Gain & Auto-Gain Adaptation ---
        gain_box = ttk.LabelFrame(
            left_col,
            text="TX Gain & Auto-Gain (bladeRF RX / HackRF TX Mutual Sense)",
            padding=6,
        )
        gain_box.grid(row=2, column=0, sticky="ew")
        gain_box.columnconfigure(1, weight=1)

        r = 0
        for slot in self.controller.slots:
            sid = slot.slot_id
            max_g = self.controller._max_gain_for(slot.device_type)

            ttk.Label(gain_box, text=f"SDR#{sid} Gain:").grid(row=r, column=0, sticky="w", padx=(0, 6))
            scale = ttk.Scale(
                gain_box,
                from_=0.0,
                to=max_g,
                variable=self.slot_gain_vars[sid],
                orient="horizontal",
                command=lambda val, s_id=sid: self._on_gain_slide(s_id, val),
            )
            scale.grid(row=r, column=1, sticky="ew", padx=(0, 6))
            self.slot_scales[sid] = scale
            ttk.Label(gain_box, textvariable=self.slot_gain_labels[sid], width=8, anchor="e").grid(
                row=r, column=2, sticky="e"
            )
            r += 1

            ttk.Checkbutton(
                gain_box,
                text=f"SDR#{sid} Auto Gain (bladeRF RX / HackRF TX Sense)",
                variable=self.slot_autogain_vars[sid],
                command=lambda s_id=sid: self._on_slot_change(s_id),
            ).grid(row=r, column=0, columnspan=3, sticky="w", pady=(0, 2))
            r += 1

            ttk.Label(gain_box, textvariable=self.slot_power_labels[sid]).grid(
                row=r, column=0, columnspan=2, sticky="w"
            )
            bar = ttk.Progressbar(gain_box, orient="horizontal", length=120, mode="determinate", maximum=100)
            bar.grid(row=r, column=2, sticky="ew", padx=(6, 0))
            self.slot_bars[sid] = bar
            r += 1

        ttk.Label(gain_box, textvariable=self.status_var, wraplength=440).grid(
            row=r, column=0, columnspan=3, sticky="w", pady=(6, 0)
        )

        # --- Target Location Map ---
        map_header = ttk.Frame(right_col)
        map_header.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        map_header.columnconfigure(0, weight=1)

        ttk.Label(map_header, textvariable=self.target_header_var, font=("TkDefaultFont", 9, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        provider_combo = ttk.Combobox(
            map_header,
            textvariable=self.map_provider_var,
            values=["Google Road", "OpenStreetMap"],
            state="readonly",
            width=14,
        )
        provider_combo.grid(row=0, column=1, padx=(6, 4))
        provider_combo.bind("<<ComboboxSelected>>", self._on_map_provider_change)
        ttk.Button(map_header, text="-", width=3, command=self._zoom_out).grid(row=0, column=2, padx=(0, 2))
        ttk.Button(map_header, text="+", width=3, command=self._zoom_in).grid(row=0, column=3)

        map_frame = ttk.LabelFrame(right_col, text="Target Location Map", padding=4)
        map_frame.grid(row=1, column=0, sticky="nsew")
        map_frame.columnconfigure(0, weight=1)
        map_frame.rowconfigure(0, weight=1)

        self.map_widget = None
        if tkintermapview is not None:
            try:
                self.map_widget = tkintermapview.TkinterMapView(map_frame, corner_radius=0)
                self.map_widget.grid(row=0, column=0, sticky="nsew")
                self._apply_map_provider()
                self.map_widget.set_position(self.controller.latitude, self.controller.longitude)
                self.map_widget.set_zoom(14)
                self._map_marker = self.map_widget.set_marker(
                    self.controller.latitude,
                    self.controller.longitude,
                    text="TX Target",
                )
            except Exception:
                self.map_widget = None

        if self.map_widget is None:
            self.map_canvas = tk.Canvas(map_frame, bg="#d8f0dc", highlightthickness=0)
            self.map_canvas.grid(row=0, column=0, sticky="nsew")
            self.map_canvas.bind("<Configure>", lambda _e: self._draw_fallback_map())
            self._draw_fallback_map()

    def _bind_traces(self) -> None:
        for var in (self.lat_var, self.lon_var, self.alt_var, self.time_var):
            var.trace_add("write", lambda *_args: self._sync_coords_preview())

    def _sync_coords_preview(self) -> None:
        try:
            lat = float(self.lat_var.get().strip())
            lon = float(self.lon_var.get().strip())
            alt = float(self.alt_var.get().strip())
        except ValueError:
            return
        self.target_header_var.set(f"TX Target: {lat:.6f}, {lon:.6f} ({alt:.1f} m)")
        if self.map_widget is not None:
            try:
                self.map_widget.set_position(lat, lon)
                if self._map_marker is not None:
                    self._map_marker.set_position(lat, lon)
            except Exception:
                pass
        else:
            self._draw_fallback_map()

    def _draw_fallback_map(self) -> None:
        if not hasattr(self, "map_canvas"):
            return
        self.map_canvas.delete("all")
        w = max(200, self.map_canvas.winfo_width())
        h = max(200, self.map_canvas.winfo_height())
        step = 45
        for x in range(0, w, step):
            self.map_canvas.create_line(x, 0, x, h, fill="#c4e3c9")
        for y in range(0, h, step):
            self.map_canvas.create_line(0, y, w, y, fill="#c4e3c9")
        cx, cy = w // 2, h // 2
        self.map_canvas.create_oval(cx - 8, cy - 8, cx + 8, cy + 8, fill="#d93025", outline="white", width=2)
        self.map_canvas.create_text(
            cx,
            cy - 18,
            text=f"TX Target: {self.lat_var.get().strip()}, {self.lon_var.get().strip()}",
            fill="#202124",
            font=("TkDefaultFont", 9, "bold"),
        )

    def _apply_map_provider(self) -> None:
        if self.map_widget is None:
            return
        if self.map_provider_var.get() == "OpenStreetMap":
            self.map_widget.set_tile_server("https://a.tile.openstreetmap.org/{z}/{x}/{y}.png")
        else:
            self.map_widget.set_tile_server("https://mt0.google.com/vt/lyrs=m&hl=en&x={x}&y={y}&z={z}&s=Ga")

    def _on_map_provider_change(self, _event: object = None) -> None:
        self._apply_map_provider()

    def _zoom_in(self) -> None:
        if self.map_widget is not None:
            self.map_widget.set_zoom(min(20, self.map_widget.zoom + 1))

    def _zoom_out(self) -> None:
        if self.map_widget is not None:
            self.map_widget.set_zoom(max(2, self.map_widget.zoom - 1))

    def _apply_typed_inputs(self) -> bool:
        try:
            lat = float(self.lat_var.get().strip())
            lon = float(self.lon_var.get().strip())
            alt = float(self.alt_var.get().strip())
        except ValueError as exc:
            self.status_var.set(f"Status: Invalid Lat/Lon/Alt value ({exc})")
            return False

        pc_time = self.time_var.get().strip() or self.controller.set_pc_time()
        self.controller.set_location_and_time(lat, lon, alt, pc_time)

        for sid in self.slot_dev_vars:
            dev = (
                SdrDeviceType.HACKRF
                if self.slot_dev_vars[sid].get() == SdrDeviceType.HACKRF.value
                else SdrDeviceType.BLADERF
            )
            c_raw = self.slot_const_vars[sid].get()
            if c_raw == ConstellationType.GLONASS.value:
                const = ConstellationType.GLONASS
            elif c_raw == ConstellationType.BEIDOU.value:
                const = ConstellationType.BEIDOU
            else:
                const = ConstellationType.GPS

            max_g = self.controller._max_gain_for(dev)
            if sid in self.slot_scales:
                self.slot_scales[sid].configure(to=max_g)

            self.controller.configure_slot(
                slot_id=sid,
                device_type=dev,
                constellation=const,
                tx_enabled=bool(self.slot_tx_vars[sid].get()),
                gain_db=float(self.slot_gain_vars[sid].get()),
                auto_gain_enabled=bool(self.slot_autogain_vars[sid].get()),
                serial_number=self.slot_serial_vars[sid].get().strip(),
            )
        return True

    def _on_set_pc_time(self) -> None:
        updated = self.controller.set_pc_time()
        self.time_var.set(updated)

    def _on_slot_change(self, _slot_id: int) -> None:
        self._apply_typed_inputs()

    def _on_gain_slide(self, slot_id: int, value: str) -> None:
        gain = float(value)
        self.slot_gain_labels[slot_id].set(f"{gain:.1f} dB")
        self._apply_typed_inputs()

    def _on_connect(self) -> None:
        if not self._apply_typed_inputs():
            return
        self.controller.connect_sdr(dry_run=self.dry_run_var.get())

    def _on_start(self) -> None:
        if not self._apply_typed_inputs():
            return
        self.controller.start_tx(
            dry_run=self.dry_run_var.get(),
            overwrite_bins=True,
        )

    def _on_stop(self) -> None:
        self.controller.stop_tx()

    def update_telemetry(self, snap: SdrTelemetry) -> None:
        self.after(0, lambda: self._apply_telemetry(snap))

    def _apply_telemetry(self, snap: SdrTelemetry) -> None:
        for slot in snap.slots:
            sid = slot.slot_id
            if sid in self.slot_gain_vars:
                self.slot_gain_vars[sid].set(slot.gain_db)
                self.slot_gain_labels[sid].set(f"{slot.gain_db:.1f} dB")
            if sid in self.slot_autogain_vars:
                self.slot_autogain_vars[sid].set(slot.auto_gain_enabled)
            if sid in self.slot_tx_vars:
                self.slot_tx_vars[sid].set(slot.tx_enabled)
            if sid in self.slot_power_labels:
                sense_mode = "RX" if slot.device_type == SdrDeviceType.BLADERF else "TX-Sense"
                sensed_flag = "YES" if slot.signal_sensed else "NO"
                state_str = "ON" if slot.tx_enabled else "OFF"
                self.slot_power_labels[sid].set(
                    f"SDR#{sid} {slot.device_type.value} [{slot.constellation.value} {slot.frequency_mhz:.3f}MHz] "
                    f"({state_str}): {slot.estimated_power_dbm:.1f}dBm | {sense_mode}:{slot.sense_level_dbm:.1f}dBm ({sensed_flag})"
                )
            if sid in self.slot_bars:
                self.slot_bars[sid]["value"] = max(0.0, min(100.0, (slot.estimated_power_dbm + 145.0) * 1.4))

        self.status_var.set(f"Status: {snap.status_message}")
