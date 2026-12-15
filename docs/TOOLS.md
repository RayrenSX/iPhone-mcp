# MCP 工具参考

[文档导航](README.md) · [安装与排错](SETUP.md) · [采集模式](CAPTURE_MODES.md)

当前服务提供 58 个工具。以下参数省略内部注入的 ctx；未标默认值的业务参数为必填。
客户端实际发现的 inputSchema 是类型、枚举和约束的最终依据。
工具名及参数使用 snake_case，原生 API 状态和返回元数据可能使用 camelCase。

## 应用、环境和设备

| 工具 | 参数与行为 |
|---|---|
| start_iphonemirror | device_id=null、enable_control=true、capture_mode="on_demand"；启动隐藏应用/API并准备设备；模式也可为 continuous |
| get_app_status | 无参数；返回 API、后台管理能力、主窗口和独立窗口状态 |
| open_independent_window | device_id；释放租约后打开目标设备预览，切换为持续采集，不发送手机输入 |
| prepare_iphone_environment | install_drivers=true、device_id=null、proxy=null；返回后台安装任务，健康驱动保留 |
| get_setup_status | job_id、after_revision=null、timeout=0；timeout 为 0–30 秒，有版本参数时可等待变化 |
| list_devices | 无参数；返回设备来源、opaque ID、连接、能力和几何 |
| get_device_details | device_id；查询单个来源的元数据、连接和能力，无需管理桥。连接可为 usb、network 或 airplay |
| get_device_status | device_id；返回当前设备状态 |

启动的 device_id 来自 list_devices；唯一在线设备可自动选择，多设备必须指定。
prepare_iphone_environment 的 device_id 则来自安装任务 setup.devices，格式为 setup:…，不能混用。
安装任务的 jobId、revision 分别传给 job_id、after_revision；完成/失败/人工动作状态立即返回。
缺少运行包时启动工具返回 devicePrepared=false、actionRequired="wait_for_setup" 和 setup；
保持连接轮询同一任务，完成后带原设备/模式再次启动。该任务只下载运行包，驱动另行准备。

成功准备的启动结果包含外层 device_id、capture_mode、devicePrepared、app 和 device。
内层原生准备结果可包含 captureMode、screenshotAvailable、controlAvailable、actionRequired。
持续采集会检查目标设备是否已收到首帧，并在 `device.screenshotAvailable` 中报告结果。
USB 持续采集收到首帧后再准备反控，以避开 USB 接口切换。
读实际返回的动作和缺失项，随后通过 `snapshot` 验证画面。
发布运行包需要显式 continuous；按需补丁、模式切换和 enable_control=false 的区别见[采集模式](CAPTURE_MODES.md)。

## 截图和快照

| 工具 | 参数与返回 |
|---|---|
| screenshot | device_id；返回未缩放的原始 PNG MCP 图片块，无需租约 |
| snapshot | device_id；下表为观察选项，返回文字元数据和可选 PNG 图片块，无需租约 |
| find_screen_text | device_id、text、timeout=0（0–30 秒）、interval=0.5（0.25–5 秒）。通过 Mirract 原生 OCR 查找唯一短语，无需租约 |

`find_screen_text` 需要 `screen.capture`，命中后用 `device.read` 核对几何。短语非空，不含控制字符，
限 100 个 UTF-16 代码单元。默认只查询一帧，超时参数大于零时可等待，不自动重试 API 错误。
未找到或匹配不唯一均返回 `matched=false`。返回 `polls` 和 `geometryVersion`，唯一命中还返回
`coordinateSpace="capturePixels"` 及原始像素 `x`、`y`。不回传整屏文字或图片，不发送输入。
原生 OCR 按子串匹配，操作前用新快照核实完整文字和上下文。旧运行包可使用 `wait_for` 的本地 OCR。

| snapshot 选项 | 默认值与约束 |
|---|---|
| use_ocr | true；false 时仍返回状态、几何和图像 |
| language | null；使用 Windows 用户语言配置，可指定已安装的 OCR 语言，如 zh-Hans-CN |
| annotate | true；在图中标注 OCR 框和 ID |
| region | null；原始像素 [left, top, right, bottom]，四个整数，必须完全在帧内且宽高为正 |
| max_width | 720；0–4096，0 保留原始宽度，不放大小图 |
| grid | 0；0–20，0 不画网格 |
| compact | true；OCR 每行只保留 id/text/bounds，坐标保留 1 位小数 |
| include_image | true；false 不编码或传回图像，适用于只读文字提取 |

