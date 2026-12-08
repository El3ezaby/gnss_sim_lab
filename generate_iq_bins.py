from __future__ import annotations

import argparse
from pathlib import Path
import numpy as np


def _ca_code_prn1() -> np.ndarray:
    """Generate 1023-chip GPS L1 C/A PRN 1 code with values in {-1.0, +1.0}."""
    # G1 taps: 10, 3 (1-indexed -> indices 9, 2 in 0-indexed 10-bit shift register)
    # G2 taps for PRN 1: 2, 6 (indices 1, 5)
    g1 = np.ones(10, dtype=np.int8)
    g2 = np.ones(10, dtype=np.int8)
    out = np.zeros(1023, dtype=np.float32)

    for i in range(1023):
        ca_bit = g1[9] ^ (g2[1] ^ g2[5])
        out[i] = -1.0 if ca_bit else 1.0

        g1_fb = g1[2] ^ g1[9]
        g1[1:] = g1[:-1]
        g1[0] = g1_fb

        g2_fb = g2[1] ^ g2[2] ^ g2[5] ^ g2[7] ^ g2[8] ^ g2[9]
        g2[1:] = g2[:-1]
        g2[0] = g2_fb

    return out


def generate_gps_l1_sc16q11(
    out_path: Path,
    sample_rate: int = 2_600_000,
    duration_sec: float = 2.0,
    doppler_hz: float = 450.0,
    amplitude: int = 1400,
) -> Path:
    """Write SC16 Q11 (interleaved little-endian int16 I, Q) GPS L1 C/A baseband IQ."""
    num_samples = int(sample_rate * duration_sec)
    t = np.arange(num_samples, dtype=np.float64) / float(sample_rate)

    ca = _ca_code_prn1()
    chip_rate = 1_023_000.0
    chip_idx = np.mod(np.floor(t * chip_rate).astype(np.int64), 1023)
    code_wave = ca[chip_idx]

    # 50 bps nav data sign flip every 20 ms
    nav_bits = np.where((np.floor(t * 50.0).astype(np.int64) % 2) == 0, 1.0, -1.0)
    bb = code_wave * nav_bits

    phase = 2.0 * np.pi * doppler_hz * t
    i_q11 = np.clip(np.round(amplitude * bb * np.cos(phase)), -2047, 2047).astype("<i2")
    q_q11 = np.clip(np.round(amplitude * bb * np.sin(phase)), -2047, 2047).astype("<i2")

    interleaved = np.empty(num_samples * 2, dtype="<i2")
    interleaved[0::2] = i_q11
    interleaved[1::2] = q_q11

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(interleaved.tobytes())
    return out_path


def generate_secondary_sc16q11(
    out_path: Path,
    sample_rate: int = 2_600_000,
    duration_sec: float = 2.0,
    offset_hz: float = 1200.0,
    amplitude: int = 1200,
) -> Path:
    """Write SC16 Q11 secondary constellation (GLONASS/BeiDou) baseband IQ."""
    num_samples = int(sample_rate * duration_sec)
    t = np.arange(num_samples, dtype=np.float64) / float(sample_rate)

    ca = np.roll(_ca_code_prn1(), 137)
    chip_idx = np.mod(np.floor(t * 1_023_000.0).astype(np.int64), 1023)
    code_wave = ca[chip_idx]

    phase = 2.0 * np.pi * offset_hz * t
    i_q11 = np.clip(np.round(amplitude * code_wave * np.cos(phase)), -2047, 2047).astype("<i2")
    q_q11 = np.clip(np.round(amplitude * code_wave * np.sin(phase)), -2047, 2047).astype("<i2")

    interleaved = np.empty(num_samples * 2, dtype="<i2")
    interleaved[0::2] = i_q11
    interleaved[1::2] = q_q11

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(interleaved.tobytes())
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate SC16 Q11 IQ files for bladeRF/HackRF")
    parser.add_argument("--out-dir", default="/tmp", help="Output directory (default: /tmp)")
    parser.add_argument("--rate", type=int, default=2_600_000, help="Sample rate in Hz")
    parser.add_argument("--duration", type=float, default=2.0, help="Duration in seconds")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    p1 = generate_gps_l1_sc16q11(out_dir / "gps_l1.bin", sample_rate=args.rate, duration_sec=args.duration)
    p2 = generate_secondary_sc16q11(out_dir / "sec_l1.bin", sample_rate=args.rate, duration_sec=args.duration)
    print(f"Generated: {p1} ({p1.stat().st_size} bytes)")
    print(f"Generated: {p2} ({p2.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
