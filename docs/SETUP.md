# 安装与排错

[文档导航](README.md) · [采集模式](CAPTURE_MODES.md) · [工具参考](TOOLS.md)

## 首次安装

使用 Windows 10/11 x64、Python 3.11+（推荐 3.13）。从当前 checkout 执行，示例路径必须替换为实际路径。
默认注册 Codex 需要已安装且可从 PATH 调用的 Codex CLI。

```powershell
git clone https://github.com/RayrenSX/iPhone-mcp.git
cd iPhone-mcp
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/bootstrap.ps1 -Mirract
```

bootstrap 检测 Python，缺失时尝试用 winget 安装；随后创建 .venv、安装包、检查依赖、导出
artifacts/mcp-config.json 并注册 iphone-mcp。上面的命令选择
[Mirract 1.8.5 完整便携 ZIP](https://github.com/RayrenSX/iPhoneMirror/releases/tag/v1.8.5)，
安装到 `%LOCALAPPDATA%/iPhone-mcp/runtime/mirract-v1.8.5/app`。
首次下载校验 ZIP、主程序和驱动程序的[固定 SHA-256](../src/iphonemirror_mcp/mirract.json)，复用缓存时重新核对两个程序。
切换构建前正常退出其他运行中的版本。已在运行的同版程序可复用。

省略 `-Mirract` 时保留旧安装路径。没有运行中的兼容应用时下载固定的
[runtime-v0.2.1](https://github.com/RayrenSX/iPhone-mcp/releases/tag/runtime-v0.2.1)，校验 SHA256SUMS.txt，
默认安装到 %LOCALAPPDATA%/iPhone-mcp/runtime/v0.2.1/app。已有兼容应用则复用。
较早的上游运行包没有后台管理接口；正常退出后重新运行 bootstrap。

驱动通过命令行准备，不打开驱动管理器 GUI。最后隐藏启动应用、准备设备并执行真实截图/OCR 诊断。
安装脚本默认选择 continuous，因为发布运行包尚未包含按需截图补丁；
MCP 启动工具和 start-runtime.py 默认 on_demand。安装选择不会改变后续 MCP 默认值。
使用发布包时，后续启动同样显式选择 continuous；用户指定 on_demand 时构建并选择补丁运行包，
不能在失败后静默切换。详见[模式对照](CAPTURE_MODES.md)。

| bootstrap 参数 | 用途 |
|---|---|
| `-Mirract` | 选择官方 Mirract 1.8.5 并验证后台 API 和 Device Hub。仅支持 continuous。可配合 -MirrorPath 显式指定已有构建 |
| `-Python <exe>` | 指定实际 Python；无 winget 时先手动安装 Python |
| `-MirrorPath <exe>` | 选择现有兼容 iPhoneMirror.exe |
| `-CaptureMode continuous` 或 `on_demand` | 本次设备准备模式，默认 continuous |
| `-SkipCodex` | 不注册 Codex；导入生成的 JSON 到其他 MCP 客户端 |
| `-Proxy <HTTP(S)-URL>` | 运行包下载直连失败时使用代理，不修改系统代理 |
| `-SkipDrivers` | 跳过驱动准备，不证明驱动健康 |
| `-SkipDoctor` | 跳过设备准备/诊断，不证明手机就绪；仍会执行未跳过的驱动准备，应用也可能已启动 |

没有 Git 可下载仓库 ZIP。代理参数不负责 Python/pip 的所有网络请求。
不要使用已移除的 -OpenDriverManager，脚本会直接拒绝。

已有运行包可执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup.ps1 -EnableAutomationApi
```

setup 不下载运行包或安装驱动；支持 -Python、-MirrorPath、-CaptureMode、-SkipCodex、-SkipDoctor。
兼容后台运行包自动启用 API；较早应用的兼容路径可能通过 Windows UI 启用 API，不建议用于新安装。
更换运行包前正常退出旧应用，避免仍由旧进程提供 API。

## 接入带 Device Hub 的运行包

已有带后台管理和 Device Hub API 的 Mirract 1.8.5 或兼容构建时，在当前 checkout 执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup.ps1 `
  -MirrorPath 'C:/path/to/iPhoneMirror.exe' -DeviceHubRuntime -CaptureMode continuous
```

脚本隐藏启动所选应用，通过当前用户的 Automation API 验证后台管理和 Hub 目录，并登记已验证的可执行文件。
此入口适用于没有 `mcp-runtime.json` 的新版构建。更新所选可执行文件后重跑该命令，重新验证接口。
常规 `setup.ps1` 会沿用已登记且通过哈希检查的 Device Hub 构建。
仅验证运行时 API 和注册工具时可加 `-SkipDoctor`。

刷新 MCP 连接后调用 `list_device_hub_actions` 查看运行时公开的动作，再执行
`start_iphonemirror(capture_mode="continuous")` 和 `get_device_hub_capabilities`。
设备管理需要可用的 CoreDevice 管理桥，取决于当前设备的 USB/无线连接、绑定、Developer Mode 和 DDI。
目录可用而设备返回 `CAPABILITY_NOT_SUPPORTED` 时，检查原生反控准备结果。
固定发布的 `runtime-v0.2.1` 可继续用于原有工具。不同构建支持的采集模式见[采集模式](CAPTURE_MODES.md)。

## USB 与驱动准备

1. 连接 USB 数据线、解锁手机，出现“信任此电脑”时由人确认。
2. bootstrap 使用 scripts/setup-drivers.py；MCP 客户端使用 prepare_iphone_environment。
   支持有 driverSetupVersion=1 的运行包（如 runtime-v0.2.1），以及摘要与固定版本一致的官方 Mirract 1.8.5 驱动。
   未知构建即使可用 Device Hub 也不会自动运行未验证的无标记驱动。已有健康驱动可用 setup.ps1 直接登记应用。
   原生检查保留健康组件，仅安装缺失或修复异常驱动；UAC 由人确认。
3. 返回 jobId/revision 后，用 get_setup_status(job_id, after_revision=revision, timeout=20)
   等待变化，timeout 最大 30 秒、默认 0 为立即查询。保持同一 MCP 连接直到完成或需要人工处理。
4. state=action_required 或 failed 时读取 actionRequired/errorCode，按下表处理。
   driversReady=true 仅说明驱动检查/安装成功；phoneReady 不会因此自动变为 true。
5. 反控需要配对/绑定、Developer Mode 和匹配的 DDI；首次 DDI 下载需要网络。
   按需截图也使用控制通道，因此即使只观察也有这些要求。

**两种设备 ID 不能混用：**驱动安装的 device_id 来自 setup.devices，格式为 setup:…；
启动、截图与输入的 device_id 来自 list_devices 或启动返回的 device_id。
多设备时从相应列表明确选择。bootstrap 没有设备选择参数，可在它报告选择要求后运行
`scripts/setup-drivers.py --device-id <setup-id>`，再用 `start-runtime.py --device-id <app-device-id>` 准备目标设备。

| actionRequired | 处理 |
|---|---|
| connect_usb / replug_usb | 连接或拔插数据线，保持解锁；出现信任提示时确认 |
| select_device | 从当前安装任务的 devices 选择 setup: ID，再发起针对该设备的准备 |
| confirm_uac | 人工处理 Windows 安全桌面的管理员确认 |
| restart_windows | 保存工作并由人重启，之后重新检查 |
| wait_for_existing_installation | 等待已有安装结束，检查结果，不启动并行事务 |
| configure_runtime_path | 修正或清除 IPHONEMIRROR_EXE 后再试 |
| upgrade_runtime | 正常退出旧应用，选择具备所需接口的运行包 |
| diagnose_installation | 检查已发生的安装结果；失败或结果未知时不要循环重装 |

安装任务仅属于当前 MCP 进程，断开后不能凭旧 jobId 继续查询。驱动事务超时/断线后可能已完成，
先检查服务、驱动与原生日志，不重试结果未知的 MSI 操作。不要卸载已有可用设备的健康驱动。

## 启动与验收

发布运行包的诊断命令：

```powershell
.venv/Scripts/python.exe scripts/start-runtime.py --mode continuous
.venv/Scripts/python.exe scripts/doctor.py
codex mcp get iphone-mcp
```

补丁运行包使用 --mode on_demand。start-runtime.py 通过真实 stdio MCP 启动和准备设备，
不是仅启动进程；多设备用 --device-id。设备未选定或未准备成功时退出 2。
若缺少运行包，start_iphonemirror 创建仅安装运行包的任务并返回 wait_for_setup；
start-runtime.py 保持同一 MCP 会话等待，完成后使用原设备和模式再次启动。
失败或需要人工动作时退出 2，不重新安装或改换模式。该路径不安装 Python，也不代替驱动准备。

doctor 不会启动应用、安装驱动或发送手机输入。它枚举工具和设备，调用快照验证真实截图，
复用快照状态，另以不附图片的快照检查 OCR；不打印设备 ID、屏幕文字或密钥。

| 字段/结果 | 意义 |
|---|---|
| ready=true / 退出 0 | 至少一台设备成功返回截图 |
| controlReady=true | 至少一台成功截图的设备报告控制可用，未验证输入效果 |
| devices[*].ocr=true | OCR 调用成功，需逐设备检查；不保证识别内容正确 |
| 退出 2 | 未获得可用截图或诊断失败；查看 failedStage/action |
| devicePrepared=true | 启动时满足所选观察模式及 enable_control 的要求，仍需新快照验证 |

退出 0 不保证所有设备、OCR 或输入通过。安装验收还要刷新 MCP 或打开新会话，通过实际客户端依次调用
start_iphonemirror（显式模式）、list_devices、get_device_status、snapshot。
说明验证的是当前客户端工具，还是仅独立 stdio 诊断。观察通过不授权手机输入。

启动默认不打开预览，主窗口隐藏。仅用户要求可见画面时释放租约并调用 open_independent_window。
它会切换到持续采集；切回按需前关闭预览并释放租约。应用/预览可在 MCP 连接关闭后继续存在，
后台启动不永久改写保存的 API 启用偏好。

## MCP 配置与升级

通用客户端配置（用当前 checkout 的绝对路径替换示例）：

```json
{
  "mcpServers": {
    "iphone-mcp": {
      "command": "C:/path/to/iPhone-mcp/.venv/Scripts/python.exe",
      "args": ["-m", "iphonemirror_mcp", "--local-key-store"]
    }
  }
}
```

更新 checkout 后，重新运行 setup 安装依赖并刷新客户端连接；已有会话的工具目录和进程代码可能不会自动重载。
Python 包版本与原生运行包版本分别维护：更新 Python 包不会自动为原生 exe 加入按需截图能力。
原生升级/补丁构建见[运行时指南](../runtime-patches/README.md#on-demand-screenshots-and-direct-control)。

密钥位于 %LOCALAPPDATA%/iPhoneMirror/automation-key.bin，由当前用户 DPAPI 保护。
端口读取同目录 settings.json（默认 17890）。不要编辑运行中的设置来绕过应用流程，也不要复制密钥到客户端配置。

| 环境变量 | 用途 |
|---|---|
| IPHONEMIRROR_API_KEY | 显式覆盖 API 密钥；不要写进仓库或打印 |
| IPHONEMIRROR_API_URL | 显式覆盖地址；仅接受 `http://127.0.0.1:<port>` 或 `http://localhost:<port>` 形式的本地 origin |
| IPHONEMIRROR_EXE | 覆盖运行包发现，优先于保存的 runtime.json；错误覆盖不会因下载新包而失效 |

start-runtime、doctor 和 probe 脚本把这些显式覆盖转发到 MCP 子进程。
覆盖路径可直接指向完整官方 1.8.5 便携版的 iPhoneMirror.exe；其他无标记构建先用 -DeviceHubRuntime 验证登记。
未设置 exe 覆盖时，MCP 先读 %LOCALAPPDATA%/iPhone-mcp/runtime.json，再查固定默认路径。
Python 安装任务下载到独立目录并更新该配置；不要根据历史报告硬编码下载目录。

## 排错

| 现象/错误 | 检查与处理 |
|---|---|
| RUNTIME_NOT_INSTALLED | bootstrap 准备依赖；MCP 启动也可创建运行包任务，完成后仍需按原模式启动 |
| RUNTIME_PATH_INVALID | 修正或清除 IPHONEMIRROR_EXE，不反复下载 |
| RUNTIME_PROCESS_CONFLICT | 正常退出当前 Windows 会话中的另一份 iPhoneMirror，再启动已选构建 |
| RUNTIME_UPGRADE_REQUIRED | 按需模式需额外补丁；持续模式也需后台管理接口 |
| DRIVER_CLI_UPGRADE_REQUIRED | 升级到含 driverSetupVersion=1 的实际驱动程序，不只改标记 |
| BACKGROUND_START_FAILED | 检查同一用户桌面、本地 WMI、API 端口和应用日志 |
| 无在线设备 | 连接、解锁、信任，完成驱动检查，再准备设备 |
| 多设备 | 使用正确来源的 ID 明确选择 |
| CONTROL_LOCKED / WINDOW_OPEN | 释放租约；按需模式前关闭独立预览 |
| controlReady=false | 检查配对、Developer Mode、DDI 和设备能力，不用截图成功推断反控成功 |
| ocr=false | 安装 Windows OCR 语言包，或先用 snapshot(use_ocr=false)；必要时指定 language |
| 客户端没有新工具/参数 | 刷新 MCP 或打开新会话 |
| 输入被客户端拒绝 | 保留权限策略；仅在用户已授权任务的适当权限下操作，不为诊断降低权限 |

快照紧凑格式、坐标、输入错误与旧客户端迁移见[工具参考](TOOLS.md)。
历史干净虚拟机未通过 USB 截图，详见[首次使用报告](CLEAN_FIRST_USE_VALIDATION.md)；
后续[驱动安装报告](HEADLESS_DRIVER_VALIDATION.md)也只证明驱动阶段通过。
