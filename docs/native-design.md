# 在原厂编辑器建立和修改工程

中文 · [English](native-design.en.md) · [返回首页](../README.md)

适用于 Windows 版 InoTouchPad V1R7C01SPC6（1.7.1.6-5）中文界面、ITS7100E 1024 × 600 浅色项目。工具调用本人安装的原厂编辑器，使用 Qt 设计面板、原厂存盘和编译命令。桥接依赖本地 Frida 和这个版本已验证的界面对象，不承诺其他版本兼容。工程由原厂保管和写入。用户自行完成软件授权和密码验证，不向 MCP 输入授权码或工程密码。

## 两页示例

使用全新工作区。在包根目录执行。先按 [README](../README.md) 安装依赖，用具备 Frida 和 Pillow 的 Python，设置本机安装目录。路径中可含空格。请先保存自己正在编辑的工程。示例只使用服务自己启动的编辑器。

```powershell
$env:HMI_PYTHON = (Resolve-Path .venv/Scripts/python.exe).Path
$env:HMI_INSTALL_DIR = 'C:\Tools\InoTouchPad'
$work = Join-Path $PWD ("var/native-" + [guid]::NewGuid().ToString('N'))
$ipc = Join-Path $work 'ipc'
$check = & $env:HMI_PYTHON -B -X utf8 agent/hmi.py editor check --install-dir $env:HMI_INSTALL_DIR
if ($LASTEXITCODE -ne 0 -or -not ($check | ConvertFrom-Json).ready) { throw $check }
$opened = & $env:HMI_PYTHON -B -X utf8 agent/hmi.py editor start-service --workspace $work --ipc-dir $ipc --install-dir $env:HMI_INSTALL_DIR --timeout 90
if ($LASTEXITCODE -ne 0 -or ($opened | ConvertFrom-Json).state -ne 'ready') { throw $opened }
```

以上只启动专用会话。制作 C6 时转到[三轴追剪](../examples/c6/README.md)，保持工程为空。若要制作不需要 PLC 的计数器，执行下面这一条。可在末尾加 `--lang en` 使用英文标题和按钮，原厂编辑器仍用中文。

```powershell
node examples/native-counter.mjs $work $ipc
```

[客户端](../examples/native-session.mjs) 通过 stdio 连接包内 MCP。[计数器流程](../examples/native-counter.mjs) 依次新建、应用[控件说明](../examples/counter-native.json)、保存、关闭、复制快照、重开、另存、修改、保存、重开、读回与 Win32 编译。成功后会话停在修订版，方便查看和模拟。工作区包含三份工程。

| 目录 | 用途 |
|---|---|
| `snapshot-*/CounterLab/` | 关闭后复制的原件，保持原件哈希 |
| `CounterLab/` | 工作副本，原厂打开和另存可能改写文件元数据 |
| `CounterRev/` | 修改标题和位置的副本，保留其他控件及变量编号 |

需要交付工程时在关闭状态复制完整目录，包含图片、字体和其他资源。原厂打开工程可能改写文件，先保留原件再操作工作副本。修改现成工程须先把副本放在工作区的 `名称/名称.hmiproj`，调用 `open` 后核对活动工程和对象。不处理用户正在操作的编辑器。授权或口令弹窗由用户在原厂界面处理。

现有工程的 `apply` 有更窄的适用范围。当前适配默认中文树节点 `变量组_2`，支持仅含内部变量且没有外部连接的工程，以及符合下文单回环配置的工程。非默认变量组、其他驱动或混合连接需要单独适配。先用 `read` 和原厂界面核对。工程能打开或编译，不能据此判断所有对象都能自动改写。

读回以原厂实际提供的字段为准，包含画布、对象类型与名称、坐标、文字、字体、部分绑定、数值格式和趋势轴范围。检查按钮事件与曲线配置时，适配器会在制作阶段检查设置表。重开后的普通页面快照不包含完整事件表、状态文本表和显隐条件。按场景另外验证按钮、门控、数据失效和趋势显示。

