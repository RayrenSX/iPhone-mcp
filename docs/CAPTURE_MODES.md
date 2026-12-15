# 屏幕采集模式

[文档导航](README.md) · [安装与排错](SETUP.md) · [工具参考](TOOLS.md)

`start_iphonemirror` 通过 `capture_mode` 选择采集方式。两种模式默认都隐藏应用窗口、
准备直接控制；启动和截图本身不向手机发送输入。

| 模式 | 工作方式 | 条件与开销 | 适合场景 |
|---|---|---|---|
| `on_demand` | 不建立持续视频流，观察时通过 USB 控制通道请求单张 PNG | 需要按需截图补丁、USB、Developer Mode 和 DDI；空闲时没有持续视频传输/解码，每次截图有设备往返 | 动作前后确认、低频 OCR |
| `continuous` | 建立持续采集会话并保留最新视频帧 | 兼容发布运行包；观察间隙仍有视频传输/解码和帧缓存工作 | 高频观察、动画变化检测、可见预览 |

上述性能差异来自工作方式，尚未量化 CPU、内存、耗电或截图延迟。单次截图/OCR 仍可能错过
两次观察之间的短暂画面；持续采集也不等于模型持续分析视频。

## 运行包与默认值

| 入口或运行包 | 模式/能力 |
|---|---|
| `start_iphonemirror` | 默认 `capture_mode="on_demand"`、`enable_control=true` |
| `scripts/start-runtime.py` | 默认 `--mode on_demand`；发布包需要显式 `--mode continuous` |
| `scripts/bootstrap.ps1`、`scripts/setup.ps1` | 默认 `-CaptureMode continuous`，仅用于本次准备，不改写 MCP 默认值 |
| 发布 `runtime-v0.2.1` | 包含后台管理、系统动作、无界面驱动入口；不包含按需截图补丁 |
| `runtime-v0.2.1` + 按需补丁 | 支持两种模式；应用状态报告 `onDemandCaptureVersion=1` |
| 官方 Mirract 1.8.5 | 使用 `continuous`，支持 Device Hub、原生 OCR、截图几何版本头。通过 `bootstrap.ps1 -Mirract` 安装或[登记已有构建](SETUP.md#接入带-device-hub-的运行包) |
| 原始 `runtime-v0.2.0` | 有后台管理，缺少后续快捷动作、无界面驱动和按需补丁，不用于新安装 |

构建补丁见[运行时指南](../runtime-patches/README.md#on-demand-screenshots-and-direct-control)。
未打补丁时请求 `on_demand` 会返回 `RUNTIME_UPGRADE_REQUIRED`，不会静默改成持续采集。
`continuous` 仍要求具有后台管理能力的运行包，不能让更早的上游应用获得缺失的 API。

## 选择与切换

优先遵循用户选择。没有偏好时，运行包支持按需截图时可为偶尔观察选择 `on_demand`；频繁观察、跟踪动画或预览选择
`continuous`。若运行包缺少所选能力，说明缺失项并准备兼容运行包，不擅自切换模式。

调用示例（多设备时额外提供从 `list_devices` 得到的 `device_id`）：

```json
{"capture_mode":"on_demand","enable_control":true}
```

```json
{"capture_mode":"continuous","enable_control":true}
```

切换时先释放控制租约；切到 `on_demand` 前还要关闭目标设备的独立预览。然后调用启动工具，
检查外层 `capture_mode`、`devicePrepared`、内层 `device` 的准备结果，再取新快照。
按需模式预期 `status.capturing=false` 且 `status.capabilities.screenshot=true`；
持续模式预期 `status.capturing=true`。仅有状态字段不能代替成功截图。

`enable_control=false` 允许仅按观察能力判断准备成功，不会关闭已有控制通道，也不会免除输入租约。
持续采集的纯观察可不准备反控；按需截图复用 USB 控制通道，即使只观察也需要 Developer Mode/DDI。
DDI 是匹配设备系统版本的 Developer Disk Image，首次准备可能需要下载。

只有用户要求可见预览时才调用 `open_independent_window(device_id)`；先释放租约，
该调用会切换到持续采集。关闭预览后不会自动恢复按需模式，需要再次显式启动 `on_demand`。
应用和独立窗口可在 MCP 连接关闭后继续存在。

当前按需截图仅支持 USB；无线观察使用运行时支持的持续采集连接，其可用性和输入能力需要单独验证。
两种模式的输入都要求用户任务授权、控制租约、当前几何和操作后截图验证。
