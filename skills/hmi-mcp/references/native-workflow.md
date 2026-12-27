# InoTouchPad 原生制作接口

使用已配置的 InoTouchPad MCP。独立安装时，先从客户端配置或用户指定路径定位含 `server.mjs` 的包根目录，并参考该目录的 README。以下命令都从包根目录执行。

## 调用与配置

通过 stdio 启动 `node server.mjs`。结构化入口有 `hmi_environment`、`hmi_session_start`、`hmi_request`、`hmi_session_close`、`hmi_project_build`、`hmi_design`、`hmi_compile`。其他操作用 `hmi_cli({argv:[...]})`。

结构化工具返回原生结果及 `structuredContent`；`hmi_cli` 保持 `{exitCode,stdout,stderr}`，其提交票据内含 `request_id`。用 `hmi_request({action:"wait",ipc_dir,request_id,timeout:30})` 取最终结果；超时沿原 ID 续查。非零退出码按实际错误处理。

未挂载服务时，便捷入口仍通过同一 SDK MCP handler：

```powershell
$hmiMcp = (Resolve-Path -LiteralPath './server.mjs').Path
node $hmiMcp list
node $hmiMcp call --help
node $hmiMcp call project build --help
node $hmiMcp call editor --help
node $hmiMcp call simulator --help
```

用 `HMI_PYTHON` 或根目录 `runtime.local.json` 的 `python` 选择解释器。所有命令使用包内 `agent/hmi.py`，不读取其他 CLI 配置。使用 `HMI_INSTALL_DIR` 或 `install_dir` 指定原厂安装目录。

## 创建和修改原厂工程

独立包的 `docs/native-design.md` 说明 SPC6 中文版、ITS7100E 的支持范围、字段和验证步骤，`examples/native-session.mjs` 封装单次提交和原请求查询。使用当前服务自己启动的编辑器，先停本会话的模拟器。将 `hmi_design({ipc_dir,spec,timeout:300,wait_seconds:0})` 的 `spec` 指向一个 UTF-8 JSON 文件，每份只发一个动作。

- 新建时用 `{"operation":"new","project":"PanelA","model":"ITS7100E"}`。工程名在工作区中必须未被占用。已有工程用完整副本，通过 `editor submit --request-action open` 打开。
- `read` 返回原厂页面和控件属性。用 `apply` 添加，或用 `update:true` 按原名、原类型改指定对象。编辑和保存是两个操作。另存前先保存，接着用 `save-as` 指定未用过的 `as` 名称。后续使用新名字。
- `save` 后 `close` 只关闭工程。重开检查，再编译。设计出错时先查原请求及实际页面，已完成的改动可能仍存在。验证授权、处理密码只在原厂界面进行。

## 编辑已有的兼容 SQLite 数据库

```powershell
node $hmiMcp call project catalog --input $hmiBaseDb --report $hmiCatalog
node $hmiMcp call project summary --input $hmiBaseDb --report $hmiSummary
node $hmiMcp call project build --input $hmiBaseDb --output $hmiNewDb --spec $hmiSpec --report $hmiBuildReport
```

将上面的路径变量替换为本次输入和新文件的绝对路径。数据库输出与报告使用不同的新路径。summary 和 build 的详细内容在 report，stdout 给出计数。`inspect` 读取工程目录和运行时产物。不能将 runtime.db 当模板，build 的产物也不能直接交给原厂编译。

