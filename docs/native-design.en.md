# Build and edit a native HMI project

[中文](native-design.md) · English · [Home](../README.en.md) · [Three-axis flying shear](../examples/c6/README.en.md)

The native workflow uses the Chinese UI of InoTouchPad V1R7C01SPC6 (1.7.1.6-5) on Windows. Its screen target is ITS7100E at 1024 × 600. The adapter checks the editor executable against the tested build and works with Qt objects in the running application via Frida. Other editor releases, translations and mixed driver configurations are unverified.

## Start an empty editor session

Follow the [installation steps](../README.en.md#quick-start), including `requirements.txt`. Save any work you have open. In a standard, non-elevated PowerShell window, run from this repository's root. Replace the installation path. Each session needs a new, private workspace.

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

Choose one task per fresh workspace. For C6, go to the [C6 guide](../examples/c6/README.en.md) now and keep the editor empty. For an existing project, see [editing a copy](#edit-a-copy). For the counter, continue below.

## Build the counter without a PLC

```powershell
node examples/native-counter.mjs $work $ipc CounterEn CounterEnRev --lang en
```

The [client](../examples/native-session.mjs) uses the packaged server over stdio. The [counter example](../examples/native-counter.mjs) creates two screens, eight controls and two internal Int16 tags, then saves and closes the project. It backs up the entire directory, reopens it, reads the controls, saves a revision under a new name and changes one title and its position. It reopens the revision, compares the controls and builds for Win32.

- `snapshot-*/CounterEn/` holds a copy taken while the source was closed.
- `CounterEn/` is the working source. Opening or saving a project can change its file metadata.
- `CounterEnRev/` is the revision. Look for `pages=2`, `controls=8`, seven names under `preserved` and a successful Win32 `compile` result. The editor stays open for inspection.

The English example changes five labels and the revision title. The example accepts `--lang zh` or `--lang en`. With no language flag it uses Chinese. Both versions use the same tags, controls and actions. The recorded PC runtime check used the Chinese project. It increased the counter from 0 to 1, accepted 37 on the second screen and preserved both after navigation. An English caption test alone cannot establish that the editor supports a different UI language.

## Edit a copy

Back up the entire closed source directory, including images and fonts, then copy it under the workspace as `Name/Name.hmiproj`. Keep the snapshot out of the working path. This adapter supports the default Chinese tag group `变量组_2` and internal tags without external connections, or a single matching loopback connection as in C6. Mixed connections and renamed groups require separate verification. Handle passwords and software authorization in the vendor UI.

For a dedicated empty session with a compatible working copy named `PanelA`, open it and inspect the first screen.

```powershell
node examples/native-session.mjs $work $ipc open PanelA
```

Save this object as a UTF-8 file named `read.json` in `$work`.

```json
{"operation":"read","project":"PanelA","page":1}
```

```powershell
node examples/native-session.mjs $work $ipc "$work/read.json"
```

Check the active project, the screen number and the object name. Each JSON file specifies one action. Use the same client command with the path to that file. A newly created editor is required for native design. A session attached by PID is unsuitable for these operations.

| Operation | Fields and effect |
|---|---|
| `new` | Use an unused `project` name and `model` set to `ITS7100E` with no open project. |
| `read` | Specify `project`. Omit `page` for all pages. An optional `connection` validates the editor's stored configuration and tags. |
| `save-as` | Specify `project` and an unused destination `as`. Check the active destination before editing or saving it. |
| `apply` | Specify `project` and `pages`. Only use `tags` for internal variables. Supply the same `connection` when editing C6. |
| `save` / `close` | Save explicitly. Close the project while retaining the editor session. |
| `connect-local` | Import the C6 symbols once into the empty project while the isolated software PLC is available. |

If the first page has a text object named `CounterTitle`, a revision named `PanelB` could use this change. First save the approved working copy and submit `{"operation":"save-as","project":"PanelA","as":"PanelB"}`. Confirm that `PanelB` is active.

```json
{
  "operation": "apply", "project": "PanelB",
  "pages": [{"number": 1, "controls": [
    {"name": "CounterTitle", "type": "text", "update": true,
     "text": "Shift count", "rect": [70,54,470,50]}
  ]}]
}
```

Omitting `update:true` requests a new object. A matching name and type are required for updates. Use an ASCII letter first, then letters, digits or underscores in control and tag names. Project names also permit hyphens. Rectangles use pixels in `[x,y,width,height]` order. The [counter spec](../examples/counter-native.json) shows controls, tags and navigation. For further operations, see the [validator](../agent/design_plan.py) and [C6 generator](../examples/c6/author.py).

Save and close the revision, then use `open PanelB` and a new `read` request targeting `PanelB`. Compare the returned fields with the original and run `node examples/native-session.mjs $work $ipc compile PanelB`. The example client builds for Win32. Use `hmi_compile` with an explicit `compile_target` of `panel` or `win32` when using an MCP client. Screen snapshots do not return every action, state table or visibility rule. Verify those behaviors in the runtime.

## Requests, recovery and shutdown

The structured MCP tools return JSON under `structuredContent`. The `hmi_cli` text result wraps `exitCode`, `stdout` and `stderr`. A request ID means a job was submitted. Check for `state=succeeded` and `result.native_operation=finished`, then read the diagnostics for the intended target.

```powershell
node server.mjs call editor request-wait --ipc-dir $ipc --request-id $requestId --timeout 30
```

Use the returned ID as `$requestId`. If a wait expires, query that ticket again. An `unknown` result can mean partial changes. Inspect the active window, modal dialogs and saved files before any further edits. If a close appears stuck, preserve the latest complete backup. Once the old session has exited, open a working copy in a new session and compare and compile it. Never repeat an uncertain action automatically.

After saving, closing the project and resolving any dialogs, close the dedicated session and verify `released`.

```powershell
& $env:HMI_PYTHON -B agent/hmi.py editor close --ipc-dir $ipc --timeout 60
```

## Run the offline tests

After `npm.cmd ci --ignore-scripts`, select a Python environment and install the test requirements. The tests use synthetic data and mocked editor receipts. No vendor installation or PLC is required.

```powershell
& $env:HMI_PYTHON -m pip install -r requirements-dev.txt
& $env:HMI_PYTHON -m pytest -q agent/tests examples/c6/test_layout.py examples/c6/test_observe.py
npm.cmd test
```
