"""HTTP adapter. Credentials and leases stay inside this process."""

import asyncio
import os
import stat
from contextlib import suppress
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx


class AutomationError(RuntimeError):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.status = status


class AutomationClient:
    def __init__(self, key: str, address: str = "http://127.0.0.1:17890", *, transport=None):
        url = urlsplit(address)
        if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost"}
                or url.username is not None or url.password is not None
                or url.path not in {"", "/"} or url.query or url.fragment):
            raise ValueError("IPHONEMIRROR_API_URL must be a local HTTP origin, e.g. http://127.0.0.1:17890")
        if not key.strip() or any(c in key for c in "\r\n"):
            raise ValueError("Set IPHONEMIRROR_API_KEY to the key copied from Developer tools")
        self.http = httpx.AsyncClient(
            base_url=address.rstrip("/") + "/api/v1/", headers={"X-API-Key": key},
            timeout=httpx.Timeout(30, connect=3), follow_redirects=False, trust_env=False,
            transport=transport or httpx.AsyncHTTPTransport(retries=0),
        )
        self.sessions: dict[str, str] = {}
        self._cleanup_tokens: dict[str, str] = {}
        self._lease_durations: dict[str, int] = {}
        self._lease_locks: dict[str, asyncio.Lock] = {}
        self.observations: dict[str, dict] = {}

    @staticmethod
    def path(device_id: str, suffix: str = "") -> str:
        if not device_id or device_id in {".", ".."}:
            raise ValueError("Use the opaque device_id returned by list_devices")
        return "devices/" + quote(device_id, safe="") + suffix

    async def request(self, method: str, path: str, body=None, *, device_id=None,
                      control=False, binary=False, with_geometry=False, timeout=None, content=None, headers=None):
        headers = dict(headers or {})
        if control:
            if device_id in self._cleanup_tokens:
                raise RuntimeError("CONTROL_REQUIRED: release the invalidated control session before acquiring again")
            token = self.sessions.get(device_id)
            if token is None:
                raise RuntimeError("CONTROL_REQUIRED: call acquire_control for this device first")
            headers["X-Control-Session"] = token
        try:
            options = {"timeout": timeout} if timeout is not None else {}
            response = await self.http.request(method, path, json=body, content=content, headers=headers, **options)
        except httpx.TimeoutException:
            raise RuntimeError("API_TIMEOUT: the action may already have happened. Do not retry input automatically; inspect device status and screenshot first.") from None
        except httpx.RequestError:
            raise RuntimeError("API_CONNECTION_FAILED: check iPhoneMirror and its local Automation API. Input effects may be unknown; do not retry input automatically.") from None
        if not response.is_success:
            # Do not expose headers, request bodies, or redirects containing credentials.
            try:
                detail = response.json()["error"]
                code, message = detail["code"], detail["message"]
                if not isinstance(code, str) or not isinstance(message, str):
                    raise ValueError()
            except (ValueError, KeyError, TypeError):
                code, message = "API_HTTP_ERROR", f"HTTP {response.status_code}"
            retry = response.headers.get("Retry-After")
            hint = f". Retry-After: {retry}" if response.status_code == 429 and retry else ""
            raise AutomationError(code, message + hint, response.status_code)
        if binary:
            if response.headers.get("content-type", "").split(";")[0] != "image/png" or not response.content.startswith(b"\x89PNG\r\n\x1a\n"):
                raise RuntimeError("INVALID_API_RESPONSE: expected a PNG screenshot")
            if with_geometry:
                return response.content, response.headers.get("X-Screenshot-Geometry-Version")
            return response.content
        if response.status_code == 204:
            return {"status": "completed"}
        try:
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError()
            return result
        except ValueError:
            raise RuntimeError("INVALID_API_RESPONSE: expected a JSON object") from None

    async def acquire(self, device_id: str, duration_seconds: int):
        async with self._lease_locks.setdefault(device_id, asyncio.Lock()):
            return await self._acquire_locked(device_id, duration_seconds)

    async def _acquire_locked(self, device_id: str, duration_seconds: int, *, timeout=None):
        previous = self.sessions.get(device_id)
        result = await self.request("POST", self.path(device_id, "/control/acquire"),
                                    {"durationSeconds": duration_seconds}, device_id=device_id,
                                    control=previous is not None, timeout=timeout)
        token = result.get("sessionToken")
        if not isinstance(token, str) or not token:
            raise RuntimeError("INVALID_API_RESPONSE: missing control session")
        if previous is not None and token != previous:
            # Older hosts can grant a new lease when the previous one has expired.
            # Retain that token for cleanup only, even if release is interrupted.
            if len(token) == 64 and all(c in "0123456789abcdefABCDEF" for c in token):
                self._cleanup_tokens[device_id] = token
                with suppress(RuntimeError):
                    await self._release_locked(device_id, token, timeout=3)
            raise RuntimeError("CONTROL_REQUIRED: renewal changed the control session; release it before acquiring again")
        self.sessions[device_id] = token
        self._lease_durations[device_id] = duration_seconds
        return {"status": "acquired", "expiresAt": result.get("expiresAt")}

    async def release(self, device_id: str):
        async with self._lease_locks.setdefault(device_id, asyncio.Lock()):
            token = self._cleanup_tokens.get(device_id) or self.sessions.get(device_id)
            if token is None:
                return {"status": "not_acquired"}
            await self._release_locked(device_id, token)
            return {"status": "released"}

    async def _release_locked(self, device_id: str, token: str, *, timeout=None):
        # Retain the token on failure so an explicit release can be attempted again.
        await self.request("POST", self.path(device_id, "/control/release"),
                           headers={"X-Control-Session": token}, timeout=timeout)
        self._cleanup_tokens.pop(device_id, None)
        self.sessions.pop(device_id, None)
        self._lease_durations.pop(device_id, None)

    async def managed_request(self, device_id: str, suffix: str, body=None, **options):
        """Keep the explicitly acquired lease alive for one possibly long Hub mutation."""
        token = self.sessions.get(device_id)
        if token is None:
            raise RuntimeError("CONTROL_REQUIRED: call acquire_control for this device first")

        async def renew():
            async with self._lease_locks[device_id]:
                if self.sessions.get(device_id) != token:
                    raise RuntimeError("CONTROL_REQUIRED: the original control lease ended")
                duration = self._lease_durations[device_id]
                await self._acquire_locked(device_id, duration, timeout=5)
                return duration

        duration = await renew()
        if self.sessions.get(device_id) != token:
            raise RuntimeError("CONTROL_REQUIRED: the original control lease ended")
        # Pin the token at admission. A simultaneous release/reacquire must never
        # let an older operation run under the replacement lease.
        headers = {**options.pop("headers", {}), "X-Control-Session": token}
        operation = asyncio.create_task(self.request("POST", self.path(device_id, suffix), body,
                                                     headers=headers, **options))
        try:
            while not (await asyncio.wait({operation}, timeout=min(30, duration / 3)))[0]:
                try:
                    duration = await renew()
                except RuntimeError:
                    if operation.done():
                        return operation.result()
                    raise RuntimeError("CONTROL_RENEWAL_FAILED: inspect the outcome before attempting the operation again") from None
            return operation.result()
        finally:
            if not operation.done():
                operation.cancel()
            await asyncio.gather(operation, return_exceptions=True)

    async def install_package(self, device_id: str, kind: str, file_path: str):
        source = Path(file_path)
        suffix = source.suffix.lower()
        allowed, maximum = ({".ipa"}, 512 * 1024**2) if kind == "apps" else (
            {".mobileconfig", ".mobileprovision"}, 8 * 1024**2)
        if not source.is_absolute() or suffix not in allowed or not source.is_file():
            raise ValueError(f"Select an absolute path to a local {' or '.join(sorted(allowed))} file")
        try:
            with source.open("rb") as package:
                info = os.fstat(package.fileno())
                if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= maximum:
                    raise ValueError(f"Package size must be between 1 and {maximum} bytes")

                async def chunks():
                    remaining = info.st_size
                    while remaining:
                        chunk = package.read(min(remaining, 64 * 1024))
                        if not chunk:
                            raise RuntimeError("FILE_CHANGED: the package changed during upload")
                        remaining -= len(chunk)
                        yield chunk

                return await self.managed_request(device_id, f"/{kind}/install", content=chunks(), headers={
                    "Content-Type": "application/octet-stream", "Content-Length": str(info.st_size),
                    "X-File-Name": "package" + suffix,
                }, timeout=httpx.Timeout(425, connect=3, write=90))
        except OSError:
            raise RuntimeError("PACKAGE_UNREADABLE: check the selected local file and inspect any pending install") from None

    async def input(self, device_id: str, action: str, **body):
        return await self.request("POST", self.path(device_id, "/input/" + action),
                                  body, device_id=device_id, control=True)

    async def close(self):
        async def release_one(device_id):
            try:
                await asyncio.wait_for(self.release(device_id), timeout=3)
            except (Exception, asyncio.CancelledError):
                pass  # App-side TTL also revokes leases after abrupt process termination.
        try:
            await asyncio.gather(*(release_one(d) for d in list(self.sessions)))
        finally:
            await self.http.aclose()
