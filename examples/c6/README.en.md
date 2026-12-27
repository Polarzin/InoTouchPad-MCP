# Three-axis flying shear · C6

[中文](README.md) · English · [Home](../../README.en.md) · [Native workflow](../../docs/native-design.en.md) · [Public PLC interface](https://github.com/Polarzin/Inoproshop-MCP/blob/4668d0cefe3c9dca56a40331da5e977822272ee2/examples/c6/interface.json)

The HMI is the only operator station in this software demo. InoTouchPad draws the controls and a static illustration of the machine. The separate 3D viewer replays the feed, carriage and blade positions from the same recording. The machine graphic is illustrative and does not specify manufacturing dimensions.

![Four native HMI screens and measured virtual axis positions](../../docs/assets/c6-en.gif)

| Screen in the recording | What to look for |
|---|---|
| 运行总览 · Overview | Active phase, cam engagement, faults, cuts, maximum synchronization errors, last completed depth and current positions. Last depth stays blank until the first cut in this run. |
| 轴监控 · Axis monitor | Feed, carriage and blade positions and velocities. Check references and tracking error inside the synchronization window. |
| 运动趋势 · Trends | Feed and carriage velocities on the left, blade position on the right. A negative velocity means carriage return. The window spans 20 seconds. |
| 设备诊断 · Diagnostics | Stop request and stop completion, prepare and start acceptance counts, scan counters, PLC faults and communication diagnostics. |

## Prepare the software demo

1. Follow [InoProShop MCP's flying shear instructions](https://github.com/Polarzin/Inoproshop-MCP/blob/4668d0cefe3c9dca56a40331da5e977822272ee2/README.en.md#optional-build-the-flying-shear-example) to build from a blank software-controller template. Use the vendor workflow to deploy to an isolated local software PLC. Verify `FlyingShearDemo`, its 10 ms cyclic task, the three virtual axes and the exported symbols.
2. Check the product name, version, endpoint and running application. Only use a dedicated anonymous demo endpoint that listens on loopback. Keep existing access controls intact. Do not use production projects, hardware or another control client.
3. [Start an empty editor session](../../docs/native-design.en.md#start-an-empty-editor-session). Skip the counter. Run the following commands from the HMI package root in the same PowerShell window with `$work`, `$ipc` and `$env:HMI_PYTHON` still defined.

## Discover the tags without writing to the PLC

Replace the checkout path, port and exact runtime version with the values you verified. The example uses the port and version of the recorded test system. Use a new binding path.

```powershell
& $env:HMI_PYTHON -m pip install "asyncua==2.0.1"
$public = 'C:/tools/Inoproshop-MCP'
$binding = Join-Path $work 'c6-binding.json'
& $env:HMI_PYTHON -B examples/c6/observe.py --discover --public-root $public --endpoint 'opc.tcp://127.0.0.1:4855' --expected-product 'CODESYS SoftMotion Win V3' --expected-version '3.5.19.50' --output $binding
if ($LASTEXITCODE -ne 0) { throw 'C6 discovery failed' }
```

[observe.py](observe.py) reads only `examples/c6/interface.json` from the PLC repository. It checks the product and version, program, node paths, wire types and access levels for all 48 fields. It saves a binding with `discovery_writes=0`. Verify the current endpoint again before use. A saved file only documents a past observation.

## Create and reopen the project

Run each command separately and inspect its exit status and receipts before proceeding.

```powershell
node examples/c6/build.mjs plan    $work $ipc $public $binding C6Demo
node examples/c6/build.mjs connect $work $ipc $public $binding C6Demo
node examples/c6/build.mjs draw    $work $ipc $public $binding C6Demo
node examples/c6/build.mjs verify  $work $ipc $public $binding C6Demo
```

| Stage | Expected effect |
|---|---|
| `plan` | Read the local binding and public JSON and print the jobs. No editor or live PLC is required for this step. |
| `connect` | Create an empty project and import the 48 symbols using the editor's browser. Keep the isolated software PLC online for the import. Check the saved project, the tag table and the [controller state](#rebuilding-from-the-source-package) before shutting it down. |
| `draw` | Copy the four control images and apply native controls in batches. Leave the application, focus and active page alone while it works. |
| `verify` | Close, reopen, check the four screens, objects, connection and tags, then build both panel and Win32 targets. |

Find the project at `$work/C6Demo/C6Demo.hmiproj` and individual results in `$work/receipts-*`. An interrupted job may have changed the editor. Follow the [original ticket](../../docs/native-design.en.md#requests-recovery-and-shutdown) and inspect the saved project. Do not replay a creation or drawing step against a partially populated project.

The first step of `verify` closes the project. The last batch of `draw` already saves it. If you just opened a separate working copy, check its path and explicitly save it in the editor before running `verify`. The project stays open after verification. Save before closing it. If the editor prompts you to save even though it reports no changes, follow the [shutdown and recovery guide](../../docs/native-design.en.md#requests-recovery-and-shutdown).

## Change one title in a copy

With `C6Demo` open, compare a `read` job including the connection with the results of `verify`. Check all four screens, 48 tags and the home screen text object `Machine`. Confirm the current copy is ready to save. Save it and submit `{"operation":"save-as","project":"C6Demo","as":"C6Review"}` for an unused destination. Confirm the revision is active.

This snippet creates a job with the same Chinese title used in the edit demonstration. It does not submit it.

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

Submit with `node examples/native-session.mjs $work $ipc $spec`. Save, close and reopen the revision, read it using the same `connection`, then compile for Win32. Compare with the original by screen and object name. The unmodified project's `verify` command expects the original title. In our run only `Machine` changed, from “C6  三轴追剪” to “C6  直线追剪”. The other 227 objects' readable fields and all 48 tags matched. The revision built with zero errors and warnings. Return to the original working copy for the operating demo.

## Run the software simulation

Select the Win32 build and online simulation in the editor for the verified local software PLC. The offline simulator can display synthetic values and cannot establish a connection to C6. Check the program and communication state before using any control.

| Panel action | Command | Positive evidence |
|---|---|---|
| 使能 / 解停 · Enable or release stop | `Enable` | Axes are stationary and the drives become ready. |
| 准备 · Prepare | `Prepare` | `PrepareCount` increases, preparation completes and the axes return to zero. |
| 启动追剪 · Start | `Execute` | `CommandCount` increases, the cam engages and the cut count advances. |
| 停止 · Stop | `StopCommand` | Inspect the stop completion bit, all three velocities and stable positions before enabling again. |

Press and release the buttons as a pair. The four command flags are the only writable fields in this case. If an action is uncertain, inspect both sides before issuing another command. The stop command is a normal software stop. No physical safety function was tested.

For a separate read-only log, use a second PowerShell window with absolute paths to the same Python interpreter, PLC checkout, binding and workspace. Choose a fresh output file.

```powershell
& $env:HMI_PYTHON -B examples/c6/observe.py --public-root $public --binding $binding --duration 90 --output "$work/feedback.jsonl"
```

The command reports valid and invalid sample counts. With zero valid readings it keeps the gap log and exits with code 1. To confirm motion, check changes in axis positions and the cut counter.

The CLI starts its own elapsed clock. For synchronized video use [observe.samples](observe.py) with the same monotonic `time.perf_counter()` origin as the screen recording. [Offline 3D replay](playback/README.md) needs its own Node dependencies.

### Checks from the recording

- The first three cuts were at 15.0107, 175.0107 and 335.0107 mm. The blade was moving at 17.551 mm/s in the last sample before the stop request on the fourth downstroke. After release, preparation and restart, one further cut completed. All four completed cuts reached 8 mm.
- Check the first three positions against 15, 175 and 335 mm with a tolerance of 0.35 mm. Depth should reach at least 7.9 mm and retracted position at most 0.1 mm. Check zero speed and position changes of no more than 0.01 mm for at least 0.2 seconds. In a separate run the stop completion bit preceded the last zero velocity reading by roughly 40–63 ms.
- A separate stationary disconnect hid controls and stale readings and raised the vendor communication alarm. After reconnection, 108 observations over 5.516 seconds showed no command replay. Loss of communication during motion was not tested.
- The original run used 1,326 valid samples over 66.585 seconds. Its PLC interface and both ST sources match the linked public revision.

### Rebuilding from the source package

We unpacked the source into an empty directory, installed the dependencies and discovered 48 symbols on a local software PLC already running public C6. The vendor editor started with one empty screen, imported the tags and saved the project. With the software PLC closed, the tool applied 17 batches and reopened the project. Readback confirmed 4 screens, 228 native controls and 48 tags. Panel and Win32 builds each reported 0 errors and 0 warnings. No motion commands were issued during this rebuild. The cut measurements above come from the earlier recording.

We also [packed the rebuilt project](#copy-the-complete-project), extracted it into a new directory and opened it in a separate editor session. Before the first save and again after saving and reopening, all screen and control fields returned by the editor and the tag connection matched the recorded project. Both targets built with 0 errors and 0 warnings.

**Check the software PLC after import.** In one test the controller wrote `Application.core` during import, yet the editor reported success. A fresh run returned valid samples before and after import with no new dump. Check the tag table and the controller’s application state and diagnostics separately.

## Copy the complete project

Always back up the whole closed directory. For this synthetic case, a separate tested transfer copy contained `C6Demo.hmiproj`, an empty `fonts/` directory, `images/` with `feed.svg`, `cart.svg`, `knife.svg`, `shear.png` and the [startup illustration](startup.png) named `default_logo.png`, plus this `runtime.ini`.

```ini
[General]
DisplayZero=false
DisplayBefore=false
DisconnectFlag=true
```

These settings preserve the disconnect display. A missing startup image caused a build warning. Create this minimal set only in a **fresh directory for this example**. Leave existing project configurations intact. Reopen the copy and check both builds. Do not distribute local configurations, certificates, license files, vendor images or compiled runtime components.
