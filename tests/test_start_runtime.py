"""Startup must keep installation jobs alive in their owning MCP session."""
import asyncio
import importlib.util
import io
import json
import os
import sys
import tempfile
import textwrap
import unittest
from contextlib import asynccontextmanager, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mcp import StdioServerParameters


spec = importlib.util.spec_from_file_location("start_runtime", Path(__file__).parents[1] / "scripts/start-runtime.py")
start_runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(start_runtime)


def result(data, *, error=False):
    return SimpleNamespace(isError=error, content=[SimpleNamespace(type="text", text=json.dumps(data))])


class StartRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_startup_errors_report_known_action_without_private_details(self):
        for code in ("RUNTIME_PATH_INVALID", "RUNTIME_UPGRADE_REQUIRED", "WINDOW_OPEN"):
            with self.subTest(code=code):
                status, calls, output = await self.run_script([result(code + ": private-error-detail", error=True)])
                self.assertEqual(status, 2)
                self.assertEqual(len(calls), 1)
                self.assertIn(code, output)
                self.assertNotIn("private-error-detail", output)

    async def run_script(self, responses):
        calls = []
        connected = False
        responses = iter(responses)

        class Session:
            async def initialize(self):
                pass

            async def call_tool(self, name, args):
                if not connected:
                    raise AssertionError("Installation lost its MCP connection")
                calls.append((name, args))
                return next(responses)

        @asynccontextmanager
        async def stdio(*args, **kwargs):
            nonlocal connected
            connected = True
            try:
                yield None, None
            finally:
                connected = False

        @asynccontextmanager
        async def session(*args, **kwargs):
            yield Session()

        output = io.StringIO()
        with patch.object(start_runtime, "stdio_client", stdio), patch.object(start_runtime, "ClientSession", session), redirect_stdout(output):
            code = await start_runtime.run("continuous", "private-device")
        self.assertFalse(connected)
        self.assertNotIn("private-device", output.getvalue())
        return code, calls, output.getvalue()

    async def test_waits_through_progress_then_reuses_original_start_arguments(self):
        code, calls, _ = await self.run_script([
            result({"actionRequired": "wait_for_setup", "setup": {"jobId": "job", "revision": 1, "state": "running"}}),
            result({"jobId": "job", "revision": 2, "state": "running"}),
            result({"jobId": "job", "revision": 3, "state": "completed"}),
            result({"devicePrepared": True, "device_id": "private-device"}),
        ])
        self.assertEqual(code, 0)
        self.assertEqual(calls, [
            ("start_iphonemirror", {"capture_mode": "continuous", "device_id": "private-device"}),
            ("get_setup_status", {"job_id": "job", "after_revision": 1, "timeout": 20}),
            ("get_setup_status", {"job_id": "job", "after_revision": 2, "timeout": 20}),
            ("start_iphonemirror", {"capture_mode": "continuous", "device_id": "private-device"}),
        ])

    async def test_setup_failure_or_human_action_stops_without_restarting(self):
        for state in ("failed", "action_required"):
            with self.subTest(state=state):
                code, calls, output = await self.run_script([
                    result({"actionRequired": "wait_for_setup", "setup": {"jobId": "job", "revision": 0, "state": "running"}}),
                    result({"jobId": "job", "revision": 1, "state": state, "actionRequired": "diagnose_installation"}),
                ])
                self.assertEqual(code, 2)
                self.assertEqual(len(calls), 2)
                self.assertIn("diagnose_installation", output)

    async def test_status_error_does_not_retry_installation_or_expose_error_detail(self):
        code, calls, output = await self.run_script([
            result({"actionRequired": "wait_for_setup", "setup": {"jobId": "job", "revision": 0, "state": "running"}}),
            result("private-error-detail", error=True),
        ])
        self.assertEqual(code, 2)
        self.assertEqual(len(calls), 2)
        self.assertNotIn("private-error-detail", output)

    async def test_finished_installation_does_not_change_mode_on_startup_error(self):
        status, calls, output = await self.run_script([
            result({"actionRequired": "wait_for_setup", "setup": {"jobId": "job", "revision": 1, "state": "completed"}}),
            result("RUNTIME_UPGRADE_REQUIRED: private-error-detail", error=True),
        ])
        self.assertEqual(status, 2)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        self.assertIn("RUNTIME_UPGRADE_REQUIRED", output)
        self.assertNotIn("private-error-detail", output)

    async def test_real_stdio_setup_worker_finishes_before_server_shutdown(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            helper = folder / "server.py"
            helper.write_text(textwrap.dedent('''
                from contextlib import nullcontext
                from pathlib import Path
                from threading import Event
                from types import SimpleNamespace
                import os
                from iphonemirror_mcp import setup, server
                from iphonemirror_mcp.runtime import RuntimeClient

                assert os.environ["IPHONEMIRROR_API_KEY"] == "fixture-key"
                assert os.environ["IPHONEMIRROR_API_URL"] == "http://127.0.0.1:12345"
                assert os.environ["IPHONEMIRROR_EXE"] == "fixture-runtime"
                completed = Path(__file__).with_name("completed")
                polled = Event()
                original_status = setup.SetupJobs.status
                def status(self, job_id, after_revision=None, timeout=0):
                    if after_revision is not None:
                        polled.set()
                    return original_status(self, job_id, after_revision, timeout)
                def executable():
                    if not completed.exists():
                        raise RuntimeError("RUNTIME_NOT_INSTALLED")
                    return completed.with_name("iPhoneMirror.exe")
                def install(progress, proxy=None):
                    if not polled.wait(10):
                        raise RuntimeError("Client never waited for setup")
                    completed.write_text("installed")
                    return executable()
                async def app_status(self):
                    return {"background": True, "apiRunning": True, "onDemandCaptureVersion": 1}
                async def request(self, method, path, *args, **kwargs):
                    if path == "devices":
                        return {"devices": [{"id": "fake-device", "online": True}]}
                    if path.endswith("/prepare"):
                        return {"screenshotAvailable": True, "controlAvailable": True}
                    raise AssertionError(path)
                setup.SetupGate = nullcontext
                setup.SetupJobs.status = status
                setup.install_runtime = install
                RuntimeClient.executable = staticmethod(executable)
                RuntimeClient.launch = staticmethod(lambda *args: SimpleNamespace(poll=lambda: None))
                RuntimeClient.app_status = app_status
                RuntimeClient.request = request
                server.main()
            '''), encoding="utf-8")
            def parameters(**kwargs):
                return StdioServerParameters(command=sys.executable, args=[str(helper)], env=kwargs["env"])

            overrides = {"IPHONEMIRROR_API_KEY": "fixture-key", "IPHONEMIRROR_API_URL": "http://127.0.0.1:12345",
                         "IPHONEMIRROR_EXE": "fixture-runtime"}
            with patch.dict(os.environ, overrides), patch.object(start_runtime, "StdioServerParameters", parameters), redirect_stdout(io.StringIO()):
                code = await asyncio.wait_for(start_runtime.run(), timeout=20)
            self.assertEqual(code, 0)
            self.assertEqual((folder / "completed").read_text(), "installed")
