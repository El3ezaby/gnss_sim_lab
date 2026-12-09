#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

echo "[1/4] Checking Python 3 and pip..."
python3 --version
python3 -m pip install --upgrade pip

echo "[2/4] Installing Python dependencies from requirements.txt..."
python3 -m pip install -r "$PROJECT_DIR/requirements.txt"

echo "[3/4] Preparing ephemeris & simulation directories..."
EPH_DIR="$PROJECT_DIR/data/ephemeris"
mkdir -p "$EPH_DIR" /tmp/gps-sdr-sim

# Download latest daily IGS/CDDIS/NASA multi-GNSS BRDC navigation file (fallback to yearly broadcast)
YYYY="$(date -u +%Y)"
JJJ="$(date -u +%j)"
YY="${YYYY:2:2}"

CDDIS_DAILY="https://cddis.nasa.gov/archive/gnss/data/daily/${YYYY}/${JJJ}/${YY}p/BRDC00IGS_R_${YYYY}${JJJ}0000_01D_MN.rnx.gz"
NASA_BRDC_GPS="https://cddis.nasa.gov/archive/gnss/data/daily/${YYYY}/brdc/brdc${JJJ}0.${YY}n.gz"

download_and_unpack() {
  local url="$1"
  local out_rnx="$2"
  local tmp_gz="${out_rnx}.gz"
  if curl -fsSL --connect-timeout 10 --max-time 60 "$url" -o "$tmp_gz" && [ -s "$tmp_gz" ]; then
    gunzip -f "$tmp_gz"
    [ -f "${tmp_gz%.gz}" ] && mv -f "${tmp_gz%.gz}" "$out_rnx"
    echo "Updated ephemeris: $out_rnx"
    return 0
  fi
  rm -f "$tmp_gz"
  return 1
}

echo "[4/4] Downloading fresh ephemeris..."
if ! download_and_unpack "$CDDIS_DAILY" "$EPH_DIR/latest_brdc.rnx"; then
  echo "Daily multi-GNSS RINEX unavailable or requires Earthdata auth; trying GPS BRDC fallback..."
  download_and_unpack "$NASA_BRDC_GPS" "$EPH_DIR/latest_brdc.rnx" || {
    echo "Warning: Could not auto-download ephemeris (check network/Earthdata credentials)."
    echo "Place a valid RINEX (.rnx / .*n) file in: $EPH_DIR/latest_brdc.rnx"
  }
fi

if [ -f "$EPH_DIR/latest_brdc.rnx" ]; then
  cp -f "$EPH_DIR/latest_brdc.rnx" "/tmp/brdc0010.22n"
  cp -f "$EPH_DIR/latest_brdc.rnx" "/tmp/gps-sdr-sim/brdc0010.22n"
fi

echo "Setup complete."
