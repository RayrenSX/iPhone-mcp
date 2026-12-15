"""Reject recursive build destinations before patching sources or copying payloads."""
import os
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).parents[1] / "scripts/build-ondemand-runtime.ps1"
POWERSHELL = shutil.which("powershell")


@unittest.skipUnless(os.name == "nt" and POWERSHELL, "Windows PowerShell is required")
class BuildRuntimeTests(unittest.TestCase):
    def base_fixture(self, root):
        source, base = root / "source", root / "base"
        (source / "tools").mkdir(parents=True)
        (source / "tools" / "ondemand_screenshot.py").write_text("unchanged")
        base.mkdir()
        (base / "mcp-runtime.json").write_text(json.dumps({"managementVersion": 1, "driverSetupVersion": 1}))
        for name in ("iPhoneMirror.exe", "iPhoneMirror.Driver.exe", "iPhoneMirror.Core.dll",
                     "iPhoneMirror.UsbConfigurationSwitch.exe", "libusb-1.0.dll", "libusb0.dll", "msvcp140.dll",
                     "vcruntime140.dll", "vcruntime140_1.dll", "tools/iUsbBridge.exe", "tools/iUsbBridge.runtime.json",
                     "Wireless/airplay2dll.dll", "Wireless/avcodec-58.dll", "Wireless/avutil-56.dll",
                     "Wireless/swresample-3.dll", "Wireless/swscale-5.dll"):
            path = base / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        (base / "tools" / "_internal").mkdir()
        return source, base

    def invoke(self, source, base, output, *, location=None):
        def literal(value):
            return "'" + str(value).replace("'", "''") + "'"

        command = ""
        if location is not None:
            command += f"Set-Location -LiteralPath {literal(location)}; "
        command += f"& {literal(SCRIPT)} -SourcePath {literal(source)} -BaseRuntimePath {literal(base)} -Python {literal(sys.executable)} -OutputPath {literal(output)}"
        return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
                              capture_output=True, text=True, timeout=15)

    def test_nested_output_is_rejected_before_source_or_output_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, base = root / "source", root / "base runtime"
            source.mkdir()
            base.mkdir()
            for output in (base / "patched", base / "child" / ".." / "patched", Path(str(base).upper()) / "patched"):
                with self.subTest(output=output):
                    result = self.invoke(source, base, output)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("OutputPath must be outside BaseRuntimePath", result.stderr)
                    self.assertEqual(list(source.iterdir()), [])
                    self.assertEqual(list(base.iterdir()), [])

    def test_relative_output_uses_powershell_location(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, base = root / "source", root / "base"
            source.mkdir()
            base.mkdir()
            result = self.invoke(source, base, "base/patched", location=root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("OutputPath must be outside BaseRuntimePath", result.stderr)
            self.assertEqual(list(base.iterdir()), [])

    def test_output_through_junction_is_rejected_before_copying(self):
        import _winapi

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, base = self.base_fixture(root)
            alias = root / "alias"
            _winapi.CreateJunction(str(base), str(alias))
            result = self.invoke(source, base, alias / "patched")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("OutputPath must be outside BaseRuntimePath", result.stderr)
            self.assertFalse((base / "patched").exists())
            self.assertEqual((source / "tools/ondemand_screenshot.py").read_text(), "unchanged")

    def test_sibling_with_shared_prefix_passes_destination_check(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, base = root / "source", root / "base"
            source.mkdir()
            base.mkdir()
            result = self.invoke(source, base, root / "base-patched")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Select the complete runtime-v0.2.1 app folder", result.stderr)
            self.assertNotIn("OutputPath must be outside BaseRuntimePath", result.stderr)
            self.assertFalse((root / "base-patched").exists())

    def test_missing_bridge_or_wireless_payload_fails_before_changing_source(self):
        for missing in ("tools/iUsbBridge.exe", "tools/_internal", "Wireless/avcodec-58.dll"):
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source, base = self.base_fixture(root)
                path = base / missing
                path.rmdir() if path.is_dir() else path.unlink()
                result = self.invoke(source, base, root / "output")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Base runtime is incomplete", result.stderr)
                self.assertIn(missing, result.stderr)
                self.assertEqual((source / "tools/ondemand_screenshot.py").read_text(), "unchanged")
                self.assertFalse((root / "output").exists())

    def test_old_runtime_marker_fails_before_changing_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, base = self.base_fixture(root)
            (base / "mcp-runtime.json").write_text('{"managementVersion":1}')
            result = self.invoke(source, base, root / "output")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("driverSetupVersion=1", result.stderr)
            self.assertEqual((source / "tools/ondemand_screenshot.py").read_text(), "unchanged")
            self.assertFalse((root / "output").exists())
