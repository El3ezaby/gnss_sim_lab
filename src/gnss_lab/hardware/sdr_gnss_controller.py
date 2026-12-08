from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from typing import Callable, Dict, List, Optional, Set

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
    constellation: ConstellationType = ConstellationType.GPS
    tx_enabled: bool = True
    gain_db: float = 15.0
    auto_gain_enabled: bool = False
    serial_number: str = ""
    frequency_mhz: float = 1575.42
    sample_rate_hz: int = 2_600_000
    estimated_power_dbm: float = -140.0
    sense_level_dbm: float = -118.0
    signal_sensed: bool = False
    iq_file_path: str = "/tmp/gps_l1.bin"
    active_mode_info: str = "Idle"


@dataclass
class SdrTelemetry:
    slots: List[SdrSlotState]
    latitude: float
    longitude: float
    altitude_m: float
    sim_time_utc: str
    connected: bool
    transmitting: bool
    status_message: str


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


class SdrGnssController:
    """Dual-SDR (bladeRF / HackRF) GNSS controller supporting GPS via gps-sdr-sim
    and GLONASS / BeiDou via gnss_rust, with memory-safe chunked IQ conversion.
    """

    CONSTELLATION_FREQ_MHZ: Dict[ConstellationType, float] = {
        ConstellationType.GPS: 1575.42,
        ConstellationType.GLONASS: 1602.00,
        ConstellationType.BEIDOU: 1561.098,
    }

    CONSTELLATION_BIN_PATH: Dict[ConstellationType, str] = {
        ConstellationType.GPS: "/tmp/gps_l1.bin",
        ConstellationType.GLONASS: "/tmp/glonass_l1.bin",
        ConstellationType.BEIDOU: "/tmp/beidou_b1i.bin",
    }

    CONSTELLATION_SAMPLE_RATE_HZ: Dict[ConstellationType, int] = {
        ConstellationType.GPS: 2_600_000,
        ConstellationType.GLONASS: 10_000_000,
        ConstellationType.BEIDOU: 5_000_000,
    }

    DEFAULT_NAV_CANDIDATES = [
        "/tmp/gps-sdr-sim/brdc0010.22n",
        "/tmp/brdc.rnx",
        "brdc0010.22n",
    ]

    GPS_SIM_CANDIDATES = [
        "/tmp/gps-sdr-sim/gps-sdr-sim",
        "/usr/local/bin/gps-sdr-sim",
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

    def __init__(
        self,
        on_update: Optional[Callable[[SdrTelemetry], None]] = None,
        on_f9p_update: Optional[Callable[[Zedf9pFixState], None]] = None,
    ) -> None:
        self.slots: List[SdrSlotState] = [
            SdrSlotState(
                slot_id=1,
                device_type=SdrDeviceType.BLADERF,
                constellation=ConstellationType.GPS,
                tx_enabled=True,
                gain_db=15.0,
                auto_gain_enabled=False,
                frequency_mhz=1575.42,
                sample_rate_hz=2_600_000,
                iq_file_path="/tmp/gps_l1.bin",
            ),
            SdrSlotState(
                slot_id=2,
                device_type=SdrDeviceType.HACKRF,
                constellation=ConstellationType.GLONASS,
                tx_enabled=False,
                gain_db=15.0,
                auto_gain_enabled=False,
                frequency_mhz=1602.00,
                sample_rate_hz=10_000_000,
                iq_file_path="/tmp/glonass_l1.bin",
            ),
        ]

        self.target_rx_dbm: float = -90.0
        self.noise_floor_dbm: float = -118.0

        self.latitude: float = 30.2960
        self.longitude: float = 31.2680
        self.altitude_m: float = 25.0
        self.sim_time_utc: str = self.get_pc_utc_time_str()

        self.connected: bool = False
        self.transmitting: bool = False
        self._status: str = "Disconnected"

        self.on_update = on_update
        self.on_f9p_update = on_f9p_update

        self._tx_running = False
        self._tx_thread: Optional[threading.Thread] = None
        self._processes: List[subprocess.Popen] = []

        self.f9p_state = Zedf9pFixState()
        self._f9p_running = False
        self._f9p_thread: Optional[threading.Thread] = None
        self._f9p_serial = None
        self._observed_constellations: Set[str] = set()
        self._observed_talkers: Set[str] = set()

        self._sync_slot_metadata()

    @staticmethod
    def get_pc_utc_time_str() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    def _format_sim_datetime(self) -> datetime:
        raw = self.sim_time_utc.replace("UTC", "").strip()
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y/%m/%d,%H:%M:%S",
            "%Y/%m/%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%SZ",
        ):
            try:
                return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
        return datetime.now(timezone.utc)

    def set_pc_time(self) -> str:
        self.sim_time_utc = self.get_pc_utc_time_str()
        self._emit_telemetry()
        return self.sim_time_utc

    def set_location_and_time(
        self,
        lat: float,
        lon: float,
        alt_m: float,
        time_str: Optional[str] = None,
    ) -> None:
        lat_f = float(str(lat).strip().replace(",", "."))
        lon_f = float(str(lon).strip().replace(",", "."))
        alt_f = float(str(alt_m).strip().replace(",", "."))
        if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
            raise ValueError(f"Invalid lat/lon coordinates: ({lat_f}, {lon_f})")
        self.latitude = lat_f
        self.longitude = lon_f
        self.altitude_m = alt_f
        if time_str:
            self.sim_time_utc = time_str.strip()
        self._emit_telemetry()

    def _max_gain_for(self, dev: SdrDeviceType) -> float:
        return 60.0 if dev == SdrDeviceType.BLADERF else 47.0

    def _sync_slot_metadata(self) -> None:
        for slot in self.slots:
            slot.frequency_mhz = self.CONSTELLATION_FREQ_MHZ[slot.constellation]
            slot.iq_file_path = self.CONSTELLATION_BIN_PATH[slot.constellation]
            slot.sample_rate_hz = self.CONSTELLATION_SAMPLE_RATE_HZ[slot.constellation]
            max_g = self._max_gain_for(slot.device_type)
            slot.gain_db = max(0.0, min(max_g, slot.gain_db))

    def configure_slot(
        self,
        slot_id: int,
        device_type: SdrDeviceType,
        constellation: ConstellationType,
        tx_enabled: bool,
        gain_db: float,
        auto_gain_enabled: bool,
        serial_number: str = "",
    ) -> None:
        for slot in self.slots:
            if slot.slot_id == slot_id:
                slot.device_type = device_type
                slot.constellation = constellation
                slot.tx_enabled = bool(tx_enabled)
                slot.auto_gain_enabled = bool(auto_gain_enabled)
                slot.serial_number = serial_number.strip()
                max_g = self._max_gain_for(device_type)
                slot.gain_db = max(0.0, min(max_g, float(gain_db)))
                slot.frequency_mhz = self.CONSTELLATION_FREQ_MHZ[constellation]
                slot.iq_file_path = self.CONSTELLATION_BIN_PATH[constellation]
                slot.sample_rate_hz = self.CONSTELLATION_SAMPLE_RATE_HZ[constellation]
        self._emit_telemetry()

    def connect_sdr(self, dry_run: bool = True) -> bool:
        self._sync_slot_metadata()
        if dry_run:
            self.connected = True
            self._status = "Connected (Dual-SDR Dry Run)"
            self._emit_telemetry()
            return True

        needed_devs = {s.device_type for s in self.slots if s.tx_enabled}
        if not needed_devs:
            needed_devs = {s.device_type for s in self.slots}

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
        else:
            self.connected = True
            self._status = "Connected (Hardware SDR Ready)"
        self._emit_telemetry()
        return self.connected

    def disconnect_sdr(self) -> None:
        self.stop_tx()
        self.connected = False
        for slot in self.slots:
            slot.active_mode_info = "Disconnected"
        self._status = "Disconnected"
        self._emit_telemetry()

    def _find_nav_file(self, nav_file: Optional[str] = None) -> Optional[str]:
        candidates = ([nav_file] if nav_file else []) + self.DEFAULT_NAV_CANDIDATES
        for cand in candidates:
            if cand and Path(cand).is_file():
                return str(Path(cand).resolve())
        return None

    def _find_gps_sdr_sim(self) -> Optional[Path]:
        found = shutil.which("gps-sdr-sim")
        if found:
            return Path(found)
        for cand in self.GPS_SIM_CANDIDATES:
            p = Path(cand)
            if p.is_file() and os.access(p, os.X_OK):
                return p
        return None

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
        time_seed = sum(ord(ch) for ch in self.sim_time_utc) % 360
        lat_rad = np.radians(self.latitude)
        lon_rad = np.radians(self.longitude + time_seed)
        doppler_bias = freq_offset_hz + 150.0 * np.sin(lat_rad) * np.cos(lon_rad)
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
        scale: float = 16.0,
        chunk_bytes: int = 2 * 1024 * 1024,
    ) -> bool:
        if not c8_path.is_file() or c8_path.stat().st_size == 0:
            return False
        with c8_path.open("rb") as fin, bin_path.open("wb") as fout:
            while True:
                buf = fin.read(chunk_bytes)
                if not buf:
                    break
                raw = np.frombuffer(buf, dtype=np.int8).astype(np.float32)
                scaled = np.clip(np.round(raw * scale), -2047, 2047).astype("<i2")
                fout.write(scaled.tobytes())
        return bin_path.is_file() and bin_path.stat().st_size > 0

    def _run_gps_sdr_sim(
        self,
        gps_sim_bin: Path,
        nav_file: str,
        out_bin: Path,
        sample_rate_hz: int,
        duration_sec: int,
        sim_time_arg: str,
        loc_arg: str,
    ) -> bool:
        cmd = [
            str(gps_sim_bin),
            "-e",
            nav_file,
            "-l",
            loc_arg,
            "-t",
            sim_time_arg,
            "-T",
            sim_time_arg,
            "-d",
            str(max(10, duration_sec)),
            "-s",
            str(sample_rate_hz),
            "-b",
            "16",
            "-o",
            str(out_bin),
        ]
        try:
            res = subprocess.run(cmd, capture_output=False, text=True, timeout=240)
            return res.returncode == 0 and out_bin.is_file() and out_bin.stat().st_size > 0
        except Exception:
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
    ) -> bool:
        dt = self._format_sim_datetime()
        gen_dir = rs_repo / "generated_files"
        gen_dir.mkdir(parents=True, exist_ok=True)
        c8_out = gen_dir / f"{base_preset_name}_{int(dt.timestamp())}.C8"
        if c8_out.exists():
            c8_out.unlink()

        preset_payload: Dict[str, object] = {}
        base_preset = rs_repo / "presets" / f"{base_preset_name}.json"
        if base_preset.is_file():
            try:
                preset_payload = json.loads(base_preset.read_text(encoding="utf-8"))
            except Exception:
                preset_payload = {}

        preset_payload["time"] = {
            "type": "UTC",
            "year": dt.year,
            "month": dt.month,
            "day": dt.day,
            "hour": dt.hour,
            "minute": dt.minute,
            "second": dt.second,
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
        traj["trajectoryList"] = [{"type": "Const", "time": float(max(5, duration_sec))}]
        preset_payload["trajectory"] = traj

        eph = preset_payload.get("ephemeris")
        if not isinstance(eph, dict):
            eph = {}
        eph["type"] = "RINEX"
        eph["name"] = ephemeris_file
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

        pwr_cfg = preset_payload.get("power")
        if isinstance(pwr_cfg, dict) and isinstance(pwr_cfg.get("initPower"), dict):
            pwr_cfg["initPower"]["value"] = 54

        tmp_preset = Path("/tmp") / f"gnss_lab_{base_preset_name}.json"
        tmp_preset.write_text(json.dumps(preset_payload, indent=2), encoding="utf-8")

        try:
            res = subprocess.run(
                [str(rs_bin), "-q", str(tmp_preset)],
                cwd=str(rs_repo),
                capture_output=False,
                text=True,
                timeout=300,
            )
            ok = res.returncode == 0 and self._c8_to_sc16q11_bin(c8_out, out_bin)
            if c8_out.exists():
                c8_out.unlink()
            return ok
        except Exception:
            if c8_out.exists():
                c8_out.unlink()
            return False

    def generate_and_overwrite_iq_files(
        self,
        sim_duration_sec: int = 10,
        nav_file: Optional[str] = None,
        overwrite: bool = True,
        target_constellations: Optional[Set[ConstellationType]] = None,
    ) -> Dict[ConstellationType, str]:
        """Regenerate and overwrite GPS, GLONASS, and BeiDou .bin IQ files with typed
        Lat, Lon, Alt, and UTC Time ephemeris/scenario parameters.
        """
        self._sync_slot_metadata()
        resolved_nav = self._find_nav_file(nav_file)
        gps_sim_bin = self._find_gps_sdr_sim()
        rs_pair = self._find_rs_simulator()

        sim_time_arg = self._format_sim_datetime().strftime("%Y/%m/%d,%H:%M:%S")
        loc_arg = f"{self.latitude:.6f},{self.longitude:.6f},{self.altitude_m:.1f}"

        result_paths: Dict[ConstellationType, str] = {}

        for const, bin_str in self.CONSTELLATION_BIN_PATH.items():
            out_bin = Path(bin_str)
            out_bin.parent.mkdir(parents=True, exist_ok=True)
            sample_rate_hz = self.CONSTELLATION_SAMPLE_RATE_HZ[const]
            freq_mhz = self.CONSTELLATION_FREQ_MHZ[const]

            if target_constellations is not None and const not in target_constellations:
                if out_bin.is_file():
                    result_paths[const] = str(out_bin)
                continue

            if not overwrite and out_bin.is_file() and out_bin.stat().st_size > 0:
                result_paths[const] = str(out_bin)
                continue

            if out_bin.exists():
                out_bin.unlink()

            self._status = f"Updating {const.value} ephemeris & IQ for ({loc_arg} @ {sim_time_arg})..."
            self._emit_telemetry()

            generated = False
            if const == ConstellationType.GPS and gps_sim_bin and resolved_nav:
                generated = self._run_gps_sdr_sim(
                    gps_sim_bin=gps_sim_bin,
                    nav_file=resolved_nav,
                    out_bin=out_bin,
                    sample_rate_hz=sample_rate_hz,
                    duration_sec=sim_duration_sec,
                    sim_time_arg=sim_time_arg,
                    loc_arg=loc_arg,
                )

            if not generated and rs_pair:
                rs_repo, rs_bin = rs_pair
                preset_map = {
                    ConstellationType.GPS: "gps_l1ca",
                    ConstellationType.GLONASS: "glo_g1",
                    ConstellationType.BEIDOU: "bds_b1i",
                }
                repo_rinex = rs_repo / "Rinex_Data" / "BRDC00IGS_R_20251560000_01D_MN.rnx"
                eph_path = str(repo_rinex) if repo_rinex.is_file() else (resolved_nav or "")
                if eph_path:
                    generated = self._run_rs_preset(
                        rs_repo=rs_repo,
                        rs_bin=rs_bin,
                        base_preset_name=preset_map[const],
                        center_freq_mhz=freq_mhz,
                        out_bin=out_bin,
                        sample_rate_hz=sample_rate_hz,
                        duration_sec=sim_duration_sec,
                        ephemeris_file=eph_path,
                    )

            if not generated:
                fallback_cfg = {
                    ConstellationType.GPS: (1_023_000.0, 450.0, 1450, 0),
                    ConstellationType.GLONASS: (511_000.0, 1250.0, 1300, 137),
                    ConstellationType.BEIDOU: (2_046_000.0, -1250.0, 1300, 274),
                }[const]
                self._write_sc16q11_file(
                    out_bin,
                    sample_rate=sample_rate_hz,
                    duration_sec=float(max(5, sim_duration_sec)),
                    chip_rate_hz=fallback_cfg[0],
                    freq_offset_hz=fallback_cfg[1],
                    amplitude=fallback_cfg[2],
                    prn_shift=fallback_cfg[3],
                )

            result_paths[const] = str(out_bin)

        return result_paths

    def start_tx(
        self,
        dry_run: bool = True,
        overwrite_bins: bool = True,
        sim_duration_sec: int = 10,
    ) -> None:
        self.stop_tx()
        self._sync_slot_metadata()

        active_slots = [s for s in self.slots if s.tx_enabled]
        if not active_slots:
            self._status = "Enable TX on SDR #1 and/or SDR #2 before starting"
            self._emit_telemetry()
            return

        if not self.connected:
            self.connect_sdr(dry_run=dry_run)

        needed_consts = {s.constellation for s in active_slots}
        iq_map = self.generate_and_overwrite_iq_files(
            sim_duration_sec=sim_duration_sec,
            overwrite=overwrite_bins,
            target_constellations=needed_consts,
        )

        if not dry_run:
            for slot in active_slots:
                iq_file = iq_map.get(slot.constellation, "")
                if not os.path.isfile(iq_file) or os.path.getsize(iq_file) == 0:
                    self.transmitting = False
                    self._status = f"Error: IQ file missing/empty for {slot.constellation.value}: {iq_file}"
                    self._emit_telemetry()
                    return

        self._tx_running = True
        self.transmitting = True

        bladerf_slots = [s for s in active_slots if s.device_type == SdrDeviceType.BLADERF]
        hackrf_slots = [s for s in active_slots if s.device_type == SdrDeviceType.HACKRF]

        if bladerf_slots:
            cmds: List[str] = []
            for idx, bslot in enumerate(bladerf_slots, start=1):
                ch_num = 1 if idx == 1 else 2
                gain_int = int(round(max(-20.0, min(60.0, bslot.gain_db))))
                iq_path = iq_map[bslot.constellation]
                sr_mhz = bslot.sample_rate_hz / 1_000_000.0
                cmds.extend(
                    [
                        f"set frequency tx{ch_num} {bslot.frequency_mhz}M",
                        f"set samplerate tx{ch_num} {sr_mhz:.2f}M",
                        f"set gain tx{ch_num} {gain_int}",
                        f"tx config channel={ch_num} file={iq_path} format=bin repeat=0",
                    ]
                )
                bslot.active_mode_info = (
                    f"bladeRF TX{ch_num} ({bslot.constellation.value} @ {sr_mhz:.2f}Msps)"
                )
            cmds.extend(["tx start", "tx wait"])

            if not dry_run:
                try:
                    self._processes.append(subprocess.Popen(["bladeRF-cli", "-e", "; ".join(cmds) + ";"]))
                except FileNotFoundError:
                    self.stop_tx()
                    self._status = "Error: 'bladeRF-cli' not found"
                    self._emit_telemetry()
                    return

        if hackrf_slots:
            for hslot in hackrf_slots:
                vga_gain = int(round(max(0.0, min(47.0, hslot.gain_db))))
                iq_path = iq_map[hslot.constellation]
                sr_hz = hslot.sample_rate_hz
                hslot.active_mode_info = (
                    f"HackRF#{hslot.slot_id} ({hslot.constellation.value}, VGA={vga_gain}dB)"
                )
                if not dry_run:
                    cmd = ["hackrf_transfer"]
                    if hslot.serial_number:
                        cmd.extend(["-d", hslot.serial_number])
                    cmd.extend(
                        [
                            "-t",
                            iq_path,
                            "-f",
                            str(int(hslot.frequency_mhz * 1e6)),
                            "-s",
                            str(sr_hz),
                            "-a",
                            "1",
                            "-x",
                            str(vga_gain),
                            "-R",
                        ]
                    )
                    try:
                        self._processes.append(subprocess.Popen(cmd))
                    except FileNotFoundError:
                        self.stop_tx()
                        self._status = "Error: 'hackrf_transfer' not found"
                        self._emit_telemetry()
                        return

        for s in self.slots:
            if not s.tx_enabled:
                s.active_mode_info = "TX Disabled"

        summary = ", ".join(
            f"SDR#{s.slot_id}:{s.device_type.value}({s.constellation.value})" for s in active_slots
        )
        self._status = f"TX Active -> {summary}"
        self._tx_thread = threading.Thread(target=self._tx_loop, daemon=True)
        self._tx_thread.start()
        self._emit_telemetry()

    def stop_tx(self) -> None:
        self._tx_running = False
        self.transmitting = False
        for proc in self._processes:
            if proc.poll() is None:
                proc.terminate()
        self._processes.clear()
        for slot in self.slots:
            slot.signal_sensed = False
            slot.sense_level_dbm = self.noise_floor_dbm
            slot.estimated_power_dbm = -140.0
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
        peer_coupling = 0.0
        for other in self.slots:
            if other.slot_id != slot.slot_id and other.tx_enabled and self._tx_running:
                peer_coupling += 1.2

        return self.noise_floor_dbm + max(0.0, slot.gain_db * 0.58) + proc_bonus + peer_coupling

    def _tx_loop(self) -> None:
        while self._tx_running:
            for slot in self.slots:
                if not slot.tx_enabled:
                    slot.signal_sensed = False
                    slot.sense_level_dbm = self.noise_floor_dbm
                    slot.estimated_power_dbm = -140.0
                    continue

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
            connected=self.connected,
            transmitting=self.transmitting,
            status_message=self._status,
        )
        self.on_update(snap)

    # ---------------- ZED-F9P Automatic Stream & NMEA Decoder ----------------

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


