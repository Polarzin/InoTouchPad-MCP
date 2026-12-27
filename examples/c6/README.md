# C6 三轴追剪 · 原生 HMI

中文 · [English](README.en.md) · [返回主说明](../../README.md) · [原生工作流](../../docs/native-design.md) · [公开 C6 接口](https://github.com/Polarzin/Inoproshop-MCP/blob/4668d0cefe3c9dca56a40331da5e977822272ee2/examples/c6/interface.json)

本例从空白 ITS7100E 创建四个原厂画面。虚拟轴由公开 C6 程序驱动，HMI 发出操作请求，三维端只读。原厂界面里的设备图是一张静态 Blender 渲染图。运行状态、相位、轴反馈、曲线和按钮都是原生对象。演示片右侧的三维运动用同次软件 PLC 采样在本地回放。

| 页面 | 观察重点 |
|---|---|
| 运行总览 | 运行阶段、凸轮接合、故障、本次刀数、同步偏差、上一刀切深、三轴实际位置。新批次第一刀完成前不显示上一批切深 |
| 轴监控 | 三轴实际位置与速度。小车、切刀额外显示参考位置与跟随偏差。同步窗口外的当前差值不能用来判定失同步 |
| 运动趋势 | 左轴为送料和小车速度，右轴为切刀位置，原厂 20 秒时间窗。同步阶段两条速度线重合。小车回程为负速度 |
| 设备诊断 | 区分停止请求和停止完成位、准备和启动受理计数、运行和同步扫描数、PLC 故障与 HMI 通信诊断 |

## 准备

1. 在 Windows 安装已授权的[原厂编辑器](../../README.md#用原厂编辑器建两页工程)与上游所需的软件控制器。照 [InoProShop MCP 的 C6 构建说明](https://github.com/Polarzin/Inoproshop-MCP/blob/4668d0cefe3c9dca56a40331da5e977822272ee2/README.md#可选构建飞剪示例)，从空白软件控制器模板生成工程，并通过原厂流程部署到本机隔离的软件 PLC。沿用原示例的 `FlyingShearDemo`、10 ms 任务、三根虚拟轴与 48 个符号。两份 ST 和接口文件与演示时使用的版本一致。
2. 核对正在运行的程序、产品名、版本和本机端口。只在独立、匿名、仅回环监听的演示环境中使用这些命令，不修改现有安装的访问控制。确认虚拟轴、无现场连接、无其他控制端。
3. 按[原生操作指南](../../docs/native-design.md#两页示例)启动新会话。保持空白，不运行计数器。下面在 HMI 仓库根目录使用同一个 PowerShell 窗口，沿用 `$work` 和 `$ipc`。只读发现和采样需要额外的 Python 依赖 `asyncua`。

## 只读发现

将上游工作副本路径、端口和精确的产品版本换成本机刚核验的值。下面的端口与版本取自演示环境。输出使用新的文件名。

```powershell
& $env:HMI_PYTHON -m pip install "asyncua==2.0.1"
$public = 'C:/tools/Inoproshop-MCP'
$binding = Join-Path $work 'c6-binding.json'
& $env:HMI_PYTHON -B examples/c6/observe.py --discover --public-root $public --endpoint 'opc.tcp://127.0.0.1:4855' --expected-product 'CODESYS SoftMotion Win V3' --expected-version '3.5.19.50' --output $binding
if ($LASTEXITCODE -ne 0) { throw 'C6 discovery failed' }
```

[发现工具](observe.py)只从上游读取 `examples/c6/interface.json`。它核对产品与版本、程序、符号地址、48 个变量的类型与读写权限，生成 `discovery_writes=0` 的绑定。它不写 PLC，也不会运行上游代码。文件是上次发现的记录，不能单独证明当前对端身份。

## 生成与重开

下列四步按顺序逐条执行。每步检查退出状态和原厂回执再继续。不要将多步作为失败后仍继续的批处理执行。

```powershell
node examples/c6/build.mjs plan    $work $ipc $public $binding C6Demo
node examples/c6/build.mjs connect $work $ipc $public $binding C6Demo
node examples/c6/build.mjs draw    $work $ipc $public $binding C6Demo
node examples/c6/build.mjs verify  $work $ipc $public $binding C6Demo
```

- `plan` 在本地生成作业。它只读取既有绑定与公开接口。无需打开编辑器或运行控制器。
- `connect` 需要上述隔离软件 PLC 在线。编辑器新建工程并从浏览器导入原有的 48 个标签。核对保存结果、标签表和[软件 PLC 的运行状态](#复核数据)后，可以停止软件 PLC。
- `draw` 将项目所需的图片存入工作目录，逐组制作原生控件并保存。期间不要手动切换原厂窗口、页面或焦点。
- `verify` 关闭并重开工程，核对页面、控件、变量及连接，再分别编译面板和 Win32。生成的工程在 `$work/C6Demo/C6Demo.hmiproj`，保留同目录资源。每次调用在 `$work/receipts-*` 写回执。工程新建和追加控件都不能对同一目标重复执行。

`verify` 的第一步会关闭当前工程。紧接 `draw` 运行时，最后一批已经保存。如果刚单独打开了工程副本，确认目标路径后先在编辑器中手动保存，再运行 `verify`。验证结束后工程仍会打开，退出前也请先保存。即使原厂显示没有修改，也可能弹出提示。遇到提示时，按[保存与关闭说明](../../docs/native-design.md#等待恢复与结束)处理。

若客户端超时，保留请求编号、会话和工作目录，先检查对应回执和原厂状态。已创建的控件可能只完成了部分属性。确认原厂无操作进行后再决定从检查点继续，或另建空目录复现。

## 修改已建的 C6 标题

本例在本机复核过另存修改。在原厂打开 `C6Demo` 工作副本，先按 `verify` 中的 `audit` 提交带 `connection` 的 `read`，核对四页、48 个标签及首页的文本对象 `Machine`。检查 `$work/C6Review` 尚不存在，确认当前改动可以保存后执行 `save`，再执行 `{"operation":"save-as","project":"C6Demo","as":"C6Review"}`。以下代码只生成副本上的单项修改请求，参数沿用上一步的 `$public` 和 `$binding`。

```powershell
$raw = & $env:HMI_PYTHON -B -X utf8 examples/c6/author.py $public $binding C6Review
if ($LASTEXITCODE -ne 0) { throw 'C6 contract check failed' }
$plan = $raw | ConvertFrom-Json
$change = @{
    operation = 'apply'
    project = 'C6Review'
    connection = $plan.audit.connection
    pages = @(@{ number = 1; controls = @(
        @{ name = 'Machine'; type = 'text'; update = $true; text = 'C6  直线追剪' }
    ) })
}
$spec = Join-Path $work ('title-' + [guid]::NewGuid().ToString('N') + '.json')
[IO.File]::WriteAllText($spec, ($change | ConvertTo-Json -Depth 12), [Text.UTF8Encoding]::new($false))
```

确认当前工程为 `C6Review`，用 `node examples/native-session.mjs $work $ipc $spec` 发送。完成后对副本依次执行 `save`、`close`、`open` 与带同一 `connection` 的 `read`，最后编译 Win32。每步确认回执后再继续。副本标题已改变，原有 `verify` 会按主版的标题检查，不能直接用于验收这个副本。对照两次原厂回读，本机只有标题从“C6  三轴追剪”变成“C6  直线追剪”。其余 227 个对象的可读字段以及 48 个标签均相同。保留原版进行后续运行演示。

## 运行验证

启动本机软件 PLC 并检查其确为同一个 C6 程序。用该专用编辑器打开已核验的工程，编译 Win32，再选在线模拟。联动使用原厂 HMI 作为唯一操作端，先核对控制器身份与初始状态。仅看面板上的连接字样无法验证联动。

1. 确认三轴静止、无未决请求。点“使能 / 解停”，等驱动就绪。
2. 按下并松开“准备”，在诊断页确认准备受理计数增加，等准备完成且轴回到零位。
3. 按下并松开“启动追剪”，确认启动受理、运行和凸轮接合，再观察刀数、切深与同步窗口。可在四页间切换。
4. 软件演示中在连续三刀后、下一刀运动期间点“停止”。“停止完成”表示三个停止功能块均已返回完成，速度读数可能晚一个采样归零。到轴监控页确认三轴速度为零，位置保持稳定后重新使能、准备、启动，再观察一刀并停止。
5. 保持停止，验证断线时操作隐藏、数据失效。恢复同一个软件端点后，独立观察命令位和受理计数，确认没有自动操作。该检查只覆盖静止断开。

只向 `Enable`、`Prepare`、`Execute`、`StopCommand` 写入。按下与释放配对使用，异常时先检查两端状态。此处的停止为软件示例的正常停止。未验证现场安全功能、实机动作或运动中断网。

## 复制工程

交接前先在原厂保存、关闭并保留完整原件。在新目录中测试副本，保留目录结构。只取一个 `.hmiproj` 会漏掉图片和原厂另存的项目设置。不要把本机配置、密码栏、网络参数、原厂图库或编译产物直接发给他人。

这次合成工程的独立副本使用原生文件、四项自制控件图片、自制的 `images/default_logo.png` 开机画面和只含以下显示配置的 `runtime.ini`。少了断线标志，连接核对会中止。缺少开机画面时，原厂编译会报告一条警告。这个最小清单仅适用于此案例，不能用于裁剪已有用户工程。

```ini
[General]
DisplayZero=false
DisplayBefore=false
DisconnectFlag=true
```

从源代码新建时，原厂会生成自己的开机画面。若要复现演示包的外观，请在关闭后为本案例新建一个空的 `C6Demo` 目录，按上面的最小清单复制工程和资源。在 `images` 下保留 `shear.png`、`feed.svg`、`cart.svg`、`knife.svg`，另将[浅色启动图](startup.png)复制为 `images/default_logo.png`。保留空的 `fonts` 目录。只在这个新目录中创建上述 `runtime.ini`，不要覆盖原工作目录中的配置。

用原厂编辑器重开副本，查看“工程设置”中的断线显示项与连接，核对绑定后分别编译面板和 Win32。继续使用原厂编辑器打开和修改副本，不手工改写原生工程文件。

## 复核数据

本机演示的 1,326 次有效采样覆盖 66.585 秒。前三刀位置分别为 15.0107、175.0107、335.0107 mm。第四刀中途发出停止请求，命令上升沿前一采样的刀速为 17.551 mm/s。重新准备后完成一刀，四次完成的切深均为 8 mm。另一轮静止断线重连后，5.516 秒内 108 次读取没有发现命令重放。动图只取其中从准备到第一次停止的片段。

演示录制后，我们将源码包解压到空目录，重新安装依赖。复测使用已部署公开 C6 的本机软件 PLC，只读发现 48 个符号。原厂编辑器从一张空画面开始，导入标签并保存。关闭软件 PLC 后，分 17 批组态，关闭重开，核对 4 页、228 个原生控件和 48 个标签。面板与 Win32 编译各为 0 错误、0 警告。这次复测未发出运动命令，切割数据来自前述运行实录。

按[复制工程](#复制工程)中的清单打包并解压后，我们在独立编辑器会话中打开副本。首次保存前和保存重开后，原厂回读的页面、控件属性及标签连接均与演示工程一致。副本也通过了两个目标的编译，均为 0 错误、0 警告。

**导入后检查控制器状态。** 有一次测试中，软件 PLC 在导入期间生成了 `Application.core`，编辑器仍报告导入成功。换用空工作区复测，导入前后只读采样均有效，未再生成转储。复现时请分别核对原厂标签表和软件 PLC 的应用状态与诊断记录。

示例脚本的 `verify` 调用原厂编辑器核对工程结构并编译。点击是否被控制程序接纳，用 `PrepareCount` 与 `CommandCount` 对照。每刀核对 `LastCutCycle`、`LastCutPosition`、`LastCutDepth`、`LastCutKnife` 和同步误差。按公开接口的阈值，前三个切断位置应在 15、175、335 mm 附近，允许误差 0.35 mm。每刀切深至少 7.9 mm，抬升后的刀位至多 0.1 mm。停稳需同时查三轴速度和位置，连续至少 0.2 秒确认位置变化不超过 0.01 mm。

需要另存只读记录时，在第二个 PowerShell 窗口进入本项目根目录。重新设置 `$env:HMI_PYTHON`、`$public`、`$binding` 和 `$work`，用绝对路径指向同一组文件和目录。先确认端点为本次独立软件环境，输出文件名应为新路径。单独运行时的计时原点为本命令开始时刻。和 HMI 录制共用时间轴时，改用 [observe.samples](observe.py) 并传入共同的 `time.perf_counter()` 原点。

```powershell
& $env:HMI_PYTHON -B examples/c6/observe.py --public-root $public --binding $binding --duration 90 --output "$work/feedback.jsonl"
```

结束时会输出有效与无效采样数。全程无有效读数时保留缺口记录并返回退出码 1。要判断是否发生运动，请检查轴位置变化和切割计数。

原厂内置通信报警可能额外弹出系统窗口。重连前后的主画面与报警窗分别检查。即使通信指示恢复，仍需查看扫描计数是否推进、数据是否有效。

## 文件

- [author.py](author.py) 与 [build.mjs](build.mjs) 生成和提交原生作业。[layout.py](layout.py) 定义共用区和总览，[detail.py](detail.py) 定义其余三页。
- [observe.py](observe.py) 只读采样。需要与采集 HMI 的进程共用单调时钟原点。无效或陈旧的读数不能拿来补作运动证据。
- [model/assembly.py](model/assembly.py) 构建原创模型。[model/export.py](model/export.py) 导出按刚体划分的网格。[回放工具](playback/README.md) 根据采样时刻生成演示帧。普通 HMI 组态直接使用随包的图片，无需运行 Blender。
