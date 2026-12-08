"""Tab 2 — COM port / baud, live NMEA, fix status, received-position map."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QGroupBox,
    QLabel,
    QPushButton,
    QComboBox,
    QPlainTextEdit,
    QMessageBox,
)

from gnss_lab.app_controller import AppController
from gnss_lab.domain.enums import FixQuality
from .map_widget import MapPanel


class ReceiverTab(QWidget):
    def __init__(self, controller: AppController):
        super().__init__()
        self.controller = controller
        root = QHBoxLayout(self)
        root.setSpacing(16)

        # ── Left: serial + status ───────────────────────────
        left = QVBoxLayout()
        left.setSpacing(12)

        port_box = QGroupBox("Serial Connection")
        port_form = QFormLayout(port_box)

        self.cmb_port = QComboBox()
        self.cmb_port.setEditable(True)
        port_form.addRow("COM / Port:", self.cmb_port)

        self.cmb_baud = QComboBox()
        for b in (4800, 9600, 19200, 38400, 57600, 115200):
            self.cmb_baud.addItem(str(b))
        self.cmb_baud.setCurrentText("9600")
        port_form.addRow("Baud rate:", self.cmb_baud)

        btn_row = QHBoxLayout()
        btn_refresh = QPushButton("Refresh Ports")
        btn_refresh.setObjectName("secondary")
        btn_refresh.clicked.connect(self._refresh_ports)
        self.btn_connect = QPushButton("Connect")
        self.btn_connect.setObjectName("success")
        self.btn_connect.clicked.connect(self._connect)
        self.btn_mock = QPushButton("Use Mock NMEA")
        self.btn_mock.setObjectName("secondary")
        self.btn_mock.clicked.connect(self._connect_mock)
        self.btn_disconnect = QPushButton("Disconnect")
        self.btn_disconnect.setObjectName("danger")
        self.btn_disconnect.clicked.connect(self._disconnect)
        self.btn_disconnect.setEnabled(False)
        btn_row.addWidget(btn_refresh)
        btn_row.addWidget(self.btn_connect)
        btn_row.addWidget(self.btn_mock)
        btn_row.addWidget(self.btn_disconnect)
        port_form.addRow(btn_row)
        left.addWidget(port_box)

        # Fix status
        fix_box = QGroupBox("Fix Status")
        fix_form = QFormLayout(fix_box)
        self.lbl_conn = QLabel("Disconnected")
        self.lbl_conn.setObjectName("status_err")
        self.lbl_fix = QLabel("—")
        self.lbl_system = QLabel("—")
        self.lbl_lat = QLabel("—")
        self.lbl_lon = QLabel("—")
        self.lbl_alt = QLabel("—")
        self.lbl_sats = QLabel("—")
        self.lbl_hdop = QLabel("—")
        self.lbl_age = QLabel("—")

        fix_form.addRow("Connection:", self.lbl_conn)
        fix_form.addRow("Fix Quality:", self.lbl_fix)
        fix_form.addRow("System:", self.lbl_system)
        fix_form.addRow("Latitude:", self.lbl_lat)
        fix_form.addRow("Longitude:", self.lbl_lon)
        fix_form.addRow("Altitude:", self.lbl_alt)
        fix_form.addRow("Satellites:", self.lbl_sats)
        fix_form.addRow("HDOP:", self.lbl_hdop)
        fix_form.addRow("Data Age:", self.lbl_age)
        left.addWidget(fix_box)

        # Raw NMEA
        nmea_box = QGroupBox("Raw NMEA (latest)")
        nmea_lay = QVBoxLayout(nmea_box)
        self.txt_nmea = QPlainTextEdit()
        self.txt_nmea.setReadOnly(True)
        self.txt_nmea.setMaximumBlockCount(80)
        self.txt_nmea.setPlaceholderText("NMEA sentences will appear here…")
        nmea_lay.addWidget(self.txt_nmea)
        left.addWidget(nmea_box)

        left.addStretch()
        root.addLayout(left, stretch=2)

        # ── Right: map ──────────────────────────────────────
        right = QVBoxLayout()
        self.map = MapPanel(title="Received Position")
        right.addWidget(self.map)
        note = QLabel(
            "Map shows the position reported by the receiver.\n"
            "Fix is acquired when quality ≠ No Fix and coordinates are valid."
        )
        note.setObjectName("subtitle")
        note.setAlignment(Qt.AlignCenter)
        note.setWordWrap(True)
        right.addWidget(note)
        root.addLayout(right, stretch=3)

        self._refresh_ports()
        controller.gnss_position.connect(self._on_position)
        controller.nmea_line.connect(self._on_nmea)

    def _refresh_ports(self) -> None:
        ports = self.controller.list_serial_ports()
        current = self.cmb_port.currentText()
        self.cmb_port.clear()
        if ports:
            self.cmb_port.addItems(ports)
        else:
            self.cmb_port.addItem("")  # allow typing
        if current:
            idx = self.cmb_port.findText(current)
            if idx >= 0:
                self.cmb_port.setCurrentIndex(idx)
            else:
                self.cmb_port.setEditText(current)

    def _set_connected_ui(self, connected: bool, label: str = "") -> None:
        self.btn_connect.setEnabled(not connected)
        self.btn_mock.setEnabled(not connected)
        self.btn_disconnect.setEnabled(connected)
        self.cmb_port.setEnabled(not connected)
        self.cmb_baud.setEnabled(not connected)
        if connected:
            self.lbl_conn.setText(label or "Connected")
            self.lbl_conn.setObjectName("status_ok")
        else:
            self.lbl_conn.setText("Disconnected")
            self.lbl_conn.setObjectName("status_err")
            self.lbl_fix.setText("—")
            self.lbl_system.setText("—")
            self.lbl_lat.setText("—")
            self.lbl_lon.setText("—")
            self.lbl_alt.setText("—")
            self.lbl_sats.setText("—")
            self.lbl_hdop.setText("—")
            self.lbl_age.setText("—")
            self.map.update_position(None, None, valid=False)
        self.lbl_conn.style().unpolish(self.lbl_conn)
        self.lbl_conn.style().polish(self.lbl_conn)

    def _connect(self) -> None:
        port = self.cmb_port.currentText().strip()
        if not port:
            QMessageBox.warning(self, "Port", "Select or type a COM / serial port.")
            return
        try:
            baud = int(self.cmb_baud.currentText())
        except ValueError:
            baud = 9600
        ok = self.controller.connect_receiver(port, baud)
        if ok:
            self._set_connected_ui(True, f"Serial {port} @ {baud}")
        else:
            QMessageBox.warning(
                self,
                "Connection",
                f"Could not open {port}.\nCheck cable, permissions, or try Mock NMEA.",
            )

    def _connect_mock(self) -> None:
        ok = self.controller.connect_receiver_mock()
        if ok:
            self._set_connected_ui(True, "Mock NMEA stream")
        else:
            QMessageBox.warning(self, "Mock", "Failed to start mock NMEA generator.")

    def _disconnect(self) -> None:
        self.controller.disconnect_receiver()
        self._set_connected_ui(False)

    def _on_position(self, pos) -> None:
        if not pos:
            return
        self.lbl_fix.setText(pos.fix_quality.value)
        if pos.fix_quality != FixQuality.NO_FIX and pos.valid:
            self.lbl_fix.setStyleSheet("color: #00ba7c; font-weight: 600;")
        else:
            self.lbl_fix.setStyleSheet("color: #ffad1f; font-weight: 600;")

        self.lbl_system.setText(pos.constellation.value)
        if pos.valid and pos.latitude is not None:
            self.lbl_lat.setText(f"{pos.latitude:.6f} °")
            self.lbl_lon.setText(f"{pos.longitude:.6f} °")
            self.lbl_alt.setText(
                f"{pos.altitude_m:.1f} m" if pos.altitude_m is not None else "—"
            )
        else:
            self.lbl_lat.setText("No valid fix")
            self.lbl_lon.setText("—")
            self.lbl_alt.setText("—")

        self.lbl_sats.setText(
            f"{pos.satellites_used} used / {pos.satellites_in_view} in view"
        )
        self.lbl_hdop.setText(f"{pos.hdop:.1f}" if pos.hdop is not None else "—")
        self.lbl_age.setText(f"{pos.data_age_s:.1f} s")

        extra = pos.constellation.value
        if pos.is_mock:
            extra += " · mock"
        self.map.update_position(
            pos.latitude if pos.valid else None,
            pos.longitude if pos.valid else None,
            pos.altitude_m,
            valid=pos.valid and pos.fix_quality != FixQuality.NO_FIX,
            extra=extra,
        )

    def _on_nmea(self, line: str) -> None:
        if line:
            self.txt_nmea.appendPlainText(line)