快照文字元数据包含 snapshotId、deviceId、status、imageTransform 和 ocr。
status 是截图后校验过的状态，日常观察可复用其能力和几何。首次快照查询截图前后状态。
检测到 Mirract 的 `X-Screenshot-Geometry-Version` 后，后续快照仅查询截图后状态并核对版本和 PNG 尺寸。
旧运行包继续查询前后状态。版本头意外消失时拒绝该帧，下次恢复双重查询。
compact=false 恢复 ocr.text、center/source、坐标公式等完整字段；服务端一直保留原始精度。
紧凑格式的全文可按 ocr.elements 中逐行 text 拼接。

OCR 在完整原图上执行。region 只返回与区域有面积交集的文字行，保留原始 ID 和原生 bounds，
不把边界裁断的文字行重新识别或截断文字，因此某行可能包含区域外的字。
完整格式在裁剪时的 ocr.text 也只拼接保留行。OCR 不是 iOS 可访问性树，不能证明按钮可点或字段已聚焦。

快照 ID 属于当前 MCP 服务进程和设备，最长有效 30 秒，同设备的新快照会替换旧 ID；
include_image=false 和匹配等待返回的快照也会替换。
裁剪时未返回的文字框 ID 不能用于 click_element。最多保留 16 台设备的观察记录，超出时旧记录可能被淘汰。

图片通过 MCP content 的 image 块返回；snapshot 和 wait_for 的快照结果不在
structuredContent.result 中复制 Base64。依赖旧结构的客户端需从 content 读取文字和图片块，
不能把 Base64 当普通文本喂给模型。原始 screenshot 没有 OCR 元数据。

## 坐标和控制租约

所有触控坐标为原始截图像素，左上角为原点，范围为 0 ≤ x < width、0 ≤ y < height。
显示图缩放/裁剪后，按 imageTransform 转换：

```text
nativeX = offsetX + imageX * scaleX
nativeY = offsetY + imageY * scaleY
```

scaleX 与 scaleY 分别使用，避免图像尺寸取整导致误差。
geometry_version 使用当前 status.geometry.version，不能用旧报告中的尺寸或坐标。
几何不变不表示页面内容不变；输入前后都要观察实际画面。

| 工具 | 参数与行为 |
|---|---|
| acquire_control | device_id、duration_seconds=30（5–300 整数）；获取/续租独占控制，返回 expiresAt，不返回令牌 |
| release_control | device_id；释放本服务的租约，取消持有触点或进行中的手势 |

输入需有用户任务授权并检查对应 capability/API scope。
租约过期或被撤销后，先释放旧会话再重新获取；等待不会续租。
正常关闭 MCP 会尝试释放，强制终止依赖应用 TTL 回收；应用可由用户收回控制。
输入操作应以 finally 释放租约。切换模式和开预览之前同样需要释放。

## 触控与便捷操作

除 touch_up 和 click_element 外，下表工具均需 geometry_version；全部需要 device_id 和控制租约。
坐标须为非负有限数；duration 为 0.05–10 秒。

| 工具 | 其余参数与行为 |
|---|---|
| tap | x、y；点击一次 |
| long_press | x、y、duration；指定时长按住 |
| swipe | x1、y1、x2、y2、duration；起终点不同的滑动 |
| touch_path | points、duration；2–256 个 {x,y} 点，均匀分配路径时间 |
| touch_down | x、y；返回 touchId，触点最多保留 10 秒 |
| touch_up | touch_id；使用上次返回的 touchId 结束触摸 |
| click_element | snapshot_id、element_id；点击当前 OCR 行的原生中心，自动重截图并复核几何和文字位置 |
| scroll | direction、distance=400、x=null、y=null、duration=0.5；direction 为 up/down/left/right，distance > 0，默认从帧中心开始 |
| drag | x1、y1、x2、y2、duration=0.8；连续触摸轨迹 |
| type_at | x、y、text；点击后粘贴，不清空字段、不提交 |

