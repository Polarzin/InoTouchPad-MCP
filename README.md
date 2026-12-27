# InoTouchPad MCP

中文 · [English](README.en.md) · [快速开始](#快速开始) · [原生工程](docs/native-design.md) · [三轴追剪](examples/c6/README.md) · [能力与验证](CAPABILITIES.md) · [GitHub](https://github.com/Polarzin/InoTouchPad-MCP)

让 AI 在本机 InoTouchPad 中创建和修改可继续编辑的 `.hmiproj` 工程。你可以指定要改的控件，让助手另存副本，重开检查其他对象和变量绑定，再调用原厂编译器验证。

> 给运行总览加一个切割计数，保留原有按钮动作和变量绑定。另存为新工程，关闭重开，告诉我改了哪些对象，面板和 Win32 编译各有几条错误和警告。

## 一套三轴追剪程序，四页原生 HMI

[InoProShop MCP](https://github.com/Polarzin/Inoproshop-MCP) 构建三轴飞剪示例 C6 的 PLC 程序。InoTouchPad MCP 按[同一份接口](https://github.com/Polarzin/Inoproshop-MCP/blob/4668d0cefe3c9dca56a40331da5e977822272ee2/examples/c6/interface.json)创建运行总览、轴监控、运动趋势和设备诊断。操作员通过 HMI 启动和停止，三维端只看反馈。

![原厂 HMI 依次切换四页，三维机构按同一次软件 PLC 轴反馈回放](docs/assets/c6-zh.gif)

**软件 PLC 实录 · 2 倍速**　左侧是原厂 PC 运行画面，右侧是同次采样驱动的三维回放，两侧刷新周期不同。动图展示连续三刀和第四刀下行时停止。停稳后重新准备、再切一刀以及静止断线重连也做了独立检查。

| 本机验证 | 结果 |
|---|---|
| 空白工程到可编辑画面 | 4 页、228 个原生对象、48 个标签，面板和 Win32 编译均为 0 错误、0 警告 |
| 对已有工程另存修改 | 只改首页标题。重开后，其余 227 个对象的可读字段及 48 个标签保持一致 |
| 仅给需求、示意图和工具的独立重建 | 修复两处通用适配问题后，另一套脚本从空白生成 204 个对象，双目标编译通过 |

[复现 C6 与只读采样](examples/c6/README.md) · [生成三维回放](examples/c6/playback/README.md)

## 快速开始

从项目根目录打开普通权限的 PowerShell。推荐 Windows、Node.js 22 或 24 和 Python 3.11。项目依赖的最低 Node.js 版本为 18.14.1。先在不启动原厂编辑器、不连接 PLC 的情况下检查服务。

```powershell
npm.cmd ci --ignore-scripts
python -m venv .venv
$env:HMI_PYTHON = (Resolve-Path .venv/Scripts/python.exe).Path
node server.mjs list
```

看到 8 个工具后，可先试下面的离线例子，也可以直接[建立原生工程](docs/native-design.md)。

### 用三控件计数器检查读写

```powershell
$run = Join-Path $PWD ("var/counter-" + [guid]::NewGuid().ToString("N"))
& $env:HMI_PYTHON examples/counter.py "$run/base.db"
node server.mjs call project build --input "$run/base.db" --output "$run/styled.db" --spec examples/counter.json --report "$run/report.json"
(Get-Content -Raw -Encoding utf8 "$run/report.json" | ConvertFrom-Json).objects | ConvertTo-Json -Depth 6
```

输出应含 `"quick_check": "ok"`，共 1 页、3 个控件、3 行变量记录（含模板行）。计数值保持只读，目标值保留输入边框，“计数加一”按钮仍调用 `IncreaseValue`。每次运行创建新目录。

例子用自建的 SQLite 数据库验证属性和事件。生成 `.hmiproj` 需要下面的原厂流程。运行时数据库不能当作可编辑模板。

### 用原厂编辑器建两页工程

本机验证使用 **InoTouchPad V1R7C01SPC6 中文版（1.7.1.6-5），ITS7100E，1024 × 600**。适配器使用 Frida 访问本机编辑器和模拟器的进程内对象，依赖特定版本的 Qt 控件和内部事件。使用前，请核实你有权编辑目标工程，软件许可和本机政策也允许[这种自动化操作](NOTICE.md#使用原厂编辑器)。

```powershell
& $env:HMI_PYTHON -m pip install -r requirements.txt
$env:HMI_INSTALL_DIR = 'C:/Tools/InoTouchPad'
node server.mjs call editor check
```

将示例目录替换为本机安装目录。检查 `ready` 是否为 `true`，再按[原生工程指南](docs/native-design.md)启动专用会话。两页计数器不需要 PLC，涵盖新建、保存、重开、另存、改标题与位置、回读及 Win32 编译。加 `--lang en` 可使用英文示例文字。

原厂打开工程时可能更新文件。修改已有工程前，关闭并备份整个工程目录，在工作副本上操作。软件授权和工程密码在原厂界面处理，切勿发给助手。

## 接入 AI 助手

把以下配置合并到支持 stdio 的 MCP 客户端，所有路径替换为本机绝对路径。

```json
{
  "mcpServers": {
    "inotouchpad": {
      "command": "node",
      "args": ["C:/tools/inotouchpad-mcp/server.mjs"],
      "env": {
        "HMI_PYTHON": "C:/tools/inotouchpad-mcp/.venv/Scripts/python.exe",
        "HMI_INSTALL_DIR": "C:/Tools/InoTouchPad"
      }
    }
  }
}
```

仅使用离线功能时可省略 `HMI_INSTALL_DIR`。也可复制 [runtime.example.json](runtime.example.json) 为 `runtime.local.json` 并设置 `python`，环境变量优先。相对路径从包根目录解析，规格中引用的脚本和组件从规格文件所在目录解析。仅连接可信客户端并使用可信的工程、组件、脚本与会话目录。

### 两份可独立安装的 Skill

将所需的完整子目录复制到客户端的技能目录，例如项目下的 `.agents/skills/`，保留 `agents/` 与 `references/`。安装 Skill 后仍需单独配置 MCP 才能执行工程操作。

- [hmi-industrial-design](skills/hmi-industrial-design/SKILL.md) 设计与评审操作画面。试试“指出哪一块需要优先显示停机原因，断线后哪些数值和动作应该失效”。
- [hmi-mcp](skills/hmi-mcp/SKILL.md) 选择工程制作方式并核对操作结果。试试“在专用会话里创建两页计数器，另存后修改标题，逐项核对其他控件和变量”。

## 工具与验证

| 工具 | 用途 |
|---|---|
| `hmi_environment` | 检查 Python、Frida、编辑器版本，不启动工程 |
| `hmi_session_start` / `hmi_session_close` | 启动或附着会话，释放自有进程。原生组态只用会话自己启动的编辑器 |
| `hmi_design` | 新建、读取、组态、保存、另存、关闭及导入回环变量 |
| `hmi_compile` | 提交面板或 Win32 编译，分别核对目标、完成标志和诊断 |
| `hmi_request` | 按同一请求编号查询或等待，避免操作重发 |
| `hmi_project_build` | 从兼容的 SQLite 模板生成新库和可选报告 |
| `hmi_cli` | 盘点工程、复用组件、管理会话及检查模拟器。用 `node server.mjs call --help` 查看 |

[参数与回执](skills/hmi-mcp/references/native-workflow.md) · [开发测试](CAPABILITIES.md#开发测试) · [分发边界](NOTICE.md) · [第三方声明](THIRD-PARTY.md)

## 许可

自有 MCP、原厂编辑器适配代码、两份 Skill 和示例采用 [MIT](LICENSE)。可选的 [Blender 建模脚本](examples/c6/model/)采用 [GPL-3.0-or-later](examples/c6/model/COPYING)。素材与第三方权利见[许可范围](NOTICE.md#项目许可)。

本项目由第三方独立开发。使用原生工程功能需自行安装原厂软件并取得相应权限。运行结果限于软件仿真，未验证实体触摸屏、实机运动或安全功能。