切页后检查当前可见画布的原厂 `ScreenScene.screenId` 和 `objectName`，与工程树中目标画面的编号和名称逐项比对。画布缺失、歧义或目标不匹配时停止。若已执行过一部分操作，先对照原厂页面和工单，再决定如何继续。

## 单个请求

```powershell
node examples/native-session.mjs $work $ipc "C:\specs\read.json"
node examples/native-session.mjs $work $ipc compile CounterRev
```

`hmi_design` 的参数为 `ipc_dir`、`spec` 和可选 `timeout`、`wait_seconds`。JSON 文件只描述一个操作。请求编号表示入队，等待同一个 `request_id` 的最终回执。设计与编译均应核对 `state=succeeded` 和 `result.native_operation=finished`。编译还须核对目标、完成事件、错误数和警告数。

| operation | 其他字段和含义 |
|---|---|
| `new` | `project` 为未使用的名称，`model` 指定 ITS7100E。要求没有打开的工程 |
| `read` | 指定 `project`，可用 `page` 指定页号。可选的 `connection` 会在读取前比对原厂连接与变量表，返回 `local`，不连接软件 PLC。结果含页面名称、画布、控件类型、位置和属性 |
| `apply` | `tags` 为内部变量，`pages` 指定新建或修改的控件。只改当前工作副本，接着显式保存 |
| `save` | 原厂保存。修改后、关闭前执行 |
| `save-as` | `as` 指定未使用的新工程名。原厂另存后后续请求改用新名字 |
| `close` | 关闭当前工程，保留编辑器服务 |
| `connect-local` | 只为本地合成演示从回环 OPC UA 导入符号，要求空连接和空变量组，见下方本机组态 |

读取修订版第一页的 JSON 文件可写成以下内容。

```json
{"operation":"read","project":"CounterRev","page":1}
```

仅修改一个已有文本域，按对象名和类型匹配。

```json
{
  "operation": "apply", "project": "CounterRev",
  "pages": [{"number": 1, "controls": [
    {"name":"CounterTitle","type":"text","update":true,"text":"本班计数","rect":[70,54,470,50]}
  ]}]
}
```

- 工程名使用字母开头的英文、数字、下划线或短横线。控件和变量名使用字母开头的英文、数字、下划线。中文放在 `text`。位置和尺寸用像素 `[x,y,宽,高]`。从 1 开始编号，用 `create:true` 顺序新增页面，创建前先检查导航目标。
- 未标 `update:true` 表示添加。对象重名、类型不符、变量缺失时停止。修改对象不会删除或覆盖原有按钮动作。样式是一组绘制属性，修改时请传完整的颜色和边框组合。
- 数值控件 `number` 用 `tag` 绑定，默认 `mode: "display"` 只读，`mode: "input"` 只允许内部变量。内部变量使用 `Int16`。原生只读显示的 `editMode` 为 2，输入为 1。调用 `read` 复核 `tagId` 与 `editMode`。显示值需另行运行验证。
- `button` 支持 `click`、`press`、`release`。点击计数用 `{"action":"increase","tag":"Counter"}`，导航用 `{"action":"navigate","page":2}`。外部变量仅允许已声明的布尔控制位。不能将入队回执视作 PLC 已接纳。
- `text`、`button`、`number` 支持 `style` 的 `size`、`bold`、`color`、`fill`、`radius` 和 `border`。文本和数值可配 `align`。颜色用 `#RRGGBB`。`rect` 用 `style.fill` 与可选 `style.border`。图片控件 `image` 的 `asset` 仅为文件名，在工作区的 `assets` 下准备静态 SVG 或 PNG。不同内容使用新文件名。可用 `update:true` 替换 `asset`，保留原文件。
- `bit`、`word` 用 `states` 配置按数值升序的 `text`、`color` 和可选的 `size`、`bold`。状态从 0 开始，位状态 2 个，字状态 4 至 16 个。指示灯断线时可能保留旧状态，在线与数据有效性需单独验证。

## 本机软件 PLC 的原生组态

