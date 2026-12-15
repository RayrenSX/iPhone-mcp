# 开发与验证

[文档导航](README.md) · [AI 代理约定](../AGENTS.md) · [运行时源码与补丁](../runtime-patches/README.md)

## 结构与环境

本仓库是 Python stdio MCP 适配器；iPhoneMirror 原生应用通过单独运行包提供设备传输、
API 权限和租约仲裁。Python 包更新不等于原生 exe 升级。
使用当前 checkout 和 Windows 10/11 x64、Python 3.11+；OCR/DPAPI 需要 Windows。

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e .
.venv/Scripts/python.exe -m pip check
```

| 路径 | 职责 |
|---|---|
| src/iphonemirror_mcp/server.py | 工具注册、参数与组合操作 |
| src/iphonemirror_mcp/client.py | 本地 HTTP、凭据头、租约及无输入重试 |
| src/iphonemirror_mcp/hub.py | Device Hub 工具参数、公开 API 映射和租约使用 |
| src/iphonemirror_mcp/runtime.py | 延迟连接、隐藏启动、模式准备 |
| src/iphonemirror_mcp/setup.py | 运行包校验下载、驱动任务与版本等待 |
| src/iphonemirror_mcp/credentials.py | 当前用户 DPAPI 与显式环境覆盖 |
| src/iphonemirror_mcp/vision.py | 几何检查、OCR、裁剪和坐标映射 |
| src/iphonemirror_mcp/schema.py | 精简显示用 schema title，保留验证语义 |
| scripts/ | 安装、诊断、原生构建与显式真机探测 |
| runtime-patches/ | 针对固定原生源码版本的补丁和桥接构建资源 |
| tests/ | Python、PowerShell 和隔离原生快捷动作验证 |

stdout 仅用于 MCP 协议，调试输出使用适当日志通道。凭据和控制令牌留在服务进程，
不得回显到工具结果、客户端配置或日志。输入超时后不自动重试。

## 自动检查

代码变更运行全部 Python 测试和依赖检查：

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -v
.venv/Scripts/python.exe -m pip check
powershell -NoProfile -ExecutionPolicy Bypass -File tests/test_runtime.ps1
git diff --check
```

需要验证分发包时，在开发环境安装 build 后执行：

```powershell
.venv/Scripts/python.exe -m pip install build
.venv/Scripts/python.exe -m build
```

[Windows CI](../.github/workflows/tests.yml) 覆盖 Python 3.11/3.13、依赖检查、单元测试、
wheel/sdist 构建、运行包校验处理及 PowerShell 语法。测试通过不证明真实手机输入效果。

修改快捷动作补丁还需 .NET 10 与完整原生应用构建：

```powershell
dotnet run --project tests/native-shortcuts/ShortcutTests.csproj -c Release
```

此隔离程序验证映射、释放、取消和会话切换；不替代完整原生契约或手机 UI 验证。
按需运行包构建脚本会执行对应原生 API 测试，准备条件见[构建指南](../runtime-patches/README.md#on-demand-screenshots-and-direct-control)。

## 真机验证

安装/观察验证不发送手机输入：

```powershell
.venv/Scripts/python.exe scripts/start-runtime.py --mode continuous
.venv/Scripts/python.exe scripts/doctor.py
.venv/Scripts/python.exe scripts/probe.py --device 0 --output artifacts/probe
```

补丁运行包可显式选择 --mode on_demand。probe 默认只读快照，但保存完整 OCR、设备状态和截图，
其输出不像 doctor 一样只给脱敏摘要。--device 是 list_devices 返回顺序的索引，执行前核对目标。

输入测试需要用户授权的明确任务。先看当前画面与原生几何，获取租约，执行一次，
新快照确认效果，在 finally 中释放。不要因为持有权限就向无关应用输入或提交内容。
scripts/plans/*.json 是历史 1082×2340 设备计划，分别依赖触摸测试页或 Safari 地址编辑状态，
不能直接套用到其他手机、尺寸或页面。scripts/text_probe.py 会粘贴、退格并改写手机剪贴板，
同样不是观察诊断；其 DPAPI 备份和条件恢复不保证覆盖每次中断场景。
未知超时、断线或粘贴许可待处理时停止后续输入，先观察实际状态。

验收记录分别说明：所用版本/补丁、连接方式、stdio 与实际客户端调用、截图/OCR、
控制能力、租约、已发送动作和新截图证明的效果。没有新截图或人工确认的效果不能写“通过”。
真实设备旋转、无线/BLE、iPad 或多设备控制需要单独证据。

## 文档维护

README 保留入口，SETUP 负责安装与排错，TOOLS 负责接口语义，CAPTURE_MODES 负责模式与兼容关系。
更新默认值、工具数、模式或安装行为时，同时核对这些文档与 AGENTS.md。
历史报告保留当时的日期、数量和失败结果；新的能力在报告开头补充适用范围并链接当前指南，
不要用新测试数覆盖旧证据。字符/图片体积不能直接换算为模型 token 或费用。

不提交 artifacts、截图、剪贴板、设备身份、.venv、个人设置或 API 凭据。
公开说明使用脱敏结果；对应源码、许可证和运行包分发约定见[原生源码指南](../runtime-patches/README.md)。