| spec 内容 | 用法 |
|---|---|
| `minimal` | `true` 清理原用户页、标签、事件、脚本、配方等并禁用旧连接，随后按 spec 重建。只在 spec 已完整提供这些内容时使用。 |
| 页面 | `page_template_id`、`start_page_id`；每页 `id/name/controls/events/background_color`。新增用户页 ID 为 1–39999。 |
| 控件 | `id/name/kind/template_id/rect/text/tag_id/properties/events`。先用 `project catalog` 核对本库控件类型，显式给出 `template_id`。只传 kind 会使用固定 ID，在别的库里可能指向不同类型。 |
| 标签 | `id/name/type/address`，可有 `initial/minimum/maximum/connection_id`。类型及可写权限沿工程定义。 |
| 事件 | 页 `loaded()`；控件使用其实际支持的 `clicked()/pressed()/released()/change()/valueChanged()`。系统函数 `args` 使用 tag_id、page_id 或 type/value；签名归正式工具 `SYSTEM_FUNCTIONS`。 |
| 脚本 | `id/name/source` 或 `source_file`；后者相对 spec。保留事件和脚本的原关联。 |
| 调度器 | `schedulers:[{id,name,seconds:5,script:"Tick"}]`；同样支持 startup，按实际原生运行计时验收。 |
| 组件 | `project catalog` 发现模板/资源；`component-export` 导出组合；`components` 用 source_file/page_id/prefix/offset/overrides 实例化，外部依赖显式映射。 |
| 工业能力 | alarm_logs/alarm_classes/alarm_grades/alarms、data_logs/trends、recipes；实际字段见包内 `agent/industrial.py`。配方当前支持标量；CSV为原厂Mode 1。 |
| `edits` | 对现有 ID 修改 text/tag_id/properties。新控件的 `rect` 简写与原对象显式几何编辑分开。 |

## 几何和样式

`rect:[x,y,w,h]` 为画布像素。图元局部 geometry 为 `[0,0,w,h]`，pos 为 `[x,y]`，sceneBoundingRect 为 `[x,y,w,h]`；AlarmView 使用绝对 geometry，RectItem 的尺寸还有自身 `rect`。writer 已处理新建控件的这些差异。`zValue` 控制层级，`autoResize:false` 可避免模板自动尺寸影响布局。

```json
{
  "font": {"pixel_size": 24, "bold": true},
  "autoResize": false,
  "styleSheet": "QSSLabel { color: #273236; }"
}
```

字体写入原生 Qt4 QFont 及 i18nFonts，保留模板字体族。QSS 文本字号未生效的场景用 font 修复。`QSSButton`、`QSSLineEdit` 的文字、背景、边框及按钮 pressed/disabled 可设置；TextField 的 QSS 背景透明，区域底色用页面或原生形状。

- 页面 `background_color:'#F2F1ED'` 写原生 QBrush。
- RectItem `properties:{backgroundColor:'#FFFFFF',fillStyle:1,no_pen:true}` 写实色填充和 NoPen。输入必须包含实际 RectItem 模板。模板本身的笔宽可能使无描边填充略内收，按原厂截图判断，不假定形状填满全部 boundingRect。
- 只读 NumberIOField：`editMode:2`；可编辑模式：`editMode:1`。示例 QSS 为 `QSSLineEdit { color: #273236; background-color: #FFFFFF; border: 0px; padding: 0px; }`。沿用已核实的 decimals/缩放。
- 显隐示例：`viEnabled:true,viStatus:true,viTagId:<tag>,viBottom:1,viTop:1`。writer 按模板写 WidgetItemAnimation 或 ShapeItemAnimation。
- 使能沿实际 `widEnabled/widStatus/widTagId` 定义复制，不能由显隐字段推断。多个绑定条件的组合先查现有工程逻辑。

## 检查独立提供的原生工程

将 `$hmiProject` 设为工作区内已有的 `.hmiproj` 副本，保留配套资源。编辑器适配 InoTouchPad V1R7C01SPC6（1.7.1.6-5）。检查安装和 Frida 依赖。仅在解释器中无法导入 Frida 且确有独立库目录时加 `--frida-path`。

每个 IPC 对应一个服务循环；不同 IPC 不具有全局互斥。新任务使用新 IPC 目录，并由协调者或当前持有者串行占用原厂窗口。请求按文件扫描，提交顺序不保证执行依赖顺序。

