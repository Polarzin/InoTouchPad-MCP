# C6 三维回放 · C6 feedback replay

用同次软件 PLC 的只读采样导出三维图帧，与 HMI 录制按时间对齐。回放期间不连接 PLC。\
Export 3D frames from the same software PLC recording as the HMI video. Replay runs offline without a PLC connection.

## 快速开始 · Quick start

在本目录执行。准备 Python 3.11+、npm、支持 WebGL 2 的 Edge 或 Chromium，以及 [InoProShop MCP](https://github.com/Polarzin/Inoproshop-MCP) 工作副本。把下方示例路径换成本机路径。`--public` 仅读取该副本的 `examples/c6/interface.json`。本目录单独安装 Three.js 0.180.0。\
Run here with Python 3.11+, npm, a WebGL 2 capable Edge or Chromium browser, and a checkout of [InoProShop MCP](https://github.com/Polarzin/Inoproshop-MCP). Replace the example paths below. Only `examples/c6/interface.json` is read from `--public`. Three.js 0.180.0 installs in this directory.

```powershell
npm.cmd ci --ignore-scripts
$common = @('--public', 'C:/tools/Inoproshop-MCP', '--samples', 'run/feedback.jsonl')
python -B c6_frames.py @common --fps 12 --check
python -B c6_frames.py @common --fps 12 --out run/scene
```

`--check` 校验数据和本地资源。导出时使用临时无头浏览器和仅绑定本机回环地址的服务。输出目录必须是新目录。`frames.json` 记录每帧对应的源行、采样时刻、数据年龄与有效性。\
`--check` validates inputs and local assets. Export uses a temporary headless browser and a loopback-only server. Choose a new output directory. `frames.json` maps each frame to its source line, sample time, age and validity.

## 采样与对齐 · Input and timing

- 每行 JSON 的 `t` 是严格递增的相对秒数，`values` 存 C6 接口原名字段。建议保留 48 项，场景校验其中 11 项。可用 `session` 区分运行实例。\
  Each JSONL row has a strictly increasing timestamp `t` in relative seconds and a `values` object using C6 field names. Keep all 48 fields when possible. The scene validates 11. Use `session` to distinguish runs.
- 失联时记录 `t` 和 `valid: false`。明确失联或数据超过 0.5 秒时，画面标记失效并保持最后位置。切缝以软件 PLC 确认的切割记录为准。\
  Log `t` and `valid: false` on disconnect. An invalid sample or a gap over 0.5 seconds freezes and labels the last pose. Only confirmed cuts create seams.
- 精确对齐可将 `--fps 12` 换为 `--times run/frame-times.json`。文件为升序秒数数组，从首条有效采样或更晚开始。每帧取该时刻或之前的最近采样。\
  For exact alignment, replace `--fps 12` with `--times run/frame-times.json`, a sorted JSON array of seconds starting at or after the first valid sample. Each frame uses the latest sample at or before that time.

## 亮灰金属机型 · Optional metal assembly

默认使用随附的 C6 场景。若有导出的网格，直接给命令加 `--machine run/machine.json`。以下前两步仅在重建模型时需要 Blender，建议在软件运动验证结束后执行。\
The bundled C6 scene is the default. Add `--machine run/machine.json` to use an exported mesh. Only the first two commands below require Blender. Run them after motion testing to avoid resource contention.

```powershell
blender --background --factory-startup --threads 1 --python-exit-code 1 --python ../model/assembly.py -- --blend run/C6.blend --report run/assembly.json
blender --background run/C6.blend --threads 1 --python-exit-code 1 --python ../model/export.py -- --output run/machine.json
$gray = @('--machine', 'run/machine.json', '--width', '960', '--height', '650', '--format', 'png')
python -B c6_frames.py @common @gray --check
python -B c6_frames.py @common @gray --out run/gray
```

第一步可加 `--image run/shear.png` 重新生成首页插图。两种三维场景都将位移按 3 mm/u 放大显示。HMI 读数和验收计算仍按公开接口的 1 mm/u 换算。\
Add `--image run/shear.png` to the first command to regenerate the HMI illustration. Both 3D scenes exaggerate travel at 3 mm/u. The HMI and acceptance checks use the public interface scale of 1 mm/u.

## 来源 · Attribution

随附的 [flying-shear-scene.mjs](flying-shear-scene.mjs) 和 [shear-state.mjs](shear-state.mjs) 取自 InoProShop MCP 早期本地源代码快照中的 MIT 示例。许可原文见[第三方说明](../../../THIRD-PARTY.md)。\
The two bundled modules above come from an earlier local MIT-licensed InoProShop MCP snapshot. See [third-party notices](../../../THIRD-PARTY.md) for license terms.