这条路径只支持单个匿名回环 OPC UA 连接和本机 SoftMotion 测试程序。先通过对应程序的只读接口核对身份、版本、符号、单位和允许的写入，再打开全新的工程。在原厂变量浏览器中导入时，测试服务器必须在线。编辑已有连接的工程不执行第二次导入。需要修改页面时，在每个 `apply` 中传入与导入时相同的 `connection`，无需测试服务器保持在线。

`connect-local` 除 `project` 和 `operation` 外，还要在顶层传入下表五个字段。后续把这五项组成的对象作为 `apply.connection`。本地连接与 `apply.tags` 的内部变量分开使用。

| 字段 | 值 |
|---|---|
| `port` | 1024 至 65535，IP 固定为 `127.0.0.1` |
| `program` | 测试程序名 |
| `route` | 数组，依次为 `Root`、`Objects`、`DeviceSet`、`CODESYS SoftMotion Win V3`、`Resources`、`Application`、`Programs`、程序名 |
| `tags` | 名称到 UA 类型的完整映射。支持 Boolean、Int32、UInt32、Double |
| `writable` | 从上述映射选取获准写入的布尔量名，最多四个 |

工具检查原厂驱动表、目标地址和导入的变量组，核对变量名称、类型、符号路径与 100 ms 周期。程序的业务身份和写权限需按外部接口验证，`writable` 是调用者声明。运行模拟器前确认所有连接和实际目标。PC 在线模拟使用 Win32 目标。`simulate` 的虚拟值无法证明已接通软件 PLC。

- `button` 的事件可传单个动作或最多四个动作的数组，每个写入目标在同一事件中只出现一次。单个动作形如 `{"action":"set","tag":"Request"}`，复位用 `reset`。门控字段 `gate: {"tag":"Available"}` 使用一个只读布尔反馈，`invert:true` 表示反向使能。按下和释放使用同一按钮时必须核对两条边沿，避免在释放前禁用按钮。
- 数值可用 `nonzero: "计数变量的英文名"` 在指定整数非零时显示。适合隐藏本轮尚无有效记录的上一刀结果。此条件和 `link` 共用可见性选项，不能同时设置。
- 新建控件可用 `link: "up"` 或 `"down"` 指定正常连接或断开时可见。适配器开启原厂断连标志和三个系统诊断量。数值显示可绑定 `$TCPConnectionStatus`、`$TCPErrorCode`、`$TCPErrorCount`。仅在本机单连接的测试条件下验证过状态 0 为在线。连接正常时仍需检查数据时效和扫描是否推进。
- `trend` 使用原厂实时趋势。设置 `seconds` 为 5 至 60 秒，`left` 和 `right` 分别为两条数轴的 `[下限,上限,步长]` 整数数组。设置 1 至 4 条 `curves`，每条指定 `tag`、`text`、`axis`（left 或 right）、`color` 和可选 `width`（1 至 5）。图例、单位和量程与所选变量核对。
- 可以先用 `create:true` 和空的 `controls` 依次创建导航目标。大量控件可分组应用，每组核对后保存。单次请求最长 300 秒，实际耗时取决于本机状态。已有对象可按名称更新位置、文本、样式和数值设置。事件、曲线和状态表在新建控件时指定。修改样式时原厂须能在画布上选中该对象。

## 等待、恢复与结束

一个请求可能包含多个原厂动作。出现错误或超时，保留请求编号、工程和工单，先查该编号的状态并用 `node server.mjs call editor submit --ipc-dir $ipc --request-action inspect` 查询本次会话的原厂窗口，再按返回的请求编号核对状态。半途出错可能留下部分改动，不能整串重发。

窗口显示“未修改”时也可能弹出保存提示。先核对当前工程与弹窗文字，在原厂界面取消，或对刚核实的弹窗调用 `cancel-modal`。确认编辑器已经空闲、工程及改动符合预期，才用 `clear-unknown`，再显式保存工作副本后关闭。若关闭超时且窗口持续无响应，保留可用备份。原会话退出后用独立会话重开副本、核对对象并重新编译。

操作结束后，在工程已保存且无弹窗时关闭专用会话。

```powershell
& $env:HMI_PYTHON -B agent/hmi.py editor close --ipc-dir $ipc --timeout 60
```
