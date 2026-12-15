# iPhone-mcp v0.3.0 与 Mirract 验证

2026-12-15，Windows x64，Python 3.13。安装步骤见[安装指南](SETUP.md)。

## 版本与接口

以 [Mirract 1.8.5](https://github.com/RayrenSX/iPhoneMirror/releases/tag/v1.8.5) 稳定版为安装目标。
核对了 [公开路由](https://github.com/RayrenSX/iPhoneMirror/tree/v1.8.5/src/App/Automation) 和
[Device Hub 动作表](https://github.com/RayrenSX/iPhoneMirror/blob/v1.8.5/tools/device_hub_contract.json)。
截至 [1.8.6-pre1 源码](https://github.com/RayrenSX/iPhoneMirror/commit/93bca4e6be5fb328762bb71ec58495fcd7e4e626)，
这些路由和动作表与稳定版一致。预览版新增的边框按钮和每设备输入偏好没有独立的公开 API。

| 检查 | 结果 |
|---|---|
| 官方完整便携 ZIP | 使用与 GitHub Release SHA-256 一致的本地 ZIP，验证解压、程序摘要和缓存复用。未重测全新机器联网安装 |
| 官方驱动 | 通过私有管道执行 diagnose，成功枚举 3 个 USB 设备。未执行安装、修复或 UAC |
| 本地自动化 | 100 项测试通过，pip check、PowerShell 校验和原生快捷动作隔离测试通过 |
| MCP 协议与模拟 API | 逐项验证 25 个公开 Hub 动作的路由、租约要求，以及 IPA 和描述文件上传。覆盖 OCR 命中、几何变化、旧运行包和租约续期 |
| 真实 API | 运行中的 Mirract 集成构建返回的 25 个公开动作、读写策略和超时与上游一致。设备详情、管理桥能力和原生 OCR 查询成功，未单独确认真机文字命中坐标 |
| Codex 已连接客户端 | 后台状态、多设备选择、设备状态、快照和 Hub 能力查询通过。已有控制租约，未重新准备设备或接管控制。该客户端未刷新新增工具 |
| 新版独立 stdio | 枚举 58 个工具。Mirract 持续采集及随后运行的按需补丁环境中，doctor 均在 3 个来源中的 1 个取得 1125×2436 截图和中文 OCR，报告 controlReady=true。其余两个来源未取得画面 |

本轮没有向真机发送输入，也没有安装应用、改动设置或执行电源操作。未验证无线、BLE、iPad 或多设备并发输入。
控制能力和模拟派发结果不能证明手机界面已发生变化。
