# Instructions for AI agents

This repository is an installable MCP server for real iPhone/iPad observation and control
through **Mirract (formerly iPhoneMirror) for Windows**. Read README.md and docs/SETUP.md first.
When asked to install/configure this project, execute the steps; do not just describe them.
Use docs/README.md for navigation, docs/TOOLS.md for tool contracts and
docs/DEVELOPMENT.md for contributor checks. Historical reports are evidence, not setup instructions.

## Configure this machine

1. Use Windows 10/11 x64 and Python 3.11+ (3.13 recommended). Work from this checkout;
   never substitute paths from historical validation reports. Install missing Python with
   `winget install --exact --id Python.Python.3.13 --accept-package-agreements --accept-source-agreements`
   when installation is authorized; rediscover the executable after installation.
2. For Mirract Device Hub and native OCR, run
   `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/bootstrap.ps1 -Mirract`.
   This selects the pinned Mirract 1.8.5 portable app. Use explicit continuous capture.
   To register an existing compatible build, use setup.ps1 -DeviceHubRuntime -MirrorPath <actual-exe>.
   For the original MCP runtime with nine phone shortcuts run
   `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/bootstrap.ps1`.
   Bootstrap installs missing Python using winget and downloads/checksums this repository's
   runtime-v0.2.1 background runtime if no app is running. Official older runtimes lack
   the management endpoints; don't use them for background startup.
   Close a conflicting build normally before switching. A `-MirrorPath <actual-exe>` overrides runtime discovery.
3. Follow docs/SETUP.md to prepare USB drivers, Trust This Computer, capture and wired control.
   Headless prepare_iphone_environment / scripts/setup-drivers.py handles missing Apple USB support and filters.
   It requires driverSetupVersion=1 (runtime-v0.2.1) or the pinned official Mirract driver digest.
   Present structured actionRequired to the human; never open the driver-manager GUI.
   Human UAC and on-phone prompts cannot be completed by a headless agent. Don't reinstall
   drivers when an existing device already works. Setup creates .venv, installs this package,
   registers `iphone-mcp` in Codex, exports a credential-free client JSON, and runs diagnosis.
   Without Codex use bootstrap `-SkipCodex` and import artifacts/mcp-config.json in the chosen MCP client.
   For an already configured app, `scripts/setup.ps1 -EnableAutomationApi` avoids downloading.
   Bootstrap/setup default to explicit continuous capture for the published runtime.
   For a patched app use -CaptureMode on_demand; see docs/CAPTURE_MODES.md.
   This selection only prepares the device; it does not persist a new MCP default.
   Later start_iphonemirror calls against the published runtime must explicitly use continuous.
   start-runtime.py also defaults to on_demand; pass --mode continuous for the published runtime.
   Driver setup device_id comes from setup.devices (setup: IDs); runtime/input device_id
   comes from list_devices. Never interchange these identifiers.
4. Resolve failed checks, then rerun `.venv/Scripts/python.exe scripts/doctor.py`.
   Exit 0 means a real screenshot succeeded through stdio MCP and API. Check `controlReady`
   and each device's `ocr` separately; observation readiness does not imply input readiness.
5. Open a new Codex session (running tool catalogs may not reload). Call start_iphonemirror,
   then list_devices,
   get_device_status and snapshot through the client's actual MCP tools. Report whether the
   client invocation was verified or only the stdio diagnostic was verified.

USB connection, unlocking, Trust This Computer, pairing and on-phone permission prompts
may require the human. Continue all independent configuration before asking for these.
Use start_iphonemirror for hidden capture/control preparation; specify device_id when multiple
devices are online. Read devicePrepared/actionRequired rather than assuming readiness.
Follow the user's capture_mode choice: on_demand for individual USB screenshots (tool default,
requires the supplemental runtime patch), continuous for a video frame cache. Release leases
before switching and close a preview before on_demand; do not silently switch modes on error.
Call open_independent_window only when a visible preview is requested; release the lease first.
Never weaken Codex permission settings just to make a diagnostic pass.
If start_iphonemirror returns wait_for_setup, keep the same MCP connection, wait on
get_setup_status and call startup again with the original device/mode after completion.
That job installs the runtime only; it does not install Python or prepare drivers.
For RUNTIME_PATH_INVALID, correct or unset IPHONEMIRROR_EXE rather than download repeatedly.

## Input and verification

Installation/doctor are observation-only on the phone. Input needs a user task authorizing
the intended device operation. Observe first; use current native screenshot coordinates and
geometry version; acquire a lease, act once, verify a fresh snapshot, release in finally.
Do not blindly execute scripts/plans/*.json: these are historical 1082x2340 device plans.
Never retry input after uncertain timeout. Do not paste into or submit unrelated apps.
OCR provides text boxes, not an iOS accessibility tree or application debug logs.

## Development

Run `.venv/Scripts/python.exe -m unittest discover -s tests -v` and pip check for code changes.
Keep stdout reserved for MCP protocol. Never commit artifacts, screenshots, clipboard data,
device identifiers, .venv, settings files or API credentials. Keys stay in current-user DPAPI;
do not copy them to Codex config. Docs must distinguish dispatch from verified UI effects.
