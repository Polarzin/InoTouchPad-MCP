---
name: hmi-mcp
description: Create or revise an InoTouchPad project, preserve bindings, check native builds and inspect HMI simulations. 用 InoTouchPad MCP 从空白创建原生工程，修改已有工程副本，在原厂编译和 PC 模拟器中验证，或处理兼容的 SQLite 工程库。用于工程盘点、组件复用、绑定检查和原厂会话排障。视觉设计可配合 hmi-industrial-design。
---

# InoTouchPad 工程编辑与模拟检查 · Native HMI workflow

For English requests, respond in English. Keep vendor UI labels, tags and diagnostics verbatim and explain them in English. The tested editor uses the Chinese interface. Use the bundled English guide in `docs/native-design.en.md` at the configured MCP root. Work on a project copy, verify identity before any operation and query the same ticket if a result is pending. Treat simulation and physical commissioning as separate outcomes.

交付 `.hmiproj` 时由用户本机的原厂编辑器新建、修改和保存。编辑兼容的 SQLite 模板库可单独生成新库。两种流程独立。只有运行时产物时用 `inspect` 盘点。工具入口与参数见 [原生工具用法](references/native-workflow.md)。

## 先复用已有工程

确认工程来源、画布尺寸、页面任务、标签/动作定义、原厂资源目录和允许使用的运行环境。已有 spec、模板数据库和控制表时直接复用。未知接口先读取工程，不猜 NodeId、类型、单位或命令值。工程副本与原资源一起保存在目标输出目录。

同名工程可能来自不同交付阶段。仓库副本与原始资源目录并存时，先比较实际驱动、PLC 地址、标签及运行设置，再确定通信基线；文件名或用户对目录的确认不能替代设备运行版本核对。旧链路已存在时，优先以原厂驱动只读验证并复用，不先为错误副本新增 PLC 服务。换回标签驱动后还须核查原厂符号和结构缓存，不能只替换驱动字符串后凭编译无错误交付。

与 PLC 对齐时，先依据获准使用的接口定义核对变量、类型、写者和消费者。对缺少的接口列出建议。变更控制逻辑、连接现场设备和下装需要单独授权。

交付实体屏前核实完整设备型号（含 IT/ITS、后缀）及固件兼容性。实机系统信息或厂商只读设备查询优先于旧 BOM、原理图、文件名和屏幕分辨率；尺寸一致不能证明型号相同。型号不匹配先修正工程目标并原厂编译，不用固件升级或缩放画布掩盖选型差异。

分别整理页面内容与控制契约。保留现有脚本、数据时效、命令回执和使能条件；只为新增需求增加绑定。用一个生成入口表达共用的字体、颜色、间距和控件函数，减少跨页不一致和手工重复。

改造已有工程时，使用保留原库的增量编辑路径；生成器的 `minimal` 清空重建模式只用于明确需要的独立试验，试验工程不能作为原工程改造交付。先对照原页面标明保留、修改和新增内容；核对生成前后页面与导航、对象、标签/驱动、脚本/事件、报警和权限的差异。复用图片或原控件模板不等于保留原功能，编译通过也不能代替这项核对。

## 按输入选择操作

- **从空白创建原生工程**。先读包内 `docs/native-design.md`。在服务自己启动的空闲编辑器中，用 `hmi_design` 的 `new` 创建，`apply` 增加内部变量、原生页面和控件。单连接软件 PLC 演示可先用 `connect-local` 导入核过的本机 OPC UA 符号。完成后 `save`、`close`，重新 `open` 并做 `read` 对照，最后编译并按授权验证。用户在原厂界面处理软件和工程口令，勿索取或写入工具参数。

- **可编辑数据库**。用 `project summary` 和 `project catalog` 查模板、属性、绑定与资源。用 `project component-export` 导出组合，本地变量独立分配，外部标签和脚本显式映射。
  生成增量 spec，用 `hmi_project_build` 写入新数据库。读取输出报告，对照原有绑定和事件。保留图片、字体等配套资源。仅交付数据库时，说明哪些结果已经回读。
- **已有原生工程**。关闭后保留原件和所有资源，单独准备工作副本。打开副本，`read` 确认页号、对象名称和类型，按需要 `save-as`。`apply` 用 `update:true` 改目标对象，保存、重开，逐项比对目标改动和未指定内容，再编译。原生工程与某份数据库的对应关系需要独立证明。
  在获准的原厂运行时观察受影响的页面与状态。先读取实际可见对象 ID、使能和数值，再导航或操作。按需保存原生截图或同一次运行的演示。

已有有效证据可复用。样式局部改动检查受影响控件和页面；改变绑定或运行链才补相应交互。不要为一张页面重做全部 PLC 验收。

## 关键平台事实

- 字号/字重用原生 `properties.font`；当前 Qt4 控件的 QSS `font-size` 不可靠。文本 QSS 适合前景色；页面/分组填充用原生页面画刷和形状。
- 数值显示可保留原生 NumberIOField 的动态绑定，通过 `editMode=2`、无边框、同面板底色形成轻量读数；输入用对应可写模式。检查原有精度与缩放，不能仅凭字段名改精度。
- 形状位置、尺寸、层级、字体与可见动画是不同属性；仅数据库路径下的新控件从已有模板复制。模板 ID 不具有跨工程通用含义。
- 可见条件 `vi*` 与使能条件 `wid*` 分开；给它们绑定已有正确语义的标签。更复杂的条件需要工程中明确的派生逻辑，不能擅自用一个近似状态替代。
- 原生组件覆盖不了需求时，先明确实际接口缺口。工具修复和页面设计分开处理；整个 HMI 不转成 HTML 或静态图片来冒充原生交付。
- 图像按钮的 text/color 覆盖可能只改变属性，画面仍由图片决定；按原生显示模式和截图判断。RecipeView 需要有效的 recipeId/编号标签；使用生成器维护成分、记录的原厂翻译键。

## 回执与恢复

原厂操作前用 `hmi_environment` 核对环境，`hmi_session_start` 等待 ready。MCP 提交票据、原厂执行回执和设备业务反馈分别核对。用 `hmi_request` 按原 ID 查询或等待，等待超时继续查询，`unknown` 先检查和恢复原生状态。顺序动作等前一步完成，不因客户端超时重发业务动作。

PC 在线模拟使用 `hmi_compile` 的 `compile_target:"win32"`，让原厂部署 Windows 通信驱动；默认 panel 编译通过不证明在线通信可用。同次事件中系统函数依赖变量回写时核对实际顺序；固定参数可绑定独立常量标签。

下载目标与运行通信分别核对。现场诊断优先只读核对端点、当前驱动、实际在线符号和准确错误。旧字段、另一个可达端口或离线类型匹配都不足以证明生产通信正常。本工具不提供面板下装或备份。

工具故障报告调用参数、返回内容与最小复现。修好工具后继续原任务，统一更新工具事实；不把案例专用模型代理或验收脚本写成通用工具要求。

交付可复现的输入、生成方式和实际验证结果。交付原生工程时保存完整资源目录，区分本机验证材料与可分发源码。打开会话后调用 `hmi_session_close` 并确认 `released`。它保留附着编辑器。遇未保存提示按实际保存意图处理 `save-close/cancel-modal`。分别说明离线编辑、软件运行和现场验证范围。