scroll 的方向表示内容滚动方向，down 时手指向上、right 时手指向左；
distance 是原始像素，不是 wheel 次数。端点越界直接拒绝，不自动裁切。
drag 不保证原生 iOS 拖放会话，也没有鼠标 hover。
click_element 只接受当前快照返回的 ID，过期、文字移动或几何变化会拒绝操作，不能猜测 ID。
type_at 的点击可能已发送而粘贴失败，此时返回 TYPE_AT_PARTIAL；不要自动重做组合操作。

## 键盘、手机动作和剪贴板

全部需要 device_id。除 read_clipboard 外均需控制租约。

| 工具 | 其余参数与权限 |
|---|---|
| press_key | key；keyboard.input；支持 A–Z、0–9、ENTER、ESCAPE、TAB、SPACE、BACKSPACE、DELETE、INSERT、方向键 LEFT/RIGHT/UP/DOWN、HOME、END、PAGEUP/PAGEDOWN、SHIFT、CTRL、ALT、F3–F12 |
| press_shortcut | shortcut；keyboard.input，且动作在 status.capabilities.shortcuts 中 |
| type_text | text；keyboard.input 和 clipboard.write，通过手机剪贴板粘贴 |
| read_clipboard | 无其余参数；clipboard.read，读取手机纯文本，无需租约 |
| write_clipboard | text；clipboard.write，仅替换手机剪贴板，不粘贴 |

文字写入上限为 UTF-8 64 KiB。press_key 不接受任意 modifier chord；
HOME 是键盘 Home，手机主屏幕使用 press_shortcut 的 home。
系统动作枚举为 home、app_switcher、control_center、notification_center、dock、siri、
volume_up、volume_down、lock_screen。它们走指定设备的原生路由，不修改 Windows 热键设置或依赖窗口焦点。
支持 `capabilities.shortcuts` 的运行包使用 `press_shortcut`。Mirract 1.8.5 未公开该快捷动作接口，可通过 `press_device_button`
执行主屏幕、应用切换器、锁屏和音量键。锁屏可能中断截图。
动作支持不等于 UI 效果已实测，详见[系统动作验证](SHORTCUT_VALIDATION.md)。

文本输入可能触发 iOS“允许粘贴”；处理前不要更改剪贴板或继续发送按键。
type_text/type_at 不会自动恢复手机剪贴板；需要恢复时必须按当前用户任务处理，避免覆盖后来复制的内容。
读到的剪贴板、OCR、截图将交给使用的 AI 客户端。

## Device Hub

新版运行时通过 `list_device_hub_actions` 返回公共动作目录、`readOnly` 和超时。实际执行还需要目标设备
成功准备 CoreDevice 管理桥。先用 `get_device_hub_capabilities(device_id)` 验证该设备，
也可用 `get_device_tunnel(device_id)` 查询当前隧道。旧运行包缺少端点时返回 `RUNTIME_UPGRADE_REQUIRED`。

其余工具均需 `device_id`。设备读取需要 `device.read`。标记为「租约」的工具需要 `device.control`
和当前 MCP 会话已获取的租约。执行期间使用原租约续期。超时、断线或续期失败后先查实际结果。

