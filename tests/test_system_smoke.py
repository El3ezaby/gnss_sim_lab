from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gnss_lab.gui.theme import THEMES
from gnss_lab.hardware import sdr_gnss_controller as controller_module
from gnss_lab.hardware.sdr_gnss_controller import ConstellationType, SdrGnssController


class ControllerSmokeTests(unittest.TestCase):
    def test_gga_sentence_updates_fix_state(self) -> None:
        controller = SdrGnssController()

        controller.decode_nmea_sentence(
            "$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"
        )

        self.assertEqual(controller.f9p_state.fix_quality, "SPS Fix")
        self.assertAlmostEqual(controller.f9p_state.latitude, 48.1173)
        self.assertAlmostEqual(controller.f9p_state.longitude, 11.5166667)
        self.assertAlmostEqual(controller.f9p_state.altitude_m, 545.4)
        self.assertEqual(controller.f9p_state.fix_sources, ["GPS"])
        self.assertEqual(controller.f9p_state.decoded_count, 1)

    def test_enabled_slots_select_signal_constellations(self) -> None:
        controller = SdrGnssController()

        self.assertEqual(
            controller._selected_constellations_for_connect(),
            {ConstellationType.GPS},
        )

        controller.slots[1].tx_enabled = True
        self.assertEqual(
            controller._selected_constellations_for_connect(),
            {ConstellationType.GPS, ConstellationType.GLONASS},
        )

    def test_device_scan_parses_vendor_tool_output(self) -> None:
        outputs = [
            subprocess.CompletedProcess(
                ["bladeRF-cli", "-p"],
                0,
                "[0] Backend: libusb\nSerial #: ABCDEF123\n",
                "",
            ),
            subprocess.CompletedProcess(
                ["hackrf_info"],
                0,
                "Found HackRF\nSerial number: 0123456789ABCDEF\n",
                "",
            ),
        ]

        with patch.object(controller_module.subprocess, "run", side_effect=outputs):
            devices = SdrGnssController.list_connected_sdr_devices()

        labels = [str(device["label"]) for device in devices]
        self.assertIn("bladeRF#0 (DEF123) [CH1]", labels)
        self.assertIn("bladeRF#0 (DEF123) [CH2]", labels)
        self.assertIn("HackRF#0 (ABCDEF) [CH1]", labels)

    def test_device_scan_uses_documented_placeholders_when_tools_missing(self) -> None:
        with (
            patch.object(
                controller_module.subprocess,
                "run",
                side_effect=FileNotFoundError,
            ),
            patch.object(controller_module.shutil, "which", return_value=None),
        ):
            devices = SdrGnssController.list_connected_sdr_devices()

        self.assertEqual(
            [device["label"] for device in devices],
            ["bladeRF#0 [CH1]", "bladeRF#0 [CH2]"],
        )

    def test_ephemeris_refresh_reports_failure_without_cached_data(self) -> None:
        controller = SdrGnssController()
        original_cwd = Path.cwd()

        with tempfile.TemporaryDirectory() as temp_dir:
            try:
                os.chdir(temp_dir)
                with (
                    patch.object(controller, "_find_nav_file", return_value=None),
                    patch.object(
                        controller_module.urllib.request,
                        "urlopen",
                        side_effect=OSError("offline test"),
                    ),
                ):
                    ok, message = controller.update_ephemeris()
            finally:
                os.chdir(original_cwd)

        self.assertFalse(ok)
        self.assertIn("download failed", message)

    def test_theme_presets_are_available(self) -> None:
        required_colors = {
            "bg",
            "bg_alt",
            "panel",
            "panel_border",
            "field",
            "field_border",
            "text",
            "text_muted",
            "accent",
            "accent_hover",
            "accent_active",
            "danger",
            "success",
            "warning",
            "texture_fg",
        }
        self.assertTrue(THEMES)
        for theme_name, colors in THEMES.items():
            with self.subTest(theme=theme_name):
                self.assertTrue(required_colors.issubset(colors))


if __name__ == "__main__":
    unittest.main()
