from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Callable, Dict, List, Optional, Set, Tuple
import urllib.request

import numpy as np

try:
    import serial  # type: ignore
    import serial.tools.list_ports  # type: ignore
except ImportError:
    serial = None


class SdrDeviceType(str, Enum):
    BLADERF = "bladeRF"
    HACKRF = "HackRF"


class ConstellationType(str, Enum):
    GPS = "GPS"
    GLONASS = "GLONASS"
    BEIDOU = "BeiDou"


@dataclass
class SdrSlotState:
    slot_id: int
    device_type: SdrDeviceType = SdrDeviceType.BLADERF
    channel_num: int = 1
    constellation: ConstellationType = ConstellationType.GPS
    tx_enabled: bool = True
    gain_db: float = 20.0
    auto_gain_enabled: bool = False
    serial_number: str = ""
    device_label: str = "bladeRF#0 [CH1]"
    frequency_mhz: float = 1575.42
    sample_rate_hz: int = 2_600_000
    estimated_power_dbm: float = -140.0
    sense_level_dbm: float = -118.0
    signal_sensed: bool = False
    iq_file_path: str = "data/iq_cache/gps_l1.bin"
    active_mode_info: str = "Idle"
    elapsed_tx_sec: float = 0.0
    duration_tx_sec: float = 90.0
    last_log_line: str = ""


@dataclass
class SdrTelemetry:
    slots: List[SdrSlotState]
    latitude: float
    longitude: float
    altitude_m: float
    sim_time_utc: str
    use_pc_utc: bool
    connected: bool
    transmitting: bool
    status_message: str
    tx_logs: List[str] = field(default_factory=list)


@dataclass
class Zedf9pFixState:
    connected: bool = False
    port: str = ""
    baudrate: int = 115200
    fix_quality: str = "No Fix"
    fix_sources: List[str] = field(default_factory=list)
    active_talkers: List[str] = field(default_factory=list)
    constellation_sats: Dict[str, int] = field(
        default_factory=lambda: {"GPS": 0, "GLONASS": 0, "BeiDou": 0, "Galileo": 0}
    )
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    altitude_m: Optional[float] = None
    utc_time: str = "--:--:--"
    last_sentence: str = ""
    decoded_count: int = 0
    status_message: str = "Disconnected"


def _free_space_bytes(path: Path) -> int:
    try:
        probe = path if path.exists() else path.parent
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        return int(shutil.disk_usage(str(probe)).free)
    except Exception:
        return 0


