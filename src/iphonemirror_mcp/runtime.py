"""Lazy API credentials and explicit background device-runtime management."""
import asyncio
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

from .client import AutomationClient
from .credentials import configuration
from .setup import SetupJobs

FIRST_FRAME_TIMEOUT = 15


class RuntimeClient:
    def __init__(self):
        self.api = None
        self.observations = {}
        self.management_lock = asyncio.Lock()
        self.setup = SetupJobs(self.executable)

    def connect(self):
        if self.api is None:
            self.api = AutomationClient(*configuration())
            self.api.observations = self.observations
        return self.api

    path = staticmethod(AutomationClient.path)

    async def request(self, *args, **kwargs):
        return await self.connect().request(*args, **kwargs)

    async def acquire(self, *args, **kwargs):
        return await self.connect().acquire(*args, **kwargs)

    async def release(self, *args, **kwargs):
        return await self.connect().release(*args, **kwargs)

    async def input(self, *args, **kwargs):
        return await self.connect().input(*args, **kwargs)

    async def close(self):
        if self.api is not None:
            await self.api.close()

    @staticmethod
    def executable():
        if os.name != "nt":
            raise RuntimeError("BACKGROUND_START_UNAVAILABLE: Windows is required")
        override = os.environ.get("IPHONEMIRROR_EXE")
        folder = Path(os.environ["LOCALAPPDATA"]) / "iPhone-mcp"
        try:
            saved = json.loads((folder / "runtime.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            saved = {}
        saved_path = saved.get("executable") if isinstance(saved, dict) else None
        saved_path = Path(saved_path) if isinstance(saved_path, str) and saved_path else None
        configured = override or saved_path or folder / "runtime" / "v0.2.1" / "app" / "iPhoneMirror.exe"
        exe = Path(configured).resolve()
        if exe.name.casefold() != "iphonemirror.exe" or not exe.is_file():
            if override:
                raise RuntimeError("RUNTIME_PATH_INVALID: correct or unset IPHONEMIRROR_EXE; downloading a runtime cannot replace this override")
            raise RuntimeError("RUNTIME_NOT_INSTALLED: run scripts/bootstrap.ps1 first")
        try:
            if saved_path is not None and exe == saved_path.resolve() and saved.get("deviceHubSha256"):
                with exe.open("rb") as image:
                    if hashlib.file_digest(image, "sha256").hexdigest() != saved["deviceHubSha256"]:
                        raise RuntimeError("RUNTIME_UPGRADE_REQUIRED: the Device Hub build changed; rerun setup.ps1 -DeviceHubRuntime")
                return exe
            marker_path = exe.parent / "mcp-runtime.json"
            if override and not marker_path.is_file():
                pin = json.loads(Path(__file__).with_name("mirract.json").read_text(encoding="utf-8"))
                with exe.open("rb") as image:
                    if hashlib.file_digest(image, "sha256").hexdigest() == pin["appSha256"]:
                        return exe
            marker = json.loads(marker_path.read_text(encoding="utf-8-sig"))
            if not isinstance(marker, dict) or marker.get("managementVersion") != 1:
                raise ValueError()
        except (OSError, ValueError, KeyError):
            raise RuntimeError("RUNTIME_UPGRADE_REQUIRED: install the MCP background runtime with scripts/bootstrap.ps1") from None
        return exe

    async def app_status(self):
        try:
            return await self.request("GET", "app/status")
        except RuntimeError as error:
            if str(error).startswith(("INVALID_REQUEST:", "UNSUPPORTED_RUNTIME:")):
                raise RuntimeError("RUNTIME_UPGRADE_REQUIRED: this app lacks background/window management") from None
            raise

    async def capture_status(self, device_id, *, wait):
        status = {}
        try:
            async with asyncio.timeout(FIRST_FRAME_TIMEOUT if wait else 3):
                while True:
                    status = await self.request("GET", self.path(device_id, "/status"), timeout=3)
                    has_frame = status.get("capturing") and status.get("capabilities", {}).get("screenshot")
                    if has_frame or not status.get("online") or not wait:
                        break
                    await asyncio.sleep(.25)
        except TimeoutError:
            pass
        return status

    @staticmethod
    def launch(exe, environment):
        # MCP clients often put the server in a kill-on-close Windows Job. Use
        # the local, current-user WMI provider so closing MCP doesn't kill the
        # independent preview or interrupt USB capture teardown.
        import pythoncom
        import win32com.client
        import win32api
        import win32process
        import win32ts
        pythoncom.CoInitialize()
        services = startup = parameters = result = running = app = None
        try:
            services = win32com.client.Dispatch("WbemScripting.SWbemLocator").ConnectServer(".", "root/cimv2")
            session_id = win32ts.ProcessIdToSessionId(os.getpid())
            running = services.ExecQuery("SELECT ExecutablePath FROM Win32_Process "
                                         f"WHERE Name = 'iPhoneMirror.exe' AND SessionId = {session_id}")
            for app in running:
                if not app.ExecutablePath or Path(app.ExecutablePath).resolve() != exe:
                    raise RuntimeError("RUNTIME_PROCESS_CONFLICT: close the other iPhoneMirror build normally before starting the selected runtime")
            running = app = None
            startup = services.Get("Win32_ProcessStartup").SpawnInstance_()
            startup.ShowWindow = 0
            startup.EnvironmentVariables = [f"{key}={value}" for key, value in environment.items()]
            parameters = services.Get("Win32_Process").Methods_("Create").InParameters.SpawnInstance_()
            parameters.CommandLine = subprocess.list2cmdline([str(exe), "--automation-background"])
            parameters.CurrentDirectory = str(exe.parent)
            parameters.ProcessStartupInformation = startup
            result = services.ExecMethod("Win32_Process", "Create", parameters)
            if int(result.Properties_("ReturnValue").Value) != 0:
                raise RuntimeError("BACKGROUND_LAUNCH_DENIED: local WMI could not start the user runtime")
            handle = win32api.OpenProcess(0x1000, False, int(result.Properties_("ProcessId").Value))
        finally:
            result = parameters = startup = services = running = app = None
            pythoncom.CoUninitialize()

        class Process:
            returncode = None

            def poll(self):
                code = win32process.GetExitCodeProcess(handle)
                self.returncode = None if code == 259 else code
                return self.returncode

            def __del__(self):
                win32api.CloseHandle(handle)

        return Process()

    async def start(self, device_id=None, enable_control=True, capture_mode="on_demand"):
        if capture_mode not in {"on_demand", "continuous"}:
            raise ValueError("capture_mode must be on_demand or continuous")
        continuous_capture = capture_mode == "continuous"
        async with self.management_lock:
            # Validate support before launching: old apps ignore unknown CLI flags and show the main UI.
            try:
                exe = self.executable()
            except RuntimeError as error:
                if not str(error).startswith("RUNTIME_NOT_INSTALLED"):
                    raise
                job = self.setup.begin(install_drivers=False)
                return {"devicePrepared": False, "actionRequired": "wait_for_setup",
                        "setup": job, "nextTool": "get_setup_status"}
            try:
                await self.app_status()
            except RuntimeError as error:
                if str(error).startswith("RUNTIME_UPGRADE_REQUIRED"):
                    raise
            except ValueError:
                pass
            environment = os.environ.copy()
            environment.pop("IPHONEMIRROR_API_KEY", None)
            # MCP clients filter inherited environment variables. WPF resolves its
            # font directory through WINDIR even when SYSTEMROOT is already present.
            if "WINDIR" not in environment and environment.get("SYSTEMROOT"):
                environment["WINDIR"] = environment["SYSTEMROOT"]
            process = await asyncio.to_thread(self.launch, exe, environment)
            deadline = time.monotonic() + 20
            status = None
            while time.monotonic() < deadline:
                if process.poll() not in (None, 0):
                    raise RuntimeError(f"BACKGROUND_PROCESS_FAILED: native process exited with code {process.returncode}")
                try:
                    status = await self.app_status()
                    if status.get("background") and status.get("apiRunning"):
                        break
                except (RuntimeError, ValueError):
                    # Only startup connection polling is retried, never device input.
                    pass
                await asyncio.sleep(.3)
            else:
                raise RuntimeError("BACKGROUND_START_FAILED: check the runtime version, same-user session and API port")
            if not continuous_capture and status.get("onDemandCaptureVersion") != 1:
                raise RuntimeError("RUNTIME_UPGRADE_REQUIRED: this runtime needs the on-demand screenshot patch; capture_mode=continuous explicitly selects continuous video capture")
            devices = []
            for _ in range(20):
                devices = (await self.request("GET", "devices"))["devices"]
                if devices:
                    break
                await asyncio.sleep(.25)
            if device_id is None:
                online = [d for d in devices if d.get("online")]
                if len(online) != 1:
                    return {"app": status, "devicePrepared": False,
                            "actionRequired": "Connect/unlock/trust a device" if not online else "Select device_id from list_devices; multiple devices are online"}
                selected = online[0]
            else:
                selected = next((d for d in devices if d["id"] == device_id), None)
                if selected is None:
                    raise RuntimeError("DEVICE_NOT_FOUND: select device_id from list_devices")
            device_id = selected["id"]
            delay_control = continuous_capture and enable_control and selected.get("connection") == "usb"
            options = {"enableControl": enable_control and not delay_control}
            if not continuous_capture or status.get("onDemandCaptureVersion") == 1:
                options["continuousCapture"] = continuous_capture
            prepared = await self.request("POST", self.path(device_id, "/prepare"), options, timeout=65)
            if continuous_capture:
                status = await self.capture_status(device_id, wait=True)
                is_capturing = bool(status.get("capturing") and status.get("capabilities", {}).get("screenshot"))
                if delay_control and is_capturing and not status.get("control", {}).get("available"):
                    # QuickTime re-enumeration can break an Apple USBMux connection
                    # opened before the capture interface has settled.
                    prepared = await self.request("POST", self.path(device_id, "/prepare"),
                                                  {**options, "enableControl": True}, timeout=65)
                    status = await self.capture_status(device_id, wait=False)
                screenshot_available = bool(status.get("capturing") and status.get("capabilities", {}).get("screenshot"))
                prepared = {**prepared, "capturing": bool(status.get("capturing")),
                            "screenshotAvailable": screenshot_available}
                if "available" in status.get("control", {}):
                    prepared["controlAvailable"] = status["control"]["available"]
                if not screenshot_available and not prepared.get("actionRequired"):
                    prepared["actionRequired"] = "Check that iPhoneMirror has received a video frame from the selected unlocked device."
            observation_ready = prepared.get("screenshotAvailable", False)
            ready = observation_ready and (not enable_control or prepared.get("controlAvailable", False))
            return {"app": await self.app_status(), "devicePrepared": ready, "device_id": device_id,
                    "capture_mode": capture_mode, "device": prepared}
