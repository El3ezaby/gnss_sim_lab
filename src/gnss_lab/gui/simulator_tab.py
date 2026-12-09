from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Dict, List

from gnss_lab.hardware.sdr_gnss_controller import (
    ConstellationType,
    SdrGnssController,
    SdrTelemetry,
)

try:
    import tkintermapview  # type: ignore
except ImportError:
    tkintermapview = None


class SimulatorTab(ttk.Frame):
    """Tab 1: Coordinates, Physical Device/Channel Selection,
    Per-SDR Gain, Target Map, and Per-SDR Transmission Logs.
    """

    def __init__(self, parent: tk.Misc, controller: SdrGnssController) -> None:
        super().__init__(parent, padding=8)
        self.controller = controller
        self._map_marker = None

        self.device_entries: List[Dict[str, object]] = self.controller.list_connected_sdr_devices()
        self.device_labels: List[str] = [str(d["label"]) for d in self.device_entries]

        self.lat_var = tk.StringVar(value=f"{self.controller.latitude:.6f}")
        self.lon_var = tk.StringVar(value=f"{self.controller.longitude:.6f}")
        self.alt_var = tk.StringVar(value=f"{self.controller.altitude_m:.1f}")
        self.duration_var = tk.StringVar(value=str(self.controller.default_duration_sec))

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
            initial_lbl = (
                s.device_label
                if s.device_label in self.device_labels
                else (self.device_labels[0] if self.device_labels else s.device_label)
            )
            self.slot_dev_vars[s.slot_id] = tk.StringVar(value=initial_lbl)
            self.slot_const_vars[s.slot_id] = tk.StringVar(value=s.constellation.value)
            self.slot_tx_vars[s.slot_id] = tk.BooleanVar(value=s.tx_enabled)
            self.slot_serial_vars[s.slot_id] = tk.StringVar(value=s.serial_number)
            self.slot_gain_vars[s.slot_id] = tk.DoubleVar(value=s.gain_db)
            self.slot_gain_labels[s.slot_id] = tk.StringVar(value=f"{s.gain_db:.1f} dB")
            self.slot_autogain_vars[s.slot_id] = tk.BooleanVar(value=s.auto_gain_enabled)
            self.slot_power_labels[s.slot_id] = tk.StringVar(
                value=f"{initial_lbl}: {s.frequency_mhz:.3f}MHz | -140.0dBm | Time: 0.0s"
            )

        self._build_layout()
        self._bind_traces()

    def _build_layout(self) -> None:
        self.columnconfigure(0, weight=1, minsize=500)
        self.columnconfigure(1, weight=1, minsize=460)
        self.rowconfigure(0, weight=1)

        left_col = ttk.Frame(self)
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left_col.columnconfigure(0, weight=1)
        left_col.rowconfigure(3, weight=1)

        right_col = ttk.Frame(self)
        right_col.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right_col.columnconfigure(0, weight=1)
        right_col.rowconfigure(1, weight=1)

        coord_box = ttk.LabelFrame(left_col, text="Coordinates & Duration", padding=6)
        coord_box.grid(row=0, column=0, sticky="ew", pady=(0, 6))

        ttk.Label(coord_box, text="Lat:").grid(row=0, column=0, sticky="w", padx=(0, 4))
        ttk.Entry(coord_box, textvariable=self.lat_var, width=11).grid(row=0, column=1, sticky="w", padx=(0, 6))

        ttk.Label(coord_box, text="Lon:").grid(row=0, column=2, sticky="w", padx=(0, 4))
        ttk.Entry(coord_box, textvariable=self.lon_var, width=11).grid(row=0, column=3, sticky="w", padx=(0, 6))

        ttk.Label(coord_box, text="Alt(m):").grid(row=0, column=4, sticky="w", padx=(0, 4))
        ttk.Entry(coord_box, textvariable=self.alt_var, width=7).grid(row=0, column=5, sticky="w", padx=(0, 6))

        ttk.Label(coord_box, text="Dur(s):").grid(row=0, column=6, sticky="w", padx=(0, 4))
        ttk.Entry(coord_box, textvariable=self.duration_var, width=6).grid(row=0, column=7, sticky="w")

        sdr_box = ttk.LabelFrame(left_col, text="Physical Device & Channel Selection", padding=6)
        sdr_box.grid(row=1, column=0, sticky="ew", pady=(0, 6))

        for idx, slot in enumerate(self.controller.slots):
            sid = slot.slot_id
            row = ttk.Frame(sdr_box)
            row.pack(fill="x", pady=(0, 4 if idx == 0 else 6))

            ttk.Checkbutton(
                row,
                text=f"Enable #{sid}",
                variable=self.slot_tx_vars[sid],
                command=lambda s_id=sid: self._on_slot_change(s_id),
            ).pack(side="left", padx=(0, 6))

            dev_cb = ttk.Combobox(
                row,
                textvariable=self.slot_dev_vars[sid],
                values=self.device_labels,
                state="readonly",
                width=24,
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

            ttk.Button(row, text="Scan", width=5, command=self._refresh_devices).pack(side="right")

        btn_row = ttk.Frame(sdr_box)
        btn_row.pack(fill="x")
        ttk.Checkbutton(btn_row, text="Dry Run", variable=self.dry_run_var).pack(side="left", padx=(0, 10))
        ttk.Button(btn_row, text="Connect", command=self._on_connect).pack(side="left", padx=(0, 6))
        ttk.Button(btn_row, text="Start", command=self._on_start).pack(side="left", padx=(0, 6))
        ttk.Button(btn_row, text="Stop", command=self._on_stop).pack(side="left")

        gain_box = ttk.LabelFrame(left_col, text="TX Gain & Power Telemetry", padding=6)
        gain_box.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        gain_box.columnconfigure(1, weight=1)

        r = 0
        for slot in self.controller.slots:
            sid = slot.slot_id
            max_g = self.controller._max_gain_for(slot.device_type)

            ttk.Label(gain_box, text=f"CH#{sid} Gain:").grid(row=r, column=0, sticky="w", padx=(0, 6))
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
            ttk.Label(gain_box, textvariable=self.slot_gain_labels[sid], width=8, anchor="e").grid(row=r, column=2, sticky="e")
            r += 1

            ttk.Checkbutton(
                gain_box,
                text=f"CH#{sid} Auto Gain",
                variable=self.slot_autogain_vars[sid],
                command=lambda s_id=sid: self._on_slot_change(s_id),
            ).grid(row=r, column=0, sticky="w")
            ttk.Label(gain_box, textvariable=self.slot_power_labels[sid]).grid(row=r, column=1, sticky="w")
            bar = ttk.Progressbar(gain_box, orient="horizontal", length=90, mode="determinate", maximum=100)
            bar.grid(row=r, column=2, sticky="ew")
            self.slot_bars[sid] = bar
            r += 1

        ttk.Label(gain_box, textvariable=self.status_var, wraplength=470).grid(row=r, column=0, columnspan=3, sticky="w", pady=(4, 0))

        log_box = ttk.LabelFrame(left_col, text="SDR Transmission Logs (Power, Freq & Elapsed Time)", padding=6)
        log_box.grid(row=3, column=0, sticky="nsew")
        log_box.columnconfigure(0, weight=1)
        log_box.rowconfigure(0, weight=1)

        self.log_text = tk.Text(
            log_box,
            height=6,
            bg="#10141c",
            fg="#b8c7e0",
            insertbackground="#ecf1f8",
            relief="flat",
            font=("Consolas", 9),
            state="disabled",
        )
        self.log_text.grid(row=0, column=0, sticky="nsew")

        map_header = ttk.Frame(right_col)
        map_header.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        map_header.columnconfigure(0, weight=1)

        ttk.Label(map_header, textvariable=self.target_header_var, font=("TkDefaultFont", 9, "bold")).grid(row=0, column=0, sticky="w")
        provider_combo = ttk.Combobox(
            map_header,
            textvariable=self.map_provider_var,
            values=["Google Road", "OpenStreetMap"],
            state="readonly",
            width=14,
        )
        provider_combo.grid(row=0, column=1, padx=(6, 4))
        provider_combo.bind("<<ComboboxSelected>>", lambda _e: self._apply_map_provider())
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
                self._map_marker = self.map_widget.set_marker(self.controller.latitude, self.controller.longitude, text="TX Target")
            except Exception:
                self.map_widget = None

        if self.map_widget is None:
            self.map_canvas = tk.Canvas(map_frame, bg="#18202c", highlightthickness=0)
            self.map_canvas.grid(row=0, column=0, sticky="nsew")
            self.map_canvas.bind("<Configure>", lambda _e: self._draw_fallback_map())
            self._draw_fallback_map()

    def _refresh_devices(self) -> None:
        self.device_entries = self.controller.list_connected_sdr_devices()
        self.device_labels = [str(d["label"]) for d in self.device_entries]
        for child in self.winfo_children():
            self._update_device_comboboxes(child)
        for sid, var in self.slot_dev_vars.items():
            if var.get() not in self.device_labels and self.device_labels:
                ch_target = 2 if sid == 2 else 1
                ch_match = next((lbl for lbl in self.device_labels if f"[CH{ch_target}]" in lbl), self.device_labels[0])
                var.set(ch_match)

    def _update_device_comboboxes(self, widget: tk.Misc) -> None:
        for w in widget.winfo_children():
            if isinstance(w, ttk.Combobox) and int(w.cget("width")) == 24:
                w["values"] = self.device_labels
            self._update_device_comboboxes(w)

    def _bind_traces(self) -> None:
        for var in (self.lat_var, self.lon_var, self.alt_var):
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
            self.map_canvas.create_line(x, 0, x, h, fill="#243042")
        for y in range(0, h, step):
            self.map_canvas.create_line(0, y, w, y, fill="#243042")
        cx, cy = w // 2, h // 2
        self.map_canvas.create_oval(cx - 8, cy - 8, cx + 8, cy + 8, fill="#ef4444", outline="white", width=2)
        self.map_canvas.create_text(
            cx, cy - 18,
            text=f"TX Target: {self.lat_var.get().strip()}, {self.lon_var.get().strip()}",
            fill="#ecf1f8",
            font=("TkDefaultFont", 9, "bold"),
        )

    def _apply_map_provider(self) -> None:
        if self.map_widget is None:
            return
        if self.map_provider_var.get() == "OpenStreetMap":
            self.map_widget.set_tile_server("https://a.tile.openstreetmap.org/{z}/{x}/{y}.png")
        else:
            self.map_widget.set_tile_server("https://mt0.google.com/vt/lyrs=m&hl=en&x={x}&y={y}&z={z}&s=Ga")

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
            dur = max(10, int(float(self.duration_var.get().strip())))
        except ValueError as exc:
            self.status_var.set(f"Status: Invalid input value ({exc})")
            return False

        self.controller.default_duration_sec = dur
        self.controller.set_location_and_time(lat, lon, alt)

        for sid in self.slot_dev_vars:
            sel_label = self.slot_dev_vars[sid].get()
            matched = next((d for d in self.device_entries if str(d["label"]) == sel_label), sel_label)
            dev, ch_num, ser, lbl = self.controller.parse_device_selection(matched)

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
                channel_num=ch_num,
                constellation=const,
                tx_enabled=bool(self.slot_tx_vars[sid].get()),
                gain_db=float(self.slot_gain_vars[sid].get()),
                auto_gain_enabled=bool(self.slot_autogain_vars[sid].get()),
                serial_number=ser,
            )
            self.slot_dev_vars[sid].set(lbl)
        return True

    def _on_slot_change(self, _slot_id: int) -> None:
        self._apply_typed_inputs()

    def _on_gain_slide(self, slot_id: int, value: str) -> None:
        gain = float(value)
        self.slot_gain_labels[slot_id].set(f"{gain:.1f} dB")
        self._apply_typed_inputs()

    def _on_connect(self) -> None:
        if not self._apply_typed_inputs():
            return
        self.controller.connect_sdr(
            dry_run=self.dry_run_var.get(),
            sim_duration_sec=int(float(self.duration_var.get().strip() or "90")),
        )

    def _on_start(self) -> None:
        if not self._apply_typed_inputs():
            return
        self.controller.start_tx(
            dry_run=self.dry_run_var.get(),
            overwrite_bins=True,
            sim_duration_sec=int(float(self.duration_var.get().strip() or "90")),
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
                state_str = "ON" if slot.tx_enabled else "OFF"
                self.slot_power_labels[sid].set(
                    f"{slot.device_label} [{slot.constellation.value} {slot.frequency_mhz:.3f}MHz] "
                    f"({state_str}): {slot.estimated_power_dbm:.1f}dBm | {slot.elapsed_tx_sec:.1f}s/{slot.duration_tx_sec:.0f}s"
                )
            if sid in self.slot_bars:
                self.slot_bars[sid]["value"] = max(0.0, min(100.0, (slot.estimated_power_dbm + 145.0) * 1.4))

        self.status_var.set(f"Status: {snap.status_message}")

        if snap.tx_logs:
            self.log_text.configure(state="normal")
            self.log_text.delete("1.0", "end")
            self.log_text.insert("end", "\n".join(snap.tx_logs[-25:]))
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
