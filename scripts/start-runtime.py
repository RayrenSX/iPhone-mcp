"""Invoke the actual MCP background-start tool without sending phone input."""
import asyncio
import argparse
import json
import sys
from datetime import timedelta
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from iphonemirror_mcp.credentials import client_overrides


def startup_failure(result):
    # Retain actionable known codes without printing arbitrary exception details.
    actions = {
        "RUNTIME_PATH_INVALID": "Correct or unset IPHONEMIRROR_EXE, then rerun startup.",
        "RUNTIME_PROCESS_CONFLICT": "Close the other iPhoneMirror build normally, then rerun startup.",
        "RUNTIME_UPGRADE_REQUIRED": "Install a compatible runtime and the on-demand patch for --mode on_demand; --mode continuous requires background management support.",
        "CONTROL_LOCKED": "Release the device control lease before preparing capture.",
        "WINDOW_OPEN": "Close the device preview before selecting --mode on_demand.",
        "DEVICE_NOT_FOUND": "Select --device-id from list_devices and rerun startup.",
    }
    for code, action in actions.items():
        if any(c.type == "text" and code + ":" in c.text for c in result.content):
            print(f"{code}: {action}")
            return 2
    print("Background startup failed. Check the installed runtime and port.")
    return 2


async def run(capture_mode="on_demand", device_id=None):
    parameters = StdioServerParameters(command=sys.executable,
        args=["-m", "iphonemirror_mcp", "--local-key-store"], env=client_overrides())
    async with stdio_client(parameters) as (read, write):
        # USB preparation can require two 65s calls plus launch and first-frame polling.
        async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=200)) as session:
            await session.initialize()
            arguments = {"capture_mode": capture_mode}
            if device_id is not None:
                arguments["device_id"] = device_id
            result = await session.call_tool("start_iphonemirror", arguments)
            if result.isError:
                return startup_failure(result)
            output = json.loads(next(c.text for c in result.content if c.type == "text"))
            if output.get("actionRequired") == "wait_for_setup":
                setup = output["setup"]
                while True:
                    print(json.dumps({"setup": setup}), flush=True)
                    if setup["state"] != "running":
                        break
                    result = await session.call_tool("get_setup_status", {
                        "job_id": setup["jobId"], "after_revision": setup["revision"], "timeout": 20,
                    })
                    if result.isError:
                        print("Runtime setup status failed. Diagnose installation before retrying.")
                        return 2
                    setup = json.loads(next(c.text for c in result.content if c.type == "text"))
                if setup["state"] != "completed":
                    return 2
                # Installation jobs belong to this MCP process. Keep its connection
                # alive until completion, then prepare with the original mode/device.
                result = await session.call_tool("start_iphonemirror", arguments)
                if result.isError:
                    return startup_failure(result)
                output = json.loads(next(c.text for c in result.content if c.type == "text"))
            output.pop("device_id", None)
            print(json.dumps(output, indent=2))
            return 0 if output.get("devicePrepared") else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("on_demand", "continuous"), default="on_demand",
                        help="Screen observation mode (default: on_demand)")
    parser.add_argument("--continuous-capture", action="store_true",
                        help="Compatibility alias for --mode continuous")
    parser.add_argument("--device-id", help="Select the device_id returned by list_devices when several are online")
    arguments = parser.parse_args()
    mode = "continuous" if arguments.continuous_capture else arguments.mode
    sys.exit(asyncio.run(run(mode, arguments.device_id)))