```powershell
node $hmiMcp call editor start-service --workspace $hmiRun --ipc-dir $hmiIpc --install-dir $hmiInstall
# start-service 等待 ready；也可用结构化 hmi_session_start。
```

每次提交一项原厂操作，用 `hmi_request` 等待确认完成，再选择依赖操作。以下命令打开已有工程。

```powershell
node $hmiMcp call editor submit --ipc-dir $hmiIpc --request-action open --project $hmiProject
```

open 回执为 opened 后提交编译：

```powershell
node $hmiMcp call compile --ipc-dir $hmiIpc --project $hmiProject --compile-target win32 --timeout 120
```

编译最终回执成功后才启动模拟器：

```powershell
node $hmiMcp call editor submit --ipc-dir $hmiIpc --request-action simulate --project $hmiProject
```

open 检查 `opened`；`hmi_compile` 自动提交并等待同一请求，检查 `compile_result` 的错误/警告与原生诊断。Windows 在线模拟指定 `compile_target:"win32"`；默认 panel 编译仅部署面板驱动，直接启动 HMIRuntime 不能补齐 Windows 通信 DLL。simulate 返回 started 只证明进程已创建，页面读取或截图确认就绪。离线模拟前确认外部连接配置；`simulate-online` 仅连接当前已授权运行环境。

```powershell
# 以下为单项调用备选。每次选一项，读取 response 完成后再调用下一项。
# 首先 inspect/read，核对当前页、可见对象 ID 和使能。
node $hmiMcp call simulator inspect --ipc-dir $hmiIpc --simulator-pid $hmiPid
# 等 inspect 回执。
node $hmiMcp call simulator read --ipc-dir $hmiIpc --simulator-pid $hmiPid --object-name $hmiControlName
# 等 read 回执并判断可执行性。
node $hmiMcp call simulator click --ipc-dir $hmiIpc --simulator-pid $hmiPid --object-name $hmiControlName
# 等 click 回执及业务反馈，再采画面。
node $hmiMcp call simulator screenshot --ipc-dir $hmiIpc --simulator-pid $hmiPid --output $hmiImage
# 等截图完成，结束本轮时才停止。
node $hmiMcp call editor submit --ipc-dir $hmiIpc --request-action stop-simulator
```

`stop-simulator` 等待本会话模拟器退出。结束时调用 `hmi_session_close({ipc_dir,timeout:30})` 并确认 `released:true`；附着编辑器自动保留。返回 busy/modal/unsaved 时处理原生状态。若编辑器由本会话新建、已确认保存提示并决定保存，用 `editor submit --request-action save-close --project <工程> --expected-modal <刚检查的对象身份>`，等待原厂保存及退出后再 close；取消关闭用 cancel-modal。无需手工猜 PID 杀进程。

报警、历史与配方分别读取原生结果：`industrial history --input <记录库> --table <实际表> --output <新CSV>` 保留原字段/时间；配方 `recipe-read/recipe-export/recipe-import` 操作可编辑库。PLC 传送同时核对处理状态和对端实际值，不能只凭按钮回执。原厂配方状态 2/4/12 分别为准备/成功/失败。

核对当前页上可见控件的真实 ID，避免跨页同名对象误选。模拟器由同一编辑器服务启动后才在其可操作注册表中；不要把别的进程创建的 HMI 当成已注册对象。click 发原生按钮事件，不等于实体手指触摸测试。录屏只采集本次明确持有的原生窗口，截图裁剪可以去外框，保留原始文件。

录屏用包根目录的 `python capture-native.py --pid <本轮模拟器PID> --output <新目录> --ffmpeg <已安装ffmpeg路径>`。可设 `--fps 5 --max-seconds 180 --stop-file <本轮停止文件>`。创建停止文件结束采集并编码。检查输出的 encoded 状态、实际时序和画面覆盖范围。该助手不操作业务按钮。