| 工具 | 其余参数与行为 |
|---|---|
| `get_device_info` | 设备、电池与存储读数。结果可能含设备标识 |
| `list_apps` | `include_hidden=false`、`include_internal=false`、`include_clips=false`。读取应用名、Bundle ID 和版本 |
| `get_app_icon` | `bundle_id`。返回原生 PNG 图片块 |
| `launch_app` | `bundle_id`。启动应用，保留现有进程。租约 |
| `restart_app_with_metal_hud` | `bundle_id`。重启指定应用并请求显示 Metal HUD。用新截图确认 HUD。租约 |
| `list_processes` | 读取 CoreDevice 报告的当前进程 |
| `terminate_app` | `pid` 来自当前进程列表，`signal=15`（SIGTERM）或 `9`（SIGKILL）。租约 |
| `install_app` | `file_path` 指向电脑上的已签名 IPA，最大 512 MiB。租约 |
| `uninstall_app` | `bundle_id`。可能移除应用数据。租约 |
| `list_profiles` | `kind="all"`，也可指定 `provisioning` 或 `configuration`。检查每类错误 |
| `install_profile` | `file_path` 指向电脑上的 `.mobileprovision` 或 `.mobileconfig`，最大 8 MiB。iOS 可能要求确认。租约 |
| `remove_profile` | `kind` 为 `provisioning` 或 `configuration`、`profile_id` 来自列表。租约 |
| `list_device_directory` | `path=""`、`root="media"`、`bundle_id=null`、`offset=0`、`limit=100`（1–500）。用 `nextOffset` 分页 |
| `read_device_file` | `path`、`root="media"`、`bundle_id=null`、`offset=0`、`length=16384`（最大 192 KiB）。返回 Base64 数据块和文件元数据 |
| `start_device_logs` | 返回 `streamId` 和 `cursor`。在 60 秒内轮询 |
| `poll_device_logs` | `stream_id`、`cursor=0`、`limit=50`（1–500）。继续传回新 `cursor`，检查 `dropped` 和 `running` |
| `stop_device_logs` | `stream_id`。读取完毕后关闭订阅 |
| `get_device_settings_capabilities` | 读取设置、可写键和模拟定位支持情况 |
| `list_device_settings` | 读取可查询设置。检查每项 `available` 和 `error` |
| `get_device_setting` | `key`。读取单项设置 |
| `set_device_setting` | `key`、`value`。按设置键传布尔值、`light`/`dark`、0–1 的 Liquid Glass 不透明度，或运行时列出的文字大小。租约 |
| `set_simulated_location` | `latitude`（−90 至 90）、`longitude`（−180 至 180）。开发测试用。租约 |
| `clear_simulated_location` | 取消模拟位置。租约 |
| `request_device_power_action` | `action` 为 `restart`、`shutdown` 或 `sleep`。设备可能断开。租约 |
| `press_device_button` | `button` 为 `home`、`app_switcher`、`lock`、`volume_up` 或 `volume_down`。租约 |

设备文件的 `root` 为 `media`（媒体）、`crashes`（崩溃报告）或 `documents`（应用开放的共享 Documents）。
使用 `documents` 时传该应用的 `bundle_id`。`path` 相对所选根目录，使用 `/` 分隔。
`read_device_file` 的文本内容块含 `data`、`offset`、`size`、`modified` 和 `eof`。
文件写入、删除和资源管理器映射由 iPhoneMirror 桌面端提供。
安装用绝对本机路径读取包文件，并向原生安装端点流式发送字节。API 会返回安装结果或待确认状态。
日志和读取到的文件数据会传给当前 MCP 客户端。

## 等待

| 工具 | 参数 |
|---|---|
| wait | duration：0–30 秒，不续租 |
| wait_for | device_id、condition；text=null、language=null、timeout=10（0–30）、interval=0.5（0.25–5）、return_snapshot=false、max_width=720（0–4096）、region=null |

condition 支持 text_exists、text_absent、screen_changed、online、capturing、control_available。
文字条件必须提供非空 text，按全屏 OCR 的不区分大小写子串匹配。
screen_changed 与本次调用第一帧比较：尺寸改变或灰度平均绝对差 > 3 时匹配；
时钟、动画也可能触发，不代表特定业务动作完成。按需模式 capturing=false 是预期状态，
不能用等待 capturing=true 判断按需截图就绪。

默认返回 matched、condition、polls。return_snapshot=true 时，匹配成功返回同一匹配帧的紧凑快照，
元数据增加上述匹配字段；文字等待复用 OCR，其他条件省略 OCR。
状态条件在截图后复核新状态。max_width/region 只控制返回视图，文字匹配始终检查全屏。
超时返回 matched=false，不附图片或新快照 ID。API 错误直接传播，不自动重试。
匹配并不保证动画已停止；timeout 是轮询期限，正在执行的 API/OCR 仍可能使总耗时更长。

## 错误与操作验证

dispatched 仅证明传输已发送。每次输入后读取新截图确认目标效果；
API_TIMEOUT 或断线意味着输入可能已经发生，禁止自动重试。
GEOMETRY_CHANGED 时重新观察、释放旧租约并重新获取，不能猜坐标继续操作。
STALE_SNAPSHOT / STALE_ELEMENT 时重新取快照、检查画面与新 ID。
安装失败或结果未知则检查实际结果，不能通过循环安装“修复”。
环境、运行包和客户端权限排错见[安装指南](SETUP.md#排错)。
