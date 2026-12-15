# iPhone-mcp

让 AI 通过 MCP 观察和控制真实 iPhone/iPad。本项目是独立的 Python stdio MCP 服务，
复用 **Mirract（原 iPhoneMirror）Windows 应用**的本地 Automation API 和设备连接。

v0.3.0 提供 **58 个工具**，支持截图、OCR、触控、键盘、剪贴板和系统动作，以及应用、进程、描述文件、设备文件读取、日志和设置。
已有 Windows + USB iPhone 的真实截图和输入验证；各能力的实测范围见
[验证记录](docs/README.md#验证记录)。API 返回 `dispatched` 只表示已发送，操作效果需要新截图确认。

## 快速安装

要求 Windows 10/11 **x64**、Python 3.11+（推荐 3.13）、USB 数据线和已解锁的 iPhone/iPad。
Python 缺失时 bootstrap 会尝试通过 winget 安装。默认接入 Codex 需要本机已有 Codex CLI；
其他 MCP 客户端使用 `-SkipCodex`。

```powershell
git clone https://github.com/RayrenSX/iPhone-mcp.git
cd iPhone-mcp
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/bootstrap.ps1 -Mirract
```

上面的 `-Mirract` 选择 [Mirract 1.8.5 官方便携版](https://github.com/RayrenSX/iPhoneMirror/releases/tag/v1.8.5)，
支持 Device Hub 和原生文字定位。省略该开关会沿用原有的 `runtime-v0.2.1` 安装流程。
已安装 Mirract 的用户可[直接登记现有运行包](docs/SETUP.md#接入带-device-hub-的运行包)。

脚本准备 Python 环境、下载并校验所需运行包、安装本项目、注册 MCP、执行无驱动管理器界面的
驱动检查/安装，并启动隐藏应用进行真实截图与 OCR 诊断。健康驱动会跳过。
USB 连接、信任、解锁、Developer Mode 重启和 Windows UAC 仍可能需要人工完成；
按返回的 `actionRequired` 处理。密钥保留在当前 Windows 用户的 DPAPI 存储中。

**采集模式需要显式区分：**安装脚本默认 `continuous`，兼容 Mirract 1.8.5 和 `runtime-v0.2.1`；
MCP 的 `start_iphonemirror` 和 `scripts/start-runtime.py` 默认 `on_demand`，需要额外构建
[按需截图补丁运行包](runtime-patches/README.md#on-demand-screenshots-and-direct-control)。
安装时选择的模式不会写成 MCP 的永久默认值。使用发布包时，后续启动也应显式传
`capture_mode="continuous"`；缺少补丁不会自动降级。详见[模式对照](docs/CAPTURE_MODES.md)。

让 AI 安装时，可以提供以下指令：

> 安装 https://github.com/RayrenSX/iPhone-mcp 。先读取 AGENTS.md、README.md 和
> docs/SETUP.md，再检测依赖、执行配置并接入 MCP。先完成所有电脑端步骤；需要连接、信任、
> 解锁或 UAC 时说明具体动作。用 bootstrap.ps1 -Mirract 安装并显式选择 continuous，若我指定 on_demand
> 则准备对应补丁。最后通过实际客户端调用工具验证截图，并说明验证范围。

已有兼容应用可运行 `scripts/setup.ps1 -EnableAutomationApi`。该入口安装 Python 包和配置客户端，
不代替 bootstrap 的运行包下载与驱动准备。完整参数、多设备选择、升级及排错见
[安装与排错](docs/SETUP.md)。

### Mirract 1.8.5 能力

- `list_device_hub_actions` 查看 25 个公开动作，`get_device_hub_capabilities` 检查目标设备的管理桥。
  应用和描述文件安装使用单独的流式上传接口。写操作需要明确授权和控制租约。
- `find_screen_text(device_id, text, timeout=5)` 等待画面中唯一匹配的文字，只返回命中结果、
  原图像素坐标等元数据。需要看清上下文时用 `snapshot`。这两个工具都不会点击屏幕。
- Mirract 通过 `press_device_button` 提供主屏幕、应用切换器、锁屏和音量键。
  九项 `press_shortcut` 依赖旧运行包的扩展接口。桌面工作流、文件写入等功能受上游公开 API 范围限制。

## 接入与验收

自动配置生成不含凭据的 `artifacts/mcp-config.json`，其他 MCP 客户端可导入。
手动注册前，先在当前 checkout 创建 `.venv` 并安装包：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e .
codex mcp add iphone-mcp -- C:/path/to/iPhone-mcp/.venv/Scripts/python.exe -m iphonemirror_mcp --local-key-store
codex mcp get iphone-mcp
```

将示例绝对路径替换为当前 checkout 的真实路径。`--local-key-store` 读取当前用户的 API 密钥和端口，
不向客户端配置复制密钥。默认 API 地址为 `http://127.0.0.1:17890`。

刷新 MCP 连接或打开新会话，在客户端实际调用：

1. `start_iphonemirror(capture_mode="continuous")`，或为补丁运行包选择 `on_demand`。
2. `list_devices`，选择目标设备；多台在线时带 `device_id` 再次启动。
3. `get_device_status`，检查能力与几何信息。
4. `snapshot`，确认真实画面；OCR 不可用时先用 `use_ocr=false` 排查。

`scripts/doctor.py` 通过独立 stdio MCP 会话做只读诊断。退出码 0 表示至少一台设备成功返回截图，
不保证所有设备、OCR 或输入均可用；分别检查 `devices`、`controlReady` 和每台设备的 `ocr`。
stdio 诊断通过与当前 AI 客户端工具调用通过，应分别报告。

## 日常使用

常规流程是 `start_iphonemirror` → `snapshot` → 检查画面和能力 → `acquire_control`
→ 执行一次已获用户授权的输入 → 新截图验证 → 在 `finally` 中 `release_control`。
快照包含新鲜状态、能力和几何，日常观察无需重复查询状态；安装验收仍执行上面的独立检查。
多设备从 `list_devices` 选择。仅在用户需要可见预览时释放租约并调用 `open_independent_window`。

| 类别 | 工具 |
|---|---|
| 应用与窗口 | `start_iphonemirror`, `get_app_status`, `open_independent_window` |
| 环境安装 | `prepare_iphone_environment`, `get_setup_status` |
| 设备 | `list_devices`, `get_device_details`, `get_device_status` |
| 图像与文字观察 | `screenshot`, `snapshot`, `find_screen_text` |
| 控制租约 | `acquire_control`, `release_control` |
| 触控 | `tap`, `long_press`, `swipe`, `touch_path`, `touch_down`, `touch_up` |
| 便捷操作 | `click_element`, `scroll`, `drag`, `type_at` |
| 输入与剪贴板 | `press_key`, `press_shortcut`, `type_text`, `read_clipboard`, `write_clipboard` |
| 等待 | `wait`, `wait_for` |
| Device Hub | [能力发现、应用和进程、描述文件、文件读取、日志、设置、定位与电源](docs/TOOLS.md#device-hub) |

- 坐标使用**原始截图像素**，左上角为原点；缩放/裁剪图按 `imageTransform` 换算。
  触控携带当前 `status.geometry.version`，页面变化后重新观察。
- 快照默认最大宽度 720px、紧凑 OCR；`max_width=0` 保留原始宽度，`compact=false` 返回完整字段。
  OCR 文字框不是可访问性树，快照 ID 最长有效 30 秒，同设备的新快照会替换旧 ID。
- 输入前获取 5–300 秒的控制租约（默认 30 秒）。超时或断线后效果可能未知，不能自动重试输入。
- 文本通过手机剪贴板粘贴，可能出现 iOS“允许粘贴”；处理完成前不要追加按键或更改剪贴板。
  截图、OCR 和读取的剪贴板内容会提供给所用 AI 客户端。

所有参数、返回格式、等待条件、系统动作和客户端迁移说明见[工具参考](docs/TOOLS.md)。
Device Hub 的进程与文件范围取决于 CoreDevice 和 iOS 公开给当前连接的服务。完整支持范围见[工具参考](docs/TOOLS.md#device-hub)。
USB iPhone 的实测不代表无线/BLE、iPad 或多设备输入全部通过。

## 文档与开发

- [文档导航与验证范围](docs/README.md)
- [安装与排错](docs/SETUP.md)
- [采集模式](docs/CAPTURE_MODES.md)
- [MCP 工具参考](docs/TOOLS.md)
- [开发与验证](docs/DEVELOPMENT.md)
- [原生运行时源码与补丁](runtime-patches/README.md)
- [AI 代理执行约定](AGENTS.md)

代码变更至少运行：

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -v
.venv/Scripts/python.exe -m pip check
```

本项目使用 [GPL-3.0-only](LICENSE)。原生运行包及对应源码入口见
[runtime-v0.2.1 Release](https://github.com/RayrenSX/iPhone-mcp/releases/tag/runtime-v0.2.1)。