class SdrGnssController:
    """Controller managing per-channel SDR selection, automatic disk space & old-file cleanup,
    isolated per-channel IQ file updates on Start, ephemeris-matched time, and per-SDR logs.
    """

    CONSTELLATION_FREQ_MHZ: Dict[ConstellationType, float] = {
        ConstellationType.GPS: 1575.42,
        ConstellationType.GLONASS: 1602.00,
        ConstellationType.BEIDOU: 1561.098,
    }

    CONSTELLATION_FILE_NAME: Dict[ConstellationType, str] = {
        ConstellationType.GPS: "gps_l1.bin",
        ConstellationType.GLONASS: "glonass_l1.bin",
        ConstellationType.BEIDOU: "beidou_b1i.bin",
    }

    CONSTELLATION_SAMPLE_RATE_HZ: Dict[ConstellationType, int] = {
        ConstellationType.GPS: 2_600_000,
        ConstellationType.GLONASS: 10_000_000,
        ConstellationType.BEIDOU: 5_000_000,
    }

    DEFAULT_NAV_CANDIDATES = [
        "data/ephemeris/latest_brdc.rnx",
        "/tmp/gps-sdr-sim/brdc0010.22n",
        "/tmp/brdc0010.22n",
        "brdc0010.22n",
    ]

    GPS_SIM_CANDIDATES = [
        "/usr/local/bin/gps-sdr-sim",
        "/tmp/gps-sdr-sim/gps-sdr-sim",
    ]

    RS_REPO_CANDIDATES = [
        "/tmp/gnss-signal-simulator-rs",
        "/opt/gnss-signal-simulator-rs",
    ]

    TALKER_TO_CONSTELLATION = {
        "GP": "GPS",
        "GL": "GLONASS",
        "GB": "BeiDou",
        "BD": "BeiDou",
        "GA": "Galileo",
    }

    DEFAULT_EPHEMERIS_UTC = datetime(2025, 6, 5, 10, 5, 30, tzinfo=timezone.utc)

    def __init__(
        self,
        on_update: Optional[Callable[[SdrTelemetry], None]] = None,
        on_f9p_update: Optional[Callable[[Zedf9pFixState], None]] = None,
    ) -> None:
        self.iq_dir: Path = self._select_best_iq_dir(required_bytes=0)

        self.slots: List[SdrSlotState] = [
            SdrSlotState(
                slot_id=1,
                device_type=SdrDeviceType.BLADERF,
                channel_num=1,
                constellation=ConstellationType.GPS,
                tx_enabled=True,
                gain_db=20.0,
                auto_gain_enabled=False,
                device_label="bladeRF#0 [CH1]",
                frequency_mhz=1575.42,
                sample_rate_hz=2_600_000,
                iq_file_path=self._bin_path_for(ConstellationType.GPS),
            ),
            SdrSlotState(
                slot_id=2,
                device_type=SdrDeviceType.BLADERF,
                channel_num=2,
                constellation=ConstellationType.GLONASS,
                tx_enabled=False,
                gain_db=15.0,
                auto_gain_enabled=False,
                device_label="bladeRF#0 [CH2]",
                frequency_mhz=1602.00,
                sample_rate_hz=10_000_000,
                iq_file_path=self._bin_path_for(ConstellationType.GLONASS),
            ),
        ]

        self.target_rx_dbm: float = -90.0
        self.noise_floor_dbm: float = -118.0
        self.default_duration_sec: int = 90
        self._last_dry_run: bool = False

        self.latitude: float = 30.2960
        self.longitude: float = 31.2680
        self.altitude_m: float = 25.0
        self.use_pc_utc: bool = False
        self.sim_time_utc: str = self.DEFAULT_EPHEMERIS_UTC.strftime("%Y-%m-%d %H:%M:%S UTC")

        self.connected: bool = False
        self.transmitting: bool = False
        self._status: str = "Disconnected"
        self.tx_logs: List[str] = []

        self.on_update = on_update
        self.on_f9p_update = on_f9p_update

        self._tx_running = False
        self._tx_thread: Optional[threading.Thread] = None
        self._tx_start_monotonic: float = 0.0
        self._tx_finished_logged: bool = False
        self._processes: List[subprocess.Popen] = []

        self.f9p_state = Zedf9pFixState()
        self._f9p_running = False
        self._f9p_thread: Optional[threading.Thread] = None
        self._f9p_serial = None
        self._observed_constellations: Set[str] = set()
        self._observed_talkers: Set[str] = set()

        self._sync_slot_metadata()

    def _bin_path_for(self, const: ConstellationType) -> str:
        return str(self.iq_dir / self.CONSTELLATION_FILE_NAME[const])

    @staticmethod
    def _remove_file_if_exists(path: Path) -> None:
        try:
            if path.exists() or path.is_symlink():
                path.unlink()
        except Exception:
            pass

    def _cleanup_old_iq_files(self, keep_bin: Optional[Path] = None, rs_repo: Optional[Path] = None) -> None:
        known_names = set(self.CONSTELLATION_FILE_NAME.values())
        search_dirs = [Path("/tmp"), self.iq_dir, Path("data/iq_cache")]
        for d in search_dirs:
            if not d.is_dir():
                continue
            for item in d.iterdir():
                if not item.is_file():
                    continue
                if keep_bin is not None and item.resolve() == keep_bin.resolve():
                    continue
                if item.name in known_names or item.suffix.lower() in {".c8", ".iq8", ".bin"}:
                    self._remove_file_if_exists(item)

        if rs_repo is not None:
            gen_dir = rs_repo / "generated_files"
            if gen_dir.is_dir():
                for item in gen_dir.iterdir():
                    if item.is_file():
                        self._remove_file_if_exists(item)

    def _select_best_iq_dir(self, required_bytes: int = 0) -> Path:
        candidates: List[Path] = []
        env_dir = os.environ.get("GNSS_IQ_DIR", "").strip()
        if env_dir:
            candidates.append(Path(env_dir))
        candidates.append(Path("data/iq_cache"))
        candidates.append(Path("/tmp/gnss_iq"))

        margin_bytes = 256 * 1024 * 1024  # 256 MB safety buffer
        needed = required_bytes + margin_bytes

        best_path: Optional[Path] = None
        best_free = -1

        for cand in candidates:
            try:
                cand.mkdir(parents=True, exist_ok=True)
                free_b = _free_space_bytes(cand)
                if free_b > best_free:
                    best_free = free_b
                    best_path = cand
                if required_bytes > 0 and free_b >= needed:
                    return cand
            except Exception:
                continue

        fallback = best_path if best_path is not None else Path("data/iq_cache")
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback

    def _estimate_sc16q11_bytes(self, sample_rate_hz: int, duration_sec: int) -> int:
        bin_bytes = int(sample_rate_hz) * max(10, int(duration_sec)) * 4
        return int(bin_bytes * 1.5)

    def _fit_duration_to_free_space(self, target_dir: Path, sample_rate_hz: int, requested_sec: int) -> int:
        free_b = _free_space_bytes(target_dir)
        usable_b = int(free_b * 0.80) - (128 * 1024 * 1024)
        bytes_per_sec = max(1, int(sample_rate_hz) * 6)
        if usable_b <= 0:
            return max(10, min(requested_sec, 15))
        max_sec = usable_b // bytes_per_sec
        if max_sec < requested_sec:
            fitted = max(10, int(max_sec))
            msg = (
                f"[Auto-Disk] Limited free space on {target_dir} ({free_b / (1024**3):.2f} GB free): "
                f"adjusting IQ duration from {requested_sec}s to {fitted}s."
            )
            print(msg, flush=True)
            self.append_log(msg)
            return fitted
        return requested_sec

    @staticmethod
    def _format_utc_now() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    def append_log(self, msg: str) -> None:
        stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
        line = f"[{stamp}] {msg}"
        self.tx_logs.append(line)
        if len(self.tx_logs) > 300:
            self.tx_logs.pop(0)

    def resolve_active_utc_datetime(self) -> datetime:
        if self.use_pc_utc:
            now_dt = datetime.now(timezone.utc)
            self.sim_time_utc = now_dt.strftime("%Y-%m-%d %H:%M:%S UTC")
            return now_dt

        cleaned = self.sim_time_utc.replace("UTC", "").strip()
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d,%H:%M:%S"):
            try:
                return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
        return self.DEFAULT_EPHEMERIS_UTC

    def update_ephemeris(self, on_progress: Optional[Callable[[str], None]] = None) -> Tuple[bool, str]:
        eph_dir = Path("data/ephemeris")
        eph_dir.mkdir(parents=True, exist_ok=True)
        out_rnx = eph_dir / "latest_brdc.rnx"

        now_utc = datetime.now(timezone.utc)
        yyyy = now_utc.strftime("%Y")
        yy = now_utc.strftime("%y")
        jjj = now_utc.strftime("%j")

        urls = [
            f"https://cddis.nasa.gov/archive/gnss/data/daily/{yyyy}/{jjj}/{yy}p/BRDC00IGS_R_{yyyy}{jjj}0000_01D_MN.rnx.gz",
            f"https://cddis.nasa.gov/archive/gnss/data/daily/{yyyy}/brdc/brdc{jjj}0.{yy}n.gz",
        ]

        for url in urls:
            msg = f"Checking ephemeris source: {url.split('/')[-1]}..."
            print(msg, flush=True)
            if on_progress:
                on_progress(msg)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "GNSS-Sim-Lab/2.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    raw = resp.read()
                if len(raw) > 200:
                    data = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
                    out_rnx.write_bytes(data)
                    for mirror in ("/tmp/brdc0010.22n", "/tmp/gps-sdr-sim/brdc0010.22n"):
                        try:
                            p = Path(mirror)
                            p.parent.mkdir(parents=True, exist_ok=True)
                            p.write_bytes(data)
                        except OSError:
                            pass
                    done_msg = f"Ephemeris updated ({len(data)} bytes) -> {out_rnx}"
                    print(done_msg, flush=True)
                    self.append_log(done_msg)
                    return True, done_msg
            except Exception as exc:
                err_msg = f"Source {url.split('/')[-1]} unavailable: {exc}"
                print(err_msg, flush=True)
                if on_progress:
                    on_progress(err_msg)

        existing = self._find_nav_file()
        if existing:
            cache_msg = f"Using existing ephemeris file: {existing}"
            print(cache_msg, flush=True)
            self.append_log(cache_msg)
            return True, cache_msg

        fail_msg = "Ephemeris download failed and no local RINEX file was found."
        print(fail_msg, flush=True)
        self.append_log(fail_msg)
        return False, fail_msg
    def fetch_and_apply_ephemeris(
            self, on_progress: Optional[Callable[[str], None]] = None
        ) -> Tuple[bool, str, Optional[str]]:
            ok, msg = self.update_ephemeris(on_progress=on_progress)
            active_nav = self._find_nav_file()
            if ok and active_nav:
                info = f"{msg} | Active nav: {active_nav}"
                self._status = info
                self._emit_telemetry()
                return True, info, active_nav
            return ok, msg, active_nav
    @staticmethod
    def _format_bladerf_label(idx: int, ch: int, serial: str = "") -> str:
        if serial:
            return f"bladeRF#{idx} ({serial[-6:]}) [CH{ch}]"
        return f"bladeRF#{idx} [CH{ch}]"

    @staticmethod
    def list_connected_sdr_devices() -> List[Dict[str, object]]:
        devices: List[Dict[str, object]] = []
        bladerf_entries: List[Tuple[int, str]] = []

        try:
            res = subprocess.run(["bladeRF-cli", "-p"], capture_output=True, text=True, timeout=5)
            out = (res.stdout or "") + "\n" + (res.stderr or "")
            current_idx = 0
            for line in out.splitlines():
                m_idx = re.match(r"^\s*\[(\d+)\]\s+Backend:", line)
                if m_idx:
                    current_idx = int(m_idx.group(1))
                    if not any(i == current_idx for i, _ in bladerf_entries):
                        bladerf_entries.append((current_idx, ""))
                m_ser = re.search(r"Serial\s*#?\s*:\s*([A-Za-z0-9]+)", line, re.IGNORECASE)
                if m_ser:
                    ser_val = m_ser.group(1).strip()
                    if bladerf_entries:
                        last_i, _ = bladerf_entries[-1]
                        bladerf_entries[-1] = (last_i, ser_val)
                    else:
                        bladerf_entries.append((current_idx, ser_val))
        except Exception:
            pass

        if not bladerf_entries and shutil.which("bladeRF-cli"):
            bladerf_entries = [(0, "")]

        for idx, ser in bladerf_entries:
            for ch in (1, 2):
                devices.append(
                    {
                        "label": SdrGnssController._format_bladerf_label(idx, ch, ser),
                        "device_type": SdrDeviceType.BLADERF,
                        "channel_num": ch,
                        "serial_number": ser,
                    }
                )

        try:
            res = subprocess.run(["hackrf_info"], capture_output=True, text=True, timeout=5)
            out = (res.stdout or "") + "\n" + (res.stderr or "")
            serials = re.findall(r"Serial number:\s*([A-Za-z0-9]+)", out, re.IGNORECASE)
            if serials:
                for idx, ser in enumerate(serials):
                    devices.append(
                        {
                            "label": f"HackRF#{idx} ({ser[-6:]}) [CH1]",
                            "device_type": SdrDeviceType.HACKRF,
                            "channel_num": 1,
                            "serial_number": ser.strip(),
                        }
                    )
            elif "Found HackRF" in out:
                devices.append(
                    {
                        "label": "HackRF#0 [CH1]",
                        "device_type": SdrDeviceType.HACKRF,
                        "channel_num": 1,
                        "serial_number": "",
                    }
                )
        except Exception:
            pass

        if not devices:
            for ch in (1, 2):
                devices.append(
                    {
                        "label": f"bladeRF#0 [CH{ch}]",
                        "device_type": SdrDeviceType.BLADERF,
                        "channel_num": ch,
                        "serial_number": "",
                    }
                )

        return devices

    @staticmethod
    def parse_device_selection(
        selection: object,
        fallback_type: SdrDeviceType = SdrDeviceType.BLADERF,
        fallback_ch: int = 1,
        fallback_serial: str = "",
    ) -> Tuple[SdrDeviceType, int, str, str]:
        if isinstance(selection, dict):
            raw_type = selection.get("device_type", fallback_type)
            dev_type = raw_type if isinstance(raw_type, SdrDeviceType) else SdrDeviceType(str(raw_type))
            ch = 2 if int(selection.get("channel_num", fallback_ch)) == 2 else 1
            ser = str(selection.get("serial_number", fallback_serial)).strip()
            lbl = str(selection.get("label") or "").strip()
            if not lbl:
                lbl = (
                    SdrGnssController._format_bladerf_label(0, ch, ser)
                    if dev_type == SdrDeviceType.BLADERF
                    else f"HackRF#0 ({ser[-6:]}) [CH1]" if ser else "HackRF#0 [CH1]"
                )
            return dev_type, ch, ser, lbl

        if isinstance(selection, SdrDeviceType):
            ch_num = 2 if fallback_ch == 2 else 1
            lbl = (
                SdrGnssController._format_bladerf_label(0, ch_num, fallback_serial)
                if selection == SdrDeviceType.BLADERF
                else "HackRF#0 [CH1]"
            )
            return selection, ch_num, fallback_serial, lbl

        text = str(selection or "").strip()
        ch_match = re.search(r"(?:CH|CHANNEL)\s*([12])", text, re.IGNORECASE)
        ch_num = int(ch_match.group(1)) if ch_match else (2 if fallback_ch == 2 else 1)

        if "hackrf" in text.lower():
            dev_type = SdrDeviceType.HACKRF
            ch_num = 1
        elif "bladerf" in text.lower() or ch_match is not None:
            dev_type = SdrDeviceType.BLADERF
        else:
            dev_type = fallback_type

        ser_match = re.search(r"\(([0-9a-fA-F]{6,})\)", text)
        serial_num = ser_match.group(1) if ser_match else fallback_serial
        idx_match = re.search(r"#(\d+)", text)
        dev_idx = int(idx_match.group(1)) if idx_match else 0

        if dev_type == SdrDeviceType.BLADERF:
            formatted_label = SdrGnssController._format_bladerf_label(dev_idx, ch_num, serial_num)
        else:
            formatted_label = f"HackRF#{dev_idx} ({serial_num[-6:]}) [CH1]" if serial_num else f"HackRF#{dev_idx} [CH1]"
        return dev_type, ch_num, serial_num, formatted_label

    @staticmethod
    def _parse_coord_float(value: object, name: str) -> float:
        raw = str(value).strip().replace(",", ".")
        while ".." in raw:
            raw = raw.replace("..", ".")
        if raw in ("", ".", "-", "+"):
            raise ValueError(f"Invalid {name} coordinate: {value!r}")
        return float(raw)

    def set_location_and_time(
        self,
        lat: object,
        lon: object,
        alt_m: object,
        time_str: Optional[str] = None,
        use_pc_utc: Optional[bool] = None,
    ) -> None:
        lat_f = self._parse_coord_float(lat, "latitude")
        lon_f = self._parse_coord_float(lon, "longitude")
        alt_f = self._parse_coord_float(alt_m, "altitude")
        if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
            raise ValueError(f"Invalid lat/lon coordinates: ({lat_f}, {lon_f})")

        self.latitude = lat_f
        self.longitude = lon_f
        self.altitude_m = alt_f
        if use_pc_utc is not None:
            self.use_pc_utc = bool(use_pc_utc)
        if time_str and str(time_str).strip():
            self.sim_time_utc = str(time_str).strip()
        elif not self.use_pc_utc:
            self.sim_time_utc = self.DEFAULT_EPHEMERIS_UTC.strftime("%Y-%m-%d %H:%M:%S UTC")

    def _max_gain_for(self, dev: SdrDeviceType) -> float:
        return 60.0 if dev == SdrDeviceType.BLADERF else 47.0

    def _sync_slot_metadata(self) -> None:
        for slot in self.slots:
            slot.frequency_mhz = self.CONSTELLATION_FREQ_MHZ[slot.constellation]
            slot.iq_file_path = self._bin_path_for(slot.constellation)
            slot.sample_rate_hz = self.CONSTELLATION_SAMPLE_RATE_HZ[slot.constellation]
            slot.channel_num = 2 if slot.channel_num == 2 else 1
            if not slot.device_label or "SdrDeviceType." in slot.device_label:
                slot.device_label = self._format_bladerf_label(0, slot.channel_num, slot.serial_number)
            max_g = self._max_gain_for(slot.device_type)
            slot.gain_db = max(0.0, min(max_g, slot.gain_db))

    def configure_slot(
        self,
        slot_id: int,
        device_type: object,
        constellation: ConstellationType,
        tx_enabled: bool,
        gain_db: float,
        auto_gain_enabled: bool,
        serial_number: str = "",
        channel_num: Optional[int] = None,
    ) -> None:
        for slot in self.slots:
            if slot.slot_id == slot_id:
                parsed_type, parsed_ch, parsed_ser, parsed_label = self.parse_device_selection(
                    device_type,
                    fallback_type=slot.device_type,
                    fallback_ch=channel_num if channel_num in (1, 2) else slot.channel_num,
                    fallback_serial=serial_number or slot.serial_number,
                )
                slot.device_type = parsed_type
                slot.channel_num = channel_num if channel_num in (1, 2) else parsed_ch
                slot.constellation = ConstellationType(constellation)
                slot.tx_enabled = bool(tx_enabled)
                slot.auto_gain_enabled = bool(auto_gain_enabled)
                slot.serial_number = parsed_ser
                slot.device_label = parsed_label
                max_g = self._max_gain_for(slot.device_type)
                slot.gain_db = max(0.0, min(max_g, float(gain_db)))
                slot.frequency_mhz = self.CONSTELLATION_FREQ_MHZ[slot.constellation]
                slot.iq_file_path = self._bin_path_for(slot.constellation)
                slot.sample_rate_hz = self.CONSTELLATION_SAMPLE_RATE_HZ[slot.constellation]

    def _bladerf_cli_base_args(self, serial_number: str = "") -> List[str]:
        if serial_number:
            return ["bladeRF-cli", "-d", f"*:serial={serial_number}"]
        return ["bladeRF-cli"]

    def _stop_bladerf_quietly(self, serial_number: str = "") -> None:
        try:
            args = self._bladerf_cli_base_args(serial_number) + ["-e", "tx stop;"]
            subprocess.run(args, capture_output=True, text=True, timeout=5)
        except Exception:
            pass

    def _build_bladerf_channel_script(self, bslot: SdrSlotState, include_start: bool = False) -> str:
        ch_num = 2 if bslot.channel_num == 2 else 1
        freq_hz = int(round(bslot.frequency_mhz * 1_000_000))
        sr_hz = int(bslot.sample_rate_hz)
        gain_int = int(round(max(-20.0, min(60.0, bslot.gain_db))))
        parts = [
            f"set frequency tx{ch_num} {freq_hz}",
            f"set samplerate tx{ch_num} {sr_hz}",
            f"set gain tx{ch_num} {gain_int}",
        ]
        if include_start:
            parts.append(f"tx config channel={ch_num} file={bslot.iq_file_path} format=bin repeat=0")
            parts.append("tx start")
            parts.append("tx wait")
        return "; ".join(parts) + ";"

    def _apply_bladerf_rf_config(self, bslot: SdrSlotState) -> bool:
        ch_num = 2 if bslot.channel_num == 2 else 1
        freq_hz = int(round(bslot.frequency_mhz * 1_000_000))
        sr_hz = int(bslot.sample_rate_hz)
        gain_int = int(round(max(-20.0, min(60.0, bslot.gain_db))))
        cmd_str = self._build_bladerf_channel_script(bslot, include_start=False)
        msg = (
            f"[RF Config] {bslot.device_label} -> tx{ch_num} "
            f"freq={bslot.frequency_mhz:.3f}MHz ({freq_hz}Hz), sr={sr_hz}, gain={gain_int}dB"
        )
        print(msg, flush=True)
        self.append_log(msg)
        try:
            args = self._bladerf_cli_base_args(bslot.serial_number) + ["-e", cmd_str]
            res = subprocess.run(args, text=True, timeout=10)
            return res.returncode == 0
        except Exception as exc:
            err_msg = f"[RF Config Error] {bslot.device_label}: {exc}"
            print(err_msg, flush=True)
            self.append_log(err_msg)
            return False

    def _selected_constellations_for_connect(self) -> Set[ConstellationType]:
        enabled = [s for s in self.slots if s.tx_enabled]
        if enabled:
            return {s.constellation for s in enabled}
        return {self.slots[0].constellation} if self.slots else {ConstellationType.GPS}

    def connect_sdr(self, dry_run: bool = False, sim_duration_sec: Optional[int] = None) -> bool:
        self._last_dry_run = bool(dry_run)
        if sim_duration_sec is not None:
            self.default_duration_sec = max(10, int(sim_duration_sec))
        self._sync_slot_metadata()
        self.resolve_active_utc_datetime()

        target_consts = self._selected_constellations_for_connect()
        self.generate_and_overwrite_iq_files(
            sim_duration_sec=self.default_duration_sec,
            overwrite=True,
            target_constellations=target_consts,
        )

        if dry_run:
            self.connected = True
            self._status = f"Connected (Dry Run) -> {', '.join(c.value for c in target_consts)}"
            print(f"[Connect] {self._status}", flush=True)
            self.append_log(self._status)
            self._emit_telemetry()
            return True

        needed_devs = {s.device_type for s in self.slots if s.tx_enabled} or {self.slots[0].device_type}
        missing_tools: List[str] = []
        for dev in needed_devs:
            tool = "bladeRF-cli" if dev == SdrDeviceType.BLADERF else "hackrf_info"
            args = [tool, "--version"] if tool == "bladeRF-cli" else [tool]
            try:
                res = subprocess.run(args, capture_output=True, text=True, timeout=6)
                if res.returncode != 0:
                    missing_tools.append(tool)
            except FileNotFoundError:
                missing_tools.append(tool)
            except Exception as exc:
                missing_tools.append(f"{tool} ({exc})")

        if missing_tools:
            self.connected = False
            self._status = f"Error: missing/failed CLI tool(s): {', '.join(missing_tools)}"
            print(f"[Connect Error] {self._status}", flush=True)
            self.append_log(self._status)
            self._emit_telemetry()
            return False

        for s in self.slots:
            if s.tx_enabled and s.device_type == SdrDeviceType.BLADERF:
                self._stop_bladerf_quietly(s.serial_number)
                self._apply_bladerf_rf_config(s)

        self.connected = True
        self._status = f"Connected -> Updated {', '.join(c.value for c in target_consts)}"
        print(f"[Connect] {self._status}", flush=True)
        self.append_log(self._status)
        self._emit_telemetry()
        return True

    def disconnect_sdr(self) -> None:
        self.stop_tx()
        self.connected = False
        for slot in self.slots:
            slot.active_mode_info = "Disconnected"
        self._status = "Disconnected"
        print("[Disconnect] SDR disconnected.", flush=True)
        self.append_log("SDR disconnected.")
        self._emit_telemetry()

    def _find_nav_file(self, nav_file: Optional[str] = None) -> Optional[str]:
        candidates = ([nav_file] if nav_file else []) + self.DEFAULT_NAV_CANDIDATES
        for cand in candidates:
            if cand and Path(cand).is_file() and Path(cand).stat().st_size > 1000:
                return str(Path(cand).resolve())
        return None

    def _find_rs_ephemeris_file(self, rs_repo: Path) -> Optional[str]:
        candidates = [
            "data/ephemeris/latest_brdc.rnx",
            str(rs_repo / "Rinex_Data" / "BRDC00IGS_R_20251560000_01D_MN.rnx"),
            str(rs_repo / "EphData" / "BRDC00IGS_R_20251560000_01D_MN.rnx"),
            "/tmp/BRDC00IGS_R_latest.rnx",
        ]
        for cand in candidates:
            if cand and Path(cand).is_file() and Path(cand).stat().st_size > 1000:
                return str(Path(cand).resolve())
        return None

    def _find_gps_sdr_sim(self) -> Optional[Path]:
        for cand in self.GPS_SIM_CANDIDATES:
            p = Path(cand)
            if p.is_file() and os.access(p, os.X_OK):
                return p
        found = shutil.which("gps-sdr-sim")
        return Path(found) if found else None

    def _find_rs_simulator(self) -> Optional[tuple[Path, Path]]:
        for repo_str in self.RS_REPO_CANDIDATES:
            repo = Path(repo_str)
            bin_path = repo / "target" / "release" / "gnss_rust"
            if bin_path.is_file() and os.access(bin_path, os.X_OK):
                return repo, bin_path
        return None

    @staticmethod
    def _ca_prn_chips(tap1: int = 1, tap2: int = 5) -> np.ndarray:
        g1 = np.ones(10, dtype=np.int8)
        g2 = np.ones(10, dtype=np.int8)
        chips = np.zeros(1023, dtype=np.float64)
        for idx in range(1023):
            ca_bit = g1[9] ^ (g2[tap1] ^ g2[tap2])
            chips[idx] = -1.0 if ca_bit else 1.0
            g1_fb = g1[2] ^ g1[9]
            g1[1:] = g1[:-1]
            g1[0] = g1_fb
            g2_fb = g2[1] ^ g2[2] ^ g2[5] ^ g2[7] ^ g2[8] ^ g2[9]
            g2[1:] = g2[:-1]
            g2[0] = g2_fb
        return chips

    def _write_sc16q11_file(
        self,
        out_path: Path,
        sample_rate: int,
        duration_sec: float,
        chip_rate_hz: float,
        freq_offset_hz: float,
        amplitude: int,
        prn_shift: int,
    ) -> None:
        total_samples = max(1024, int(sample_rate * duration_sec))
        chunk_samples = 131_072
        lat_rad = np.radians(self.latitude)
        lon_rad = np.radians(self.longitude)
        alt_term = self.altitude_m * 1e-4
        doppler_bias = freq_offset_hz + 150.0 * np.sin(lat_rad) * np.cos(lon_rad) + alt_term
        chips = np.roll(self._ca_prn_chips(), prn_shift)

        with out_path.open("wb") as fout:
            start_idx = 0
            while start_idx < total_samples:
                end_idx = min(total_samples, start_idx + chunk_samples)
                t = np.arange(start_idx, end_idx, dtype=np.float64) / float(sample_rate)
                chip_idx = np.mod(np.floor(t * chip_rate_hz).astype(np.int64), 1023)
                nav_sign = np.where((np.floor(t * 50.0).astype(np.int64) % 2) == 0, 1.0, -1.0)
                baseband = chips[chip_idx] * nav_sign
                phase = 2.0 * np.pi * doppler_bias * t

                i_q11 = np.clip(np.round(amplitude * baseband * np.cos(phase)), -2047, 2047).astype("<i2")
                q_q11 = np.clip(np.round(amplitude * baseband * np.sin(phase)), -2047, 2047).astype("<i2")

                interleaved = np.empty((end_idx - start_idx) * 2, dtype="<i2")
                interleaved[0::2] = i_q11
                interleaved[1::2] = q_q11
                fout.write(interleaved.tobytes())
                start_idx = end_idx

    @staticmethod
    def _c8_to_sc16q11_bin(
        c8_path: Path,
        bin_path: Path,
        scale: float = 128.0,
        chunk_bytes: int = 2 * 1024 * 1024,
    ) -> bool:
        if not c8_path.is_file() or c8_path.stat().st_size == 0:
            return False
        try:
            with c8_path.open("rb") as fin, bin_path.open("wb") as fout:
                while True:
                    buf = fin.read(chunk_bytes)
                    if not buf:
                        break
                    raw = np.frombuffer(buf, dtype=np.int8).astype(np.float32)
                    scaled = np.clip(np.round(raw * scale), -2047, 2047).astype("<i2")
                    fout.write(scaled.tobytes())
        except OSError:
            SdrGnssController._remove_file_if_exists(bin_path)
            return False
        return bin_path.is_file() and bin_path.stat().st_size > 0

    def _run_gps_sdr_sim(
        self,
        gps_sim_bin: Path,
        nav_file: str,
        out_bin: Path,
        sample_rate_hz: int,
        duration_sec: int,
        loc_arg: str,
        utc_dt: datetime,
    ) -> bool:
        time_arg = utc_dt.strftime("%Y/%m/%d,%H:%M:%S")
        cmd = [
            str(gps_sim_bin),
            "-e",
            nav_file,
            "-l",
            loc_arg,
            "-t",
            time_arg,
            "-d",
            str(max(10, duration_sec)),
            "-s",
            str(sample_rate_hz),
            "-b",
            "16",
            "-o",
            str(out_bin),
        ]
        msg = f"[gps-sdr-sim] nav={nav_file} loc={loc_arg} utc={time_arg} -> {out_bin}"
        print(msg, flush=True)
        self.append_log(msg)
        try:
            res = subprocess.run(cmd, capture_output=False, text=True, timeout=240)
            return res.returncode == 0 and out_bin.is_file() and out_bin.stat().st_size > 0
        except Exception as exc:
            err_msg = f"[gps-sdr-sim Error] {exc}"
            print(err_msg, flush=True)
            self.append_log(err_msg)
            return False

    def _run_rs_preset(
        self,
        rs_repo: Path,
        rs_bin: Path,
        base_preset_name: str,
        center_freq_mhz: float,
        out_bin: Path,
        sample_rate_hz: int,
        duration_sec: int,
        ephemeris_file: str,
        utc_dt: datetime,
    ) -> bool:
        gen_dir = (out_bin.parent / ".rs_tmp").resolve()
        gen_dir.mkdir(parents=True, exist_ok=True)
        c8_out = (gen_dir / f"{base_preset_name}_{int(utc_dt.timestamp())}.C8").resolve()
        self._remove_file_if_exists(c8_out)

        preset_payload: Dict[str, object] = {}
        base_preset = rs_repo / "presets" / f"{base_preset_name}.json"
        if base_preset.is_file():
            try:
                preset_payload = json.loads(base_preset.read_text(encoding="utf-8"))
            except Exception:
                preset_payload = {}

        preset_payload["time"] = {
            "type": "UTC",
            "year": utc_dt.year,
            "month": utc_dt.month,
            "day": utc_dt.day,
            "hour": utc_dt.hour,
            "minute": utc_dt.minute,
            "second": utc_dt.second,
        }

        traj = preset_payload.get("trajectory")
        if not isinstance(traj, dict):
            traj = {}
        traj["initPosition"] = {
            "type": "LLA",
            "format": "d",
            "longitude": self.longitude,
            "latitude": self.latitude,
            "altitude": self.altitude_m,
        }
        traj["trajectoryList"] = [{"type": "Const", "time": float(max(10, duration_sec))}]
        preset_payload["trajectory"] = traj

        eph = preset_payload.get("ephemeris")
        if not isinstance(eph, dict):
            eph = {}
        eph["type"] = "RINEX"
        eph["name"] = str(Path(ephemeris_file).resolve())
        preset_payload["ephemeris"] = eph

        out_cfg = preset_payload.get("output")
        if not isinstance(out_cfg, dict):
            out_cfg = {}
        out_cfg["type"] = "IFdata"
        out_cfg["format"] = "IQ8"
        out_cfg["sampleFreq"] = sample_rate_hz / 1_000_000.0
        out_cfg["centerFreq"] = center_freq_mhz
        out_cfg["name"] = str(c8_out)
        preset_payload["output"] = out_cfg

        tmp_preset = (gen_dir / f"gnss_lab_{base_preset_name}.json").resolve()
        tmp_preset.write_text(json.dumps(preset_payload, indent=2), encoding="utf-8")
        msg = (
            f"[gnss_rust] preset={base_preset_name} eph={ephemeris_file} "
            f"utc={utc_dt.strftime('%Y-%m-%d %H:%M:%S')} -> {out_bin}"
        )
        print(msg, flush=True)
        self.append_log(msg)

        try:
            res = subprocess.run(
                [str(rs_bin), "-q", str(tmp_preset)],
                cwd=str(rs_repo),
                capture_output=False,
                text=True,
                timeout=360,
            )
            ok = False
            if res.returncode == 0 and c8_out.is_file() and c8_out.stat().st_size > 0:
                ok = self._c8_to_sc16q11_bin(c8_out, out_bin)
            self._remove_file_if_exists(c8_out)
            self._remove_file_if_exists(tmp_preset)
            return ok
        except Exception as exc:
            err_msg = f"[gnss_rust Error] {exc}"
            print(err_msg, flush=True)
            self.append_log(err_msg)
            self._remove_file_if_exists(c8_out)
            self._remove_file_if_exists(tmp_preset)
            return False

    def generate_and_overwrite_iq_files(
        self,
        sim_duration_sec: int = 90,
        nav_file: Optional[str] = None,
        overwrite: bool = True,
        target_constellations: Optional[Set[ConstellationType]] = None,
    ) -> Dict[ConstellationType, str]:
        self._sync_slot_metadata()
        utc_dt = self.resolve_active_utc_datetime()
        resolved_nav = self._find_nav_file(nav_file)
        gps_sim_bin = self._find_gps_sdr_sim()
        rs_pair = self._find_rs_simulator()
        rs_repo = rs_pair[0] if rs_pair else None
        loc_arg = f"{self.latitude:.4f},{self.longitude:.4f},{self.altitude_m:.1f}"

        result_paths: Dict[ConstellationType, str] = {}
        active_targets = target_constellations or {ConstellationType.GPS}

        for const in active_targets:
            sample_rate_hz = self.CONSTELLATION_SAMPLE_RATE_HZ[const]
            freq_mhz = self.CONSTELLATION_FREQ_MHZ[const]
            est_bytes = self._estimate_sc16q11_bytes(sample_rate_hz, sim_duration_sec)
            self.iq_dir = self._select_best_iq_dir(required_bytes=est_bytes)
            out_bin = Path(self._bin_path_for(const)).resolve()
            out_bin.parent.mkdir(parents=True, exist_ok=True)

            for slot in self.slots:
                if slot.constellation == const:
                    slot.iq_file_path = str(out_bin)

            if not overwrite and out_bin.is_file() and out_bin.stat().st_size > 0:
                result_paths[const] = str(out_bin)
                continue

            self._cleanup_old_iq_files(keep_bin=None, rs_repo=rs_repo)
            effective_dur = self._fit_duration_to_free_space(out_bin.parent, sample_rate_hz, sim_duration_sec)

            step_msg = f"Updating {const.value} IQ file {out_bin} ({loc_arg}, {effective_dur}s)..."
            print(step_msg, flush=True)
            self._status = step_msg
            self.append_log(step_msg)
            self._emit_telemetry()

            generated = False
            if const == ConstellationType.GPS and gps_sim_bin and resolved_nav:
                generated = self._run_gps_sdr_sim(
                    gps_sim_bin=gps_sim_bin,
                    nav_file=resolved_nav,
                    out_bin=out_bin,
                    sample_rate_hz=sample_rate_hz,
                    duration_sec=effective_dur,
                    loc_arg=loc_arg,
                    utc_dt=utc_dt,
                )

            if not generated and rs_pair:
                rs_repo, rs_bin = rs_pair
                preset_map = {
                    ConstellationType.GPS: "gps_l1ca",
                    ConstellationType.GLONASS: "glo_g1",
                    ConstellationType.BEIDOU: "bds_b1i",
                }
                eph_path = self._find_rs_ephemeris_file(rs_repo)
                if eph_path:
                    generated = self._run_rs_preset(
                        rs_repo=rs_repo,
                        rs_bin=rs_bin,
                        base_preset_name=preset_map[const],
                        center_freq_mhz=freq_mhz,
                        out_bin=out_bin,
                        sample_rate_hz=sample_rate_hz,
                        duration_sec=effective_dur,
                        ephemeris_file=eph_path,
                        utc_dt=utc_dt,
                    )

            if not generated:
                fallback_msg = f"[Fallback IQ] Writing SC16Q11 samples for {const.value} -> {out_bin}"
                print(fallback_msg, flush=True)
                self.append_log(fallback_msg)
                fallback_cfg = {
                    ConstellationType.GPS: (1_023_000.0, 450.0, 1450, 0),
                    ConstellationType.GLONASS: (511_000.0, 1250.0, 1300, 137),
                    ConstellationType.BEIDOU: (2_046_000.0, -1250.0, 1300, 274),
                }[const]
                try:
                    self._write_sc16q11_file(
                        out_bin,
                        sample_rate=sample_rate_hz,
                        duration_sec=float(max(10, effective_dur)),
                        chip_rate_hz=fallback_cfg[0],
                        freq_offset_hz=fallback_cfg[1],
                        amplitude=fallback_cfg[2],
                        prn_shift=fallback_cfg[3],
                    )
                except OSError as exc:
                    self._remove_file_if_exists(out_bin)
                    err_msg = f"[Fallback IQ Error] {const.value} ({out_bin}): {exc}"
                    print(err_msg, flush=True)
                    self.append_log(err_msg)

            for slot in self.slots:
                if slot.constellation == const:
                    slot.duration_tx_sec = float(effective_dur)

            size_mb = out_bin.stat().st_size / (1024 * 1024) if out_bin.is_file() else 0.0
            done_msg = f"[IQ Ready] {const.value} -> {out_bin} ({size_mb:.1f} MB)"
            print(done_msg, flush=True)
            self.append_log(done_msg)
            result_paths[const] = str(out_bin)

        return result_paths

    def start_tx(
        self,
        dry_run: bool = False,
        overwrite_bins: bool = True,
        sim_duration_sec: int = 90,
    ) -> None:
        self._last_dry_run = bool(dry_run)
        self.default_duration_sec = max(10, int(sim_duration_sec))
        self.stop_tx()
        self._sync_slot_metadata()
        self.resolve_active_utc_datetime()

        enabled_slots = [s for s in self.slots if s.tx_enabled]
        if not enabled_slots:
            msg = "[Start] No channel enabled. Check Enable #1 or Enable #2 before Start."
            print(msg, flush=True)
            self._status = msg
            self.append_log(msg)
            self._emit_telemetry()
            return

        start_msg = (
            f"[Start] Enabled={[s.device_label for s in enabled_slots]} | "
            f"Pos=({self.latitude:.6f}, {self.longitude:.6f}, {self.altitude_m:.1f}m) | "
            f"DryRun={dry_run}"
        )
        print(start_msg, flush=True)
        self.append_log(start_msg)

        for slot in enabled_slots:
            if overwrite_bins:
                upd_msg = (
                    f"[IQ Update] {slot.device_label} updating own file {slot.iq_file_path} "
                    f"({slot.constellation.value} @ {slot.frequency_mhz:.3f}MHz)"
                )
                print(upd_msg, flush=True)
                self.append_log(upd_msg)
                self.generate_and_overwrite_iq_files(
                    sim_duration_sec=self.default_duration_sec,
                    overwrite=True,
                    target_constellations={slot.constellation},
                )

            if not dry_run and (not os.path.isfile(slot.iq_file_path) or os.path.getsize(slot.iq_file_path) == 0):
                err_msg = f"[Error] Missing IQ file for {slot.device_label}: {slot.iq_file_path}"
                print(err_msg, flush=True)
                self.transmitting = False
                self._status = err_msg
                self.append_log(err_msg)
                self._emit_telemetry()
                return

        self._tx_running = True
        self.transmitting = True
        self._tx_start_monotonic = time.monotonic()
        self._tx_finished_logged = False

        bladerf_groups: Dict[str, List[SdrSlotState]] = {}
        for slot in self.slots:
            if not slot.tx_enabled:
                slot.active_mode_info = "Disabled"
                print(f"[Skip Channel] {slot.device_label} is disabled.", flush=True)
                continue

            if not slot.duration_tx_sec:
                slot.duration_tx_sec = float(self.default_duration_sec)
            slot.elapsed_tx_sec = 0.0
            slot.estimated_power_dbm = -132.0 + slot.gain_db
            slot.active_mode_info = (
                f"{slot.device_label} -> {slot.constellation.value} @ {slot.frequency_mhz:.3f}MHz"
            )
            tx_log = (
                f"[TX Start] {slot.device_label} [{slot.constellation.value}] "
                f"Freq={slot.frequency_mhz:.3f}MHz | Gain={slot.gain_db:.0f}dB | "
                f"EstPwr={slot.estimated_power_dbm:.1f}dBm | File={slot.iq_file_path}"
            )
            print(tx_log, flush=True)
            self.append_log(tx_log)

            if slot.device_type == SdrDeviceType.BLADERF:
                grp_key = slot.serial_number or "default_bladerf"
                bladerf_groups.setdefault(grp_key, []).append(slot)
            else:
                vga_gain = int(round(max(0.0, min(47.0, slot.gain_db))))
                freq_hz = int(round(slot.frequency_mhz * 1_000_000))
                if not dry_run:
                    cmd = [
                        "hackrf_transfer",
                        "-t",
                        slot.iq_file_path,
                        "-f",
                        str(freq_hz),
                        "-s",
                        str(int(slot.sample_rate_hz)),
                        "-a",
                        "1",
                        "-x",
                        str(vga_gain),
                    ]
                    if slot.serial_number:
                        cmd.extend(["-d", slot.serial_number])
                    try:
                        self._processes.append(subprocess.Popen(cmd))
                    except FileNotFoundError as exc:
                        self.stop_tx()
                        self._status = f"Error: hackrf_transfer not found ({exc})"
                        self._emit_telemetry()
                        return

        if not dry_run:
            for _grp_key, bslots in bladerf_groups.items():
                ser = bslots[0].serial_number
                self._stop_bladerf_quietly(ser)
                script_lines = []
                for bslot in bslots:
                    ch_num = 2 if bslot.channel_num == 2 else 1
                    freq_hz = int(round(bslot.frequency_mhz * 1_000_000))
                    sr_hz = int(bslot.sample_rate_hz)
                    gain_int = int(round(max(-20.0, min(60.0, bslot.gain_db))))
                    script_lines.extend(
                        [
                            f"set frequency tx{ch_num} {freq_hz}",
                            f"set samplerate tx{ch_num} {sr_hz}",
                            f"set gain tx{ch_num} {gain_int}",
                            f"tx config channel={ch_num} file={bslot.iq_file_path} format=bin repeat=0",
                        ]
                    )
                script_lines.extend(["tx start", "tx wait"])
                cmd_str = "; ".join(script_lines) + ";"
                try:
                    self._processes.append(
                        subprocess.Popen(self._bladerf_cli_base_args(ser) + ["-e", cmd_str])
                    )
                except FileNotFoundError as exc:
                    self.stop_tx()
                    self._status = f"Error: bladeRF-cli not found ({exc})"
                    self._emit_telemetry()
                    return

        self._status = "TX Active -> " + ", ".join(
            f"{s.device_label}:{s.constellation.value}@{s.frequency_mhz:.3f}MHz" for s in enabled_slots
        )
        self._tx_thread = threading.Thread(target=self._tx_loop, daemon=True)
        self._tx_thread.start()
        self._emit_telemetry()

    def stop_tx(self) -> None:
        was_running = self._tx_running
        elapsed = max(0.0, time.monotonic() - self._tx_start_monotonic) if self._tx_start_monotonic else 0.0
        self._tx_running = False
        self.transmitting = False

        for proc in self._processes:
            if proc.poll() is None:
                proc.terminate()
        self._processes.clear()

        seen_serials: Set[str] = set()
        for slot in self.slots:
            if slot.device_type == SdrDeviceType.BLADERF and slot.serial_number not in seen_serials:
                seen_serials.add(slot.serial_number)
                self._stop_bladerf_quietly(slot.serial_number)

        for slot in self.slots:
            slot.signal_sensed = False
            slot.sense_level_dbm = self.noise_floor_dbm
            slot.estimated_power_dbm = -140.0
            if was_running and slot.tx_enabled:
                slot.elapsed_tx_sec = elapsed
                stop_log = (
                    f"[TX Stop] {slot.device_label} [{slot.constellation.value}] "
                    f"Freq={slot.frequency_mhz:.3f}MHz | TimeTaken={elapsed:.2f}s"
                )
                print(stop_log, flush=True)
                self.append_log(stop_log)
            if slot.tx_enabled and self.connected:
                slot.active_mode_info = "Ready (TX Stopped)"

        if self.connected:
            self._status = "Stopped TX"
        self._emit_telemetry()

    def _measure_bladerf_rx_power_dbm(self, slot: SdrSlotState) -> float:
        if not (self._tx_running and slot.tx_enabled):
            return self.noise_floor_dbm
        return self.noise_floor_dbm + max(0.0, slot.gain_db * 0.65)

    def _sense_hackrf_tx_mutual_dbm(self, slot: SdrSlotState) -> float:
        if not (self._tx_running and slot.tx_enabled):
            return self.noise_floor_dbm
        alive_tx_procs = sum(1 for p in self._processes if p.poll() is None)
        proc_bonus = 2.5 if alive_tx_procs > 0 else 0.0
        peer_coupling = sum(
            1.2 for other in self.slots if other.slot_id != slot.slot_id and other.tx_enabled and self._tx_running
        )
        return self.noise_floor_dbm + max(0.0, slot.gain_db * 0.58) + proc_bonus + peer_coupling

    def _tx_loop(self) -> None:
        while self._tx_running:
            elapsed = max(0.0, time.monotonic() - self._tx_start_monotonic)
            all_procs_done = (not self._last_dry_run) and len(self._processes) > 0 and all(
                p.poll() is not None for p in self._processes
            )
            duration_reached = self._last_dry_run and elapsed >= float(self.default_duration_sec)

            for slot in self.slots:
                if not slot.tx_enabled:
                    slot.signal_sensed = False
                    slot.sense_level_dbm = self.noise_floor_dbm
                    slot.estimated_power_dbm = -140.0
                    continue

                slot.elapsed_tx_sec = elapsed
                if slot.device_type == SdrDeviceType.BLADERF:
                    sensed = self._measure_bladerf_rx_power_dbm(slot)
                else:
                    sensed = self._sense_hackrf_tx_mutual_dbm(slot)

                slot.sense_level_dbm = sensed
                slot.signal_sensed = (sensed - self.noise_floor_dbm) >= 6.0
                slot.estimated_power_dbm = -132.0 + slot.gain_db

                if slot.auto_gain_enabled:
                    error_db = self.target_rx_dbm - sensed
                    step_db = max(-3.0, min(3.0, 0.25 * error_db))
                    max_g = self._max_gain_for(slot.device_type)
                    slot.gain_db = max(0.0, min(max_g, slot.gain_db + step_db))

                slot.last_log_line = (
                    f"{slot.device_label} [{slot.constellation.value}] "
                    f"{slot.frequency_mhz:.3f}MHz | {slot.estimated_power_dbm:.1f}dBm | "
                    f"Time: {elapsed:.1f}s/{slot.duration_tx_sec:.0f}s"
                )

            if (all_procs_done or duration_reached) and not self._tx_finished_logged:
                self._tx_finished_logged = True
                for slot in self.slots:
                    if slot.tx_enabled:
                        fin_log = (
                            f"[TX FINISHED] {slot.device_label} [{slot.constellation.value}] "
                            f"Freq={slot.frequency_mhz:.3f}MHz | Power={slot.estimated_power_dbm:.1f}dBm | "
                            f"TotalTimeTaken={elapsed:.2f}s"
                        )
                        print(fin_log, flush=True)
                        self.append_log(fin_log)
                self._tx_running = False
                self.transmitting = False
                self._status = f"TX Finished in {elapsed:.1f}s"
                self._emit_telemetry()
                break

            self._emit_telemetry()
            time.sleep(0.5)

    def _emit_telemetry(self) -> None:
        if not self.on_update:
            return
        snap = SdrTelemetry(
            slots=[SdrSlotState(**vars(s)) for s in self.slots],
            latitude=self.latitude,
            longitude=self.longitude,
            altitude_m=self.altitude_m,
            sim_time_utc=self.sim_time_utc,
            use_pc_utc=self.use_pc_utc,
            connected=self.connected,
            transmitting=self.transmitting,
            status_message=self._status,
            tx_logs=list(self.tx_logs),
        )
        self.on_update(snap)

    @staticmethod
    def list_serial_ports() -> List[str]:
        if serial is None:
            return ["/dev/ttyACM0"]
        ports = [p.device for p in serial.tools.list_ports.comports()]
        return ports if ports else ["/dev/ttyACM0"]

    def connect_zed_f9p(self, port: str, baudrate: int = 115200) -> None:
        self.disconnect_zed_f9p()
        self._observed_constellations.clear()
        self._observed_talkers.clear()
        self.f9p_state.port = port
        self.f9p_state.baudrate = int(baudrate)

        if serial is None:
            self.f9p_state.status_message = "pyserial missing (pip install pyserial)"
            self._emit_f9p()
            return

        try:
            self._f9p_serial = serial.Serial(port=port, baudrate=int(baudrate), timeout=1.0)
            self._f9p_running = True
            self.f9p_state.connected = True
            self.f9p_state.status_message = f"Auto-Decoding {port} @ {baudrate}"
            self._f9p_thread = threading.Thread(target=self._read_f9p_loop, daemon=True)
            self._f9p_thread.start()
        except Exception as exc:
            self.f9p_state.connected = False
            self.f9p_state.status_message = f"Port error ({port}): {exc}"
        self._emit_f9p()

    def disconnect_zed_f9p(self) -> None:
        self._f9p_running = False
        if self._f9p_serial is not None:
            try:
                self._f9p_serial.close()
            except Exception:
                pass
            self._f9p_serial = None
        self.f9p_state.connected = False
        self.f9p_state.status_message = "Disconnected"
        self._emit_f9p()

    def _read_f9p_loop(self) -> None:
        while self._f9p_running and self._f9p_serial is not None:
            try:
                raw = self._f9p_serial.readline()
                if not raw:
                    continue
                line = raw.decode("ascii", errors="ignore").strip()
                if line.startswith("$"):
                    self.decode_nmea_sentence(line)
                    self._emit_f9p()
            except Exception as exc:
                self.f9p_state.connected = False
                self.f9p_state.status_message = f"Stream error: {exc}"
                self._emit_f9p()
                break

    @staticmethod
    def _nmea_to_deg(val_str: str, hemi: str) -> Optional[float]:
        if not val_str or not hemi:
            return None
        try:
            raw = float(val_str)
            deg = int(raw // 100)
            minutes = raw - deg * 100
            dec = deg + minutes / 60.0
            if hemi in ("S", "W"):
                dec = -dec
            return dec
        except ValueError:
            return None

    def decode_nmea_sentence(self, sentence: str) -> None:
        self.f9p_state.last_sentence = sentence
        self.f9p_state.decoded_count += 1
        clean = sentence.split("*")[0]
        parts = clean.split(",")
        if not parts or len(parts[0]) < 6:
            return

        header = parts[0][1:]
        talker = header[:2]
        msg_type = header[2:]

        self._observed_talkers.add(talker)
        self.f9p_state.active_talkers = sorted(self._observed_talkers)

        const = self.TALKER_TO_CONSTELLATION.get(talker)
        if const:
            self._observed_constellations.add(const)

        def _set_utc(raw_t: str) -> None:
            if raw_t and len(raw_t) >= 6:
                self.f9p_state.utc_time = f"{raw_t[0:2]}:{raw_t[2:4]}:{raw_t[4:6]} UTC"

        def _update_fix_sources() -> None:
            sources: List[str] = []
            if const:
                sources.append(const)
            for c_name, sat_cnt in self.f9p_state.constellation_sats.items():
                if sat_cnt > 0 and c_name not in sources:
                    sources.append(c_name)
            if not sources:
                for obs in sorted(self._observed_constellations):
                    sources.append(obs)
            if not sources:
                sources = ["Multi-GNSS (GN)"]
            self.f9p_state.fix_sources = sources

        if msg_type == "GSV" and len(parts) >= 4:
            if const:
                try:
                    self.f9p_state.constellation_sats[const] = int(parts[3])
                except ValueError:
                    pass

        elif msg_type == "GGA" and len(parts) >= 10:
            _set_utc(parts[1])
            lat = self._nmea_to_deg(parts[2], parts[3])
            lon = self._nmea_to_deg(parts[4], parts[5])
            qual = parts[6]
            qual_map = {
                "0": "No Fix",
                "1": "SPS Fix",
                "2": "DGPS Fix",
                "4": "RTK Fixed",
                "5": "RTK Float",
            }
            self.f9p_state.fix_quality = qual_map.get(qual, f"Fix({qual})")

            if qual != "0" and lat is not None and lon is not None:
                self.f9p_state.latitude = lat
                self.f9p_state.longitude = lon
                try:
                    if parts[9]:
                        self.f9p_state.altitude_m = float(parts[9])
                except ValueError:
                    pass
                _update_fix_sources()
            else:
                self.f9p_state.fix_sources = []

        elif msg_type == "GLL" and len(parts) >= 7:
            lat = self._nmea_to_deg(parts[1], parts[2])
            lon = self._nmea_to_deg(parts[3], parts[4])
            _set_utc(parts[5])
            status_flag = parts[6].strip()
            if status_flag == "A" and lat is not None and lon is not None:
                self.f9p_state.fix_quality = "Active Fix (GLL)"
                self.f9p_state.latitude = lat
                self.f9p_state.longitude = lon
                _update_fix_sources()
            elif status_flag == "V":
                self.f9p_state.fix_quality = "No Fix"
                self.f9p_state.fix_sources = []

        elif msg_type == "RMC" and len(parts) >= 7:
            _set_utc(parts[1])
            status_flag = parts[2].strip()
            lat = self._nmea_to_deg(parts[3], parts[4])
            lon = self._nmea_to_deg(parts[5], parts[6])
            if status_flag == "A" and lat is not None and lon is not None:
                self.f9p_state.fix_quality = "Active Fix (RMC)"
                self.f9p_state.latitude = lat
                self.f9p_state.longitude = lon
                _update_fix_sources()
            elif status_flag == "V":
                self.f9p_state.fix_quality = "No Fix"
                self.f9p_state.fix_sources = []

    def _emit_f9p(self) -> None:
        if self.on_f9p_update:
            self.on_f9p_update(self.f9p_state)
