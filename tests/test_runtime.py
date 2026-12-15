import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from iphonemirror_mcp import runtime


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    def test_first_background_launch_without_saved_settings_uses_local_default(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(runtime.os.environ, {
            "LOCALAPPDATA": directory, "IPHONEMIRROR_LOCAL_KEY_STORE": "1",
            "IPHONEMIRROR_API_KEY": "fixture", "IPHONEMIRROR_API_URL": "",
        }):
            self.assertEqual(runtime.configuration()[1], "http://127.0.0.1:17890")
            settings = Path(directory) / "iPhoneMirror" / "settings.json"
            settings.parent.mkdir()
            settings.write_text('{"AutomationApi":{"Port":12345}}')
            self.assertEqual(runtime.configuration()[1], "http://127.0.0.1:12345")
            settings.write_text("[]")
            with self.assertRaisesRegex(RuntimeError, "Cannot read"):
                runtime.configuration()

    async def test_invalid_explicit_runtime_never_downloads_a_replacement(self):
        instance = runtime.RuntimeClient()
        with tempfile.TemporaryDirectory() as directory, patch.dict(runtime.os.environ, {
            "IPHONEMIRROR_EXE": str(Path(directory) / "missing" / "iPhoneMirror.exe"),
        }), patch.object(instance.setup, "begin") as install, patch.object(instance, "launch") as launch:
            with self.assertRaisesRegex(RuntimeError, "RUNTIME_PATH_INVALID"):
                await instance.start()
            install.assert_not_called()
            launch.assert_not_called()

    async def test_runtime_marker_accepts_windows_utf8_bom(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            exe = folder / "iPhoneMirror.exe"
            exe.touch()
            (folder / "mcp-runtime.json").write_text('{"managementVersion":1}', encoding="utf-8-sig")
            with patch.dict(runtime.os.environ, IPHONEMIRROR_EXE=str(exe)):
                self.assertEqual(runtime.RuntimeClient.executable(), exe.resolve())

    async def test_device_hub_configuration_allows_verified_markerless_build(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "iPhone-mcp"
            folder.mkdir()
            exe = folder / "iPhoneMirror.exe"
            original = b"verified runtime"
            exe.write_bytes(original)
            (folder / "runtime.json").write_text(json.dumps({
                "executable": str(exe), "deviceHubSha256": hashlib.sha256(original).hexdigest(),
            }), encoding="utf-8-sig")
            with patch.dict(runtime.os.environ, LOCALAPPDATA=directory, IPHONEMIRROR_EXE=""):
                self.assertEqual(runtime.RuntimeClient.executable(), exe.resolve())
                with patch.dict(runtime.os.environ, IPHONEMIRROR_EXE=str(exe)):
                    self.assertEqual(runtime.RuntimeClient.executable(), exe.resolve())
                exe.write_bytes(b"updated runtime")
                with self.assertRaisesRegex(RuntimeError, "rerun setup.ps1 -DeviceHubRuntime"):
                    runtime.RuntimeClient.executable()

    async def test_initialization_does_not_read_credentials(self):
        with patch.object(runtime, "configuration", side_effect=RuntimeError("no key")):
            instance = runtime.RuntimeClient()
            await instance.close()
            self.assertIsNone(instance.api)

    def test_launch_rejects_a_different_running_build_in_this_session(self):
        selected = Path("verified/iPhoneMirror.exe").resolve()
        services = Mock()
        services.ExecQuery.return_value = [SimpleNamespace(ExecutablePath=str(Path("other/iPhoneMirror.exe").resolve()))]
        with patch("win32com.client.Dispatch") as dispatch, patch("win32ts.ProcessIdToSessionId", return_value=42):
            dispatch.return_value.ConnectServer.return_value = services
            with self.assertRaisesRegex(RuntimeError, "RUNTIME_PROCESS_CONFLICT"):
                runtime.RuntimeClient.launch(selected, {})
        self.assertIn("SessionId = 42", services.ExecQuery.call_args.args[0])
        services.ExecMethod.assert_not_called()

    async def start(self, devices, prepared=None, device_id=None, *, capture_mode="on_demand", enable_control=True,
                    on_demand_version=1, frame_statuses=()):
        instance = runtime.RuntimeClient()
        instance.app_status = AsyncMock(return_value={"background": True, "apiRunning": True, "mainWindowVisible": False,
                                                    "onDemandCaptureVersion": on_demand_version})
        instance.request = AsyncMock(side_effect=[{"devices": devices}, prepared, *frame_statuses])
        with patch.dict(runtime.os.environ, IPHONEMIRROR_API_KEY="must-stay-in-mcp"), \
             patch.object(instance, "executable", return_value=Path("iPhoneMirror.exe")), \
             patch.object(instance, "launch") as launch:
            launch.return_value.poll.return_value = None
            result = await instance.start(device_id, enable_control, capture_mode)
        self.assertEqual(launch.call_args.args[0], Path("iPhoneMirror.exe"))
        self.assertNotIn("IPHONEMIRROR_API_KEY", launch.call_args.args[1])
        if runtime.os.environ.get("SYSTEMROOT"):
            self.assertIn("WINDIR", launch.call_args.args[1])
        return result, instance

    async def test_multiple_devices_require_selection_without_preparing(self):
        result, instance = await self.start([{"id": "a", "online": True}, {"id": "b", "online": True}])
        self.assertFalse(result["devicePrepared"])
        self.assertEqual(instance.request.await_count, 1)

    async def test_prepare_uses_exact_online_device_and_reports_readiness(self):
        result, instance = await self.start([{"id": "usb:selected", "online": True}],
                                          {"capturing": False, "screenshotAvailable": True, "controlAvailable": True})
        self.assertTrue(result["devicePrepared"])
        self.assertEqual(instance.request.call_args.args[:2], ("POST", "devices/usb%3Aselected/prepare"))
        self.assertTrue(instance.request.call_args.args[2]["enableControl"])
        self.assertFalse(instance.request.call_args.args[2]["continuousCapture"])
        self.assertEqual(result["capture_mode"], "on_demand")

    async def test_continuous_waits_for_first_frame_and_keeps_old_request_format(self):
        capturing = {"online": True, "capturing": True, "capabilities": {"screenshot": False}}
        result, instance = await self.start([{"id": "a", "online": True}],
            {"capturing": True, "controlAvailable": True}, capture_mode="continuous", on_demand_version=0,
            frame_statuses=[capturing, {**capturing, "capabilities": {"screenshot": True}}])
        self.assertTrue(result["devicePrepared"])
        self.assertEqual(instance.request.call_args_list[1].args[2], {"enableControl": True})
        self.assertEqual([call.args[:2] for call in instance.request.call_args_list[2:]],
                         [("GET", "devices/a/status")] * 2)

    async def test_continuous_capture_without_a_frame_is_not_ready(self):
        frame = {"online": True, "capturing": True, "capabilities": {"screenshot": False}}
        with patch.object(runtime, "FIRST_FRAME_TIMEOUT", .05):
            result, instance = await self.start([{"id": "a", "online": True, "connection": "usb"}],
                {"capturing": True, "controlAvailable": False}, capture_mode="continuous", frame_statuses=[frame])
        self.assertFalse(result["devicePrepared"])
        self.assertTrue(result["device"]["capturing"])
        self.assertFalse(result["device"]["screenshotAvailable"])
        self.assertIn("video frame", result["device"]["actionRequired"])
        self.assertEqual(instance.request.call_args_list[1].args[2], {"enableControl": False, "continuousCapture": True})
        self.assertEqual(instance.request.await_count, 3)

    async def test_usb_continuous_prepares_control_after_first_frame(self):
        frame = {"online": True, "capturing": True, "capabilities": {"screenshot": True},
                 "control": {"available": False}}
        result, instance = await self.start([{"id": "a", "online": True, "connection": "usb"}],
            {"capturing": False, "controlAvailable": False}, capture_mode="continuous", on_demand_version=0,
            frame_statuses=[frame, {"capturing": True, "controlAvailable": True}, {**frame, "control": {"available": True}}])
        self.assertTrue(result["devicePrepared"])
        self.assertEqual([call.args[:2] for call in instance.request.call_args_list[1:]], [
            ("POST", "devices/a/prepare"), ("GET", "devices/a/status"),
            ("POST", "devices/a/prepare"), ("GET", "devices/a/status"),
        ])
        self.assertEqual(instance.request.call_args_list[1].args[2], {"enableControl": False})
        self.assertEqual(instance.request.call_args_list[3].args[2], {"enableControl": True})

    async def test_missing_screenshot_is_not_ready_even_with_control(self):
        result, _ = await self.start([{"id": "a", "online": True}],
            {"capturing": False, "controlAvailable": True, "screenshotAvailable": False})
        self.assertFalse(result["devicePrepared"])

    async def test_legacy_capture_is_explicitly_enabled_on_new_runtime(self):
        result, instance = await self.start([{"id": "a", "online": True}],
            {"capturing": True, "controlAvailable": True}, capture_mode="continuous",
            frame_statuses=[{"online": True, "capturing": True, "capabilities": {"screenshot": True}}])
        self.assertTrue(result["devicePrepared"])
        self.assertTrue(instance.request.call_args_list[1].args[2]["continuousCapture"])
        self.assertEqual(result["capture_mode"], "continuous")

    async def test_invalid_mode_does_not_start_app_or_prepare_device(self):
        instance = runtime.RuntimeClient()
        with patch.object(instance, "executable") as executable:
            with self.assertRaisesRegex(ValueError, "capture_mode"):
                await instance.start(capture_mode="automatic")
            executable.assert_not_called()

    async def test_observation_readiness_does_not_require_control(self):
        result, _ = await self.start([{"id": "a", "online": True}],
            {"capturing": False, "screenshotAvailable": True, "controlAvailable": False}, enable_control=False)
        self.assertTrue(result["devicePrepared"])

    async def test_on_demand_rejects_old_runtime_before_device_preparation(self):
        instance = runtime.RuntimeClient()
        instance.app_status = AsyncMock(return_value={"background": True, "apiRunning": True})
        instance.request = AsyncMock()
        with patch.object(instance, "executable", return_value=Path("iPhoneMirror.exe")), patch.object(instance, "launch") as launch:
            launch.return_value.poll.return_value = None
            with self.assertRaisesRegex(RuntimeError, "RUNTIME_UPGRADE_REQUIRED"):
                await instance.start()
        instance.request.assert_not_called()

    async def test_failed_control_is_not_reported_ready(self):
        result, _ = await self.start([{"id": "a", "online": True}], {"screenshotAvailable": True, "controlAvailable": False})
        self.assertFalse(result["devicePrepared"])

    async def test_old_running_app_is_rejected_before_launch(self):
        instance = runtime.RuntimeClient()
        instance.app_status = AsyncMock(side_effect=RuntimeError("RUNTIME_UPGRADE_REQUIRED"))
        with patch.object(instance, "executable", return_value=Path("iPhoneMirror.exe")), patch.object(instance, "launch") as launch:
            with self.assertRaisesRegex(RuntimeError, "UPGRADE_REQUIRED"):
                await instance.start()
            launch.assert_not_called()
