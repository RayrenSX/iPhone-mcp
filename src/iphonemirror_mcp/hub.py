"""Typed MCP adapters for iPhoneMirror's public Device Hub API."""

import base64
from typing import Annotated, Literal

from mcp.server.fastmcp import Context, FastMCP, Image
from mcp.types import ToolAnnotations
from pydantic import Field, StrictBool

from .client import AutomationClient, AutomationError

BundleId = Annotated[str, Field(max_length=512, pattern=r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)+$")]
FileRoot = Literal["media", "crashes", "documents"]
FilePath = Annotated[str, Field(max_length=2048)]
Offset = Annotated[int, Field(ge=0, le=2**53 - 1)]
PageSize = Annotated[int, Field(ge=1, le=500)]
ProfileKind = Literal["provisioning", "configuration"]
Setting = Literal["showBorders", "increaseContrast", "reduceMotion", "reduceTransparency", "voiceOver",
                  "colorFilter", "liquidGlass", "textSize", "appearance", "largerAccessibilitySizes",
                  "lookAndFeel", "supportedLooksAndFeels"]
Button = Literal["home", "app_switcher", "lock", "volume_up", "volume_down"]
SettingValue = StrictBool | Annotated[float, Field(strict=True, allow_inf_nan=False)] | str
MAX_ICON_BYTES = 2 * 1024**2


def api(ctx: Context) -> AutomationClient:
    return ctx.request_context.lifespan_context.connect()


def unavailable(error: AutomationError) -> bool:
    return error.code in {"API_HTTP_ERROR", "INVALID_REQUEST"} and error.status in {404, 405}


async def actions(client: AutomationClient) -> dict:
    try:
        return await client.request("GET", "hub/actions")
    except AutomationError as error:
        if unavailable(error):
            raise RuntimeError("RUNTIME_UPGRADE_REQUIRED: select an iPhoneMirror build with Device Hub API support") from None
        raise


async def hub(ctx: Context, device_id: str, operation: str, *, control=False, timeout=45, **arguments) -> dict:
    client = api(ctx)
    suffix = "/hub/" + operation
    try:
        if control:
            return await client.managed_request(device_id, suffix, arguments, timeout=timeout)
        return await client.request("POST", client.path(device_id, suffix), arguments, timeout=timeout)
    except AutomationError as error:
        if unavailable(error):
            raise RuntimeError("RUNTIME_UPGRADE_REQUIRED: select an iPhoneMirror build with Device Hub API support") from None
        raise


async def install(ctx: Context, device_id: str, kind: str, file_path: str) -> dict:
    try:
        return await api(ctx).install_package(device_id, kind, file_path)
    except AutomationError as error:
        if unavailable(error):
            raise RuntimeError("RUNTIME_UPGRADE_REQUIRED: select an iPhoneMirror build with package upload endpoints") from None
        raise


def file_arguments(root: FileRoot, path: str, bundle_id: str | None) -> dict:
    if any(c in path for c in ("\\", ":")) or (path and any(
        part in {"", ".", ".."} or any(ord(c) < 32 for c in part) for part in path.split("/")
    )):
        raise ValueError("Use a path relative to the selected device file root")
    if (root == "documents") != (bundle_id is not None):
        raise ValueError("Supply bundle_id exactly when using the documents root")
    return {"root": root, "path": path, **({"bundleId": bundle_id} if bundle_id else {})}


def register_hub_tools(mcp: FastMCP, read: ToolAnnotations, write: ToolAnnotations):
    stream = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)

    @mcp.tool(annotations=read)
    async def list_device_hub_actions(ctx: Context) -> dict:
        """List the running iPhoneMirror API's public Device Hub actions, lease policies, and timeouts."""
        return await actions(api(ctx))

    @mcp.tool(annotations=read)
    async def get_device_hub_capabilities(device_id: str, ctx: Context) -> dict:
        """Inspect the prepared CoreDevice bridge's advertised services, settings and limits."""
        return await hub(ctx, device_id, "capabilities")

    @mcp.tool(annotations=read)
    async def get_device_info(device_id: str, ctx: Context) -> dict:
        """Read device, battery, and storage info. Results may contain hardware identifiers."""
        return await hub(ctx, device_id, "device_info")

    @mcp.tool(annotations=read)
    async def get_device_tunnel(device_id: str, ctx: Context) -> dict:
        """Inspect the currently selected device's existing CoreDevice tunnel."""
        return await hub(ctx, device_id, "tunnel_info")

    @mcp.tool(annotations=read)
    async def list_apps(device_id: str, ctx: Context, include_hidden: bool = False,
                        include_internal: bool = False, include_clips: bool = False) -> dict:
        """List installed apps and their bundle IDs. Options request additional app categories."""
        return await hub(ctx, device_id, "apps", includeHidden=include_hidden,
                         includeInternal=include_internal, includeClips=include_clips)

    @mcp.tool(annotations=read, structured_output=False)
    async def get_app_icon(device_id: str, bundle_id: BundleId, ctx: Context) -> Image:
        """Read the installed application's PNG icon."""
        result = await hub(ctx, device_id, "get_app_icon", bundleId=bundle_id)
        try:
            encoded = result["data"]
            if (result.get("mimeType") != "image/png" or not isinstance(encoded, str)
                    or len(encoded) > 4 * ((MAX_ICON_BYTES + 2) // 3)):
                raise ValueError()
            data = base64.b64decode(encoded, validate=True)
            if len(data) > MAX_ICON_BYTES or not data.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError()
        except (KeyError, ValueError):
            raise RuntimeError("INVALID_API_RESPONSE: expected a bounded PNG app icon") from None
        return Image(data=data, format="png")

    @mcp.tool(annotations=write)
    async def launch_app(device_id: str, bundle_id: BundleId, ctx: Context) -> dict:
        """Launch the installed application once, preserving any existing process. Requires control."""
        return await hub(ctx, device_id, "launch", control=True, bundleId=bundle_id)

    @mcp.tool(annotations=write)
    async def restart_app_with_metal_hud(device_id: str, bundle_id: BundleId, ctx: Context) -> dict:
        """Restart an installed app with Apple Metal HUD enabled. Requires control. Verify the HUD on screen."""
        return await hub(ctx, device_id, "restart_with_metal_hud", control=True, bundleId=bundle_id)

    @mcp.tool(annotations=read)
    async def list_processes(device_id: str, ctx: Context) -> dict:
        """List processes reported by CoreDevice on this phone."""
        return await hub(ctx, device_id, "list_processes")

    @mcp.tool(annotations=write)
    async def terminate_app(device_id: str, pid: Annotated[int, Field(strict=True, ge=1, le=2**31 - 1)],
                            ctx: Context, signal: Literal[15, 9] = 15) -> dict:
        """Send SIGTERM (15) or SIGKILL (9) to an authorized current app PID from list_processes. Requires control."""
        return await hub(ctx, device_id, "terminate_app", control=True, pid=pid, signal=signal)

    @mcp.tool(annotations=write)
    async def install_app(device_id: str, file_path: str, ctx: Context) -> dict:
        """Install a signed IPA from an absolute path on this PC (up to 512 MiB). Requires control."""
        return await install(ctx, device_id, "apps", file_path)

    @mcp.tool(annotations=write)
    async def uninstall_app(device_id: str, bundle_id: BundleId, ctx: Context) -> dict:
        """Uninstall the specified application. This can delete its data. Requires control."""
        return await hub(ctx, device_id, "uninstall_app", control=True, timeout=130, bundleId=bundle_id)

    @mcp.tool(annotations=read)
    async def list_profiles(device_id: str, ctx: Context, kind: Literal["all", "provisioning", "configuration"] = "all") -> dict:
        """List installed provisioning and configuration profiles, including any per-kind errors."""
        return await hub(ctx, device_id, "list_profiles", kind=kind)

    @mcp.tool(annotations=write)
    async def install_profile(device_id: str, file_path: str, ctx: Context) -> dict:
        """Install an absolute local .mobileprovision or .mobileconfig (up to 8 MiB). Requires control. iOS may require confirmation."""
        return await install(ctx, device_id, "profiles", file_path)

    @mcp.tool(annotations=write)
    async def remove_profile(device_id: str, kind: ProfileKind,
                             profile_id: Annotated[str, Field(min_length=1, max_length=512)], ctx: Context) -> dict:
        """Remove one installed profile by its kind and ID from list_profiles. Requires control."""
        return await hub(ctx, device_id, "remove_profile", control=True, kind=kind, id=profile_id)

    @mcp.tool(annotations=read)
    async def list_device_directory(device_id: str, ctx: Context, path: FilePath = "", root: FileRoot = "media",
                                    bundle_id: BundleId | None = None,
                                    offset: Annotated[int, Field(ge=0, le=100000)] = 0, limit: PageSize = 100) -> dict:
        """List one page of media, crash reports or an app's shared Documents. Pass bundle_id for documents."""
        return await hub(ctx, device_id, "list_dir", **file_arguments(root, path, bundle_id),
                         offset=offset, limit=limit)

    @mcp.tool(annotations=read, structured_output=False)
    async def read_device_file(device_id: str, path: Annotated[FilePath, Field(min_length=1)], ctx: Context,
                               root: FileRoot = "media", bundle_id: BundleId | None = None, offset: Offset = 0,
                               length: Annotated[int, Field(ge=1, le=192 * 1024)] = 16384) -> dict:
        """Read one Base64 file chunk with offset, size, modification time and EOF. Pass bundle_id for documents."""
        return await hub(ctx, device_id, "read_file", **file_arguments(root, path, bundle_id), offset=offset, length=length)

    @mcp.tool(annotations=stream)
    async def start_device_logs(device_id: str, ctx: Context) -> dict:
        """Open a device syslog subscription. Poll within 60 seconds and stop when finished. Logs may contain private data."""
        return await hub(ctx, device_id, "syslog_start")

    @mcp.tool(annotations=read)
    async def poll_device_logs(device_id: str, stream_id: str, ctx: Context,
                               cursor: Offset = 0, limit: PageSize = 50) -> dict:
        """Read buffered syslog lines after cursor. Continue with the returned cursor and check dropped and running."""
        return await hub(ctx, device_id, "syslog_poll", streamId=stream_id, cursor=cursor, limit=limit)

    @mcp.tool(annotations=stream)
    async def stop_device_logs(device_id: str, stream_id: str, ctx: Context) -> dict:
        """Close the identified device syslog subscription."""
        return await hub(ctx, device_id, "syslog_stop", streamId=stream_id)

    @mcp.tool(annotations=read)
    async def get_device_settings_capabilities(device_id: str, ctx: Context) -> dict:
        """Check setting and simulated-location service availability, writable keys and text sizes."""
        return await hub(ctx, device_id, "settings_probe")

    @mcp.tool(annotations=read)
    async def list_device_settings(device_id: str, ctx: Context) -> dict:
        """Read supported system settings. Check available and error on each setting."""
        return await hub(ctx, device_id, "get_settings")

    @mcp.tool(annotations=read)
    async def get_device_setting(device_id: str, key: Setting, ctx: Context) -> dict:
        """Read a single device setting."""
        return await hub(ctx, device_id, "get_setting", key=key)

    @mcp.tool(annotations=write)
    async def set_device_setting(device_id: str, key: Setting, value: SettingValue, ctx: Context) -> dict:
        """Set a writable setting. Use a boolean toggle, light/dark appearance, liquidGlass opacity 0..1,
        or a textSize value from get_device_settings_capabilities. Requires control.
        """
        if key in {"lookAndFeel", "supportedLooksAndFeels"}:
            raise ValueError("This setting is read-only")
        if key == "appearance":
            valid = value in ("light", "dark")
        elif key == "liquidGlass":
            valid = type(value) is float and 0 <= value <= 1
        elif key == "textSize":
            valid = isinstance(value, str) and bool(value)
        else:
            valid = type(value) is bool
        if not valid:
            raise ValueError("Value type or range does not match the selected setting")
        return await hub(ctx, device_id, "set_setting", control=True, key=key, value=value)

    @mcp.tool(annotations=write)
    async def set_simulated_location(device_id: str, latitude: Annotated[float, Field(strict=True, ge=-90, le=90)],
                                     longitude: Annotated[float, Field(strict=True, ge=-180, le=180)], ctx: Context) -> dict:
        """Set a developer-mode simulated location in decimal degrees for testing. Requires control."""
        return await hub(ctx, device_id, "set_location", control=True, latitude=latitude, longitude=longitude)

    @mcp.tool(annotations=write)
    async def clear_simulated_location(device_id: str, ctx: Context) -> dict:
        """Clear the phone's simulated location. Requires control."""
        return await hub(ctx, device_id, "clear_location", control=True)

    @mcp.tool(annotations=write)
    async def request_device_power_action(device_id: str, action: Literal["restart", "shutdown", "sleep"],
                                          ctx: Context) -> dict:
        """Request restart, shutdown or sleep for the explicit device. Requires control. May disconnect the phone."""
        return await hub(ctx, device_id, "device_action", control=True, action=action)

    @mcp.tool(annotations=write)
    async def press_device_button(device_id: str, button: Button, ctx: Context) -> dict:
        """Send one phone button action over the Device Hub bridge. Requires control. Verify on a fresh screenshot."""
        return await hub(ctx, device_id, "press_button", control=True, button=button)
