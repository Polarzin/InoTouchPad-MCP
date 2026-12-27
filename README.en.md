# InoTouchPad MCP

[中文](README.md) · English · [Quick start](#quick-start) · [Native projects](docs/native-design.en.md) · [Flying shear](examples/c6/README.en.md) · [Verification](#what-we-tested) · [GitHub](https://github.com/Polarzin/InoTouchPad-MCP)

Use an AI assistant to create and edit native `.hmiproj` projects in your local InoTouchPad editor. Work on a copy, reopen it to compare the controls and tag bindings, then run the vendor compiler.

> Add a cut counter to the overview. Keep the existing button actions and tag bindings. Save a copy, reopen it and show me exactly which objects changed. Report errors and warnings separately for the panel and Windows builds.

## One flying shear program, four HMI screens

[InoProShop MCP](https://github.com/Polarzin/Inoproshop-MCP) builds the C6 three-axis flying shear program. InoTouchPad MCP uses the [same 48-field interface](https://github.com/Polarzin/Inoproshop-MCP/blob/4668d0cefe3c9dca56a40331da5e977822272ee2/examples/c6/interface.json) to create the overview, axis monitor, trends and diagnostics screens. The operator controls the cycle from the HMI. The 3D viewer only reads feedback.

![The original Chinese HMI running alongside a 3D replay of the same software PLC samples, with English stage and axis labels](docs/assets/c6-en.gif)

**Software PLC recording at 2× speed.** The left pane shows the vendor's PC runtime. The right pane replays positions from the same run. Their refresh rates differ. The GIF shows three cuts and a stop during the fourth downstroke. The [walkthrough](examples/c6/README.en.md) translates the panel labels and explains the restart and stationary reconnection checks.

### What we tested

| Test | Result |
|---|---|
| Create a project from scratch | 4 screens, 228 native objects and 48 tags. The panel and Win32 builds each reported 0 errors and 0 warnings. |
| Edit an existing project | Changed the title in a copy. After reopening, all readable fields of the other 227 objects and all 48 tags matched. |
| Independent build from a brief | A second author received a wireframe, requirements, the public interface and tools. After two fixes to the shared adapter, the unchanged scripts built 204 objects and passed both build targets. |

[Reproduce the HMI](examples/c6/README.en.md) · [Render the recorded feedback](examples/c6/playback/README.md)

## Quick start

Run PowerShell as a standard user from the repository root. We recommend Windows, Node.js 22 or 24 and Python 3.11. The package declares Node.js 18.14.1 or newer. The first example needs neither a PLC nor the vendor editor.

```powershell
npm.cmd ci --ignore-scripts
python -m venv .venv
$env:HMI_PYTHON = (Resolve-Path .venv/Scripts/python.exe).Path
node server.mjs list
```

The last command lists eight tools. Try the offline check below, or go straight to [creating a native project](docs/native-design.en.md).

### Inspect a three-control counter offline

```powershell
$run = Join-Path $PWD ("var/counter-" + [guid]::NewGuid().ToString("N"))
& $env:HMI_PYTHON examples/counter.py "$run/base.db"
node server.mjs call project build --input "$run/base.db" --output "$run/styled.db" --spec examples/counter.en.json --report "$run/report.json"
(Get-Content -Raw -Encoding utf8 "$run/report.json" | ConvertFrom-Json).objects | ConvertTo-Json -Depth 6
```

Look for `"quick_check": "ok"`, one page, three objects and three tag rows including a template row. The count remains read-only, the target remains editable and **Add one** still calls `IncreaseValue`. Each run creates a fresh directory.

This example edits a synthetic SQLite fixture. Creating a native `.hmiproj` requires the editor workflow below. A runtime database cannot serve as an editable project template.

### Create a two-screen native project

The tested setup uses **the Chinese UI of InoTouchPad V1R7C01SPC6 (1.7.1.6-5) for an ITS7100E panel at 1024 × 600**. The adapter uses Frida to work with Qt objects and version-specific events inside the installed editor and simulator. Before using it, confirm that you may edit the project and that your software license and local policies allow [this form of automation](NOTICE.md#working-with-the-vendor-editor).

```powershell
& $env:HMI_PYTHON -m pip install -r requirements.txt
$env:HMI_INSTALL_DIR = 'C:/Tools/InoTouchPad'
node server.mjs call editor check
```

Replace the installation directory with your own. Check that `ready` is `true`, then follow the [native project guide](docs/native-design.en.md). The two-screen counter needs no PLC. It creates a project, saves a revision, changes a title and its position, compares the reopened screens and runs a Win32 build.

**English labels** are available with `--lang en`. This changes the example text only. The English mappings have offline tests. The English edition of the editor has not been validated.

Opening a project can update files. Back up the entire closed project directory and work on a copy. Enter licenses and project passwords only in the vendor interface.

## Connect an MCP client

Merge the following service into an MCP client that supports stdio. Replace all example paths with absolute paths on your computer.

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

Omit `HMI_INSTALL_DIR` for offline use. You can also copy [runtime.example.json](runtime.example.json) to `runtime.local.json` and set `python`. The environment variable takes precedence. CLI paths resolve from the package root. Components and scripts referenced by a spec resolve from its directory. Use trusted clients, inputs and session directories only.

### Install either Skill

Copy each complete Skill directory into your client's skills directory, such as `.agents/skills/`. Keep its `agents/` and `references/` subdirectories. Configure the MCP service separately for project operations.

- [hmi-industrial-design](skills/hmi-industrial-design/SKILL.md) reviews operator layouts. Try “Where should the reason for a stop appear? Which readings and actions should become unavailable when feedback is lost?”
- [hmi-mcp](skills/hmi-mcp/SKILL.md) guides project authoring and checks. Try “Create a two-screen counter, edit the title in a copy and compare the remaining controls and tags after reopening.”

## Tools and checks

| Tool | Purpose |
|---|---|
| `hmi_environment` | Check Python, Frida and the editor build without starting a session |
| `hmi_session_start` / `hmi_session_close` | Manage the editor lifecycle. Native design requires a session-owned editor. |
| `hmi_design` | Create, read, edit, save, save as, close or import loopback tags |
| `hmi_compile` | Request a panel or Win32 build and inspect completion and diagnostics |
| `hmi_request` | Query or wait for the original ticket without resubmitting it |
| `hmi_project_build` | Build a new SQLite copy from a compatible template |
| `hmi_cli` | Inspect resources, reuse components and operate the simulator. Run `node server.mjs call --help` for details. |

[Native operations and recovery](docs/native-design.en.md) · [Offline tests](docs/native-design.en.md#run-the-offline-tests) · [Distribution](NOTICE.md) · [Third-party notices](THIRD-PARTY.md)

## License

Our MCP, native editor adapter, Skills and examples are available under [MIT](LICENSE). The optional [Blender scripts](examples/c6/model/) use [GPL-3.0-or-later](examples/c6/model/COPYING). See the [license scope](NOTICE.md#project-licenses) for asset and third-party terms.

This independent project requires a separate vendor installation and the appropriate permissions for native editing. The results cover software simulation. No physical touchscreen, real machine or safety function was tested.
