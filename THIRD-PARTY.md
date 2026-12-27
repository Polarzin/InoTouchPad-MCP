# 第三方声明 · Third-party notices

[分发范围 / Distribution](NOTICE.md)

## 继承的代码 · Reused source

[InoProShop MCP](https://github.com/Polarzin/Inoproshop-MCP) 早期本地源代码快照中的只读发现逻辑由 [observe.py](examples/c6/observe.py) 改写。随包的 [flying-shear-scene.mjs](examples/c6/playback/flying-shear-scene.mjs) 和 [shear-state.mjs](examples/c6/playback/shear-state.mjs) 沿用该版本的三维场景和切割历史。这三项取自同一份附有 MIT 许可的本地快照，不在下方链接的公开修订中。以下声明适用于这些复用部分。

The OPC UA observer adapts code from an earlier local MIT-licensed InoProShop MCP snapshot. The two visualization modules come from the same snapshot. These three source files are absent from the public revision linked below. The notice below covers those portions. The current upstream checkout supplies the [C6 contract](https://github.com/Polarzin/Inoproshop-MCP/blob/4668d0cefe3c9dca56a40331da5e977822272ee2/examples/c6/interface.json) separately.

```text
MIT License

Copyright (c) 2026 InoProShop MCP contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 分开安装的依赖 · Separately installed dependencies

| 组件 / Component | 用途 / Use | 许可及来源 / License and source |
|---|---|---|
| Model Context Protocol TypeScript SDK | stdio MCP service | [MIT](https://github.com/modelcontextprotocol/typescript-sdk) |
| Zod | Tool input schemas | [MIT](https://github.com/colinhacks/zod) |
| Frida for Python | Local process instrumentation | [wxWindows Library Licence 3.1](https://github.com/frida/frida-python/blob/main/COPYING) |
| Pillow | Screenshots and recording | [MIT-CMU](https://pypi.org/project/pillow/11.2.1/) |
| asyncua | C6 read-only discovery and sampling | [LGPL-3.0-or-later](https://github.com/FreeOpcUa/opcua-asyncio/blob/master/pyproject.toml) |
| Three.js | Optional 3D replay | [MIT](https://github.com/mrdoob/three.js/blob/r180/LICENSE) |
| pytest | Offline tests | [MIT](https://github.com/pytest-dev/pytest) |
| FFmpeg | Optional local recording | [Build-dependent LGPL/GPL terms](https://ffmpeg.org/legal.html) |
| Blender | Optional assembly and mesh export | [License](https://www.blender.org/about/license/) · [Python API and outputs](https://www.blender.org/support/faq/) |

Node 依赖见[主锁文件](package-lock.json)和[三维回放锁文件](examples/c6/playback/package-lock.json)。Python 依赖见[原生环境](requirements.txt)、[开发环境](requirements-dev.txt)及 [C6 安装说明](examples/c6/README.md)。分发二进制或依赖副本时，另行核对具体版本、构建选项、许可文本及源码提供义务。

See the two lockfiles and the [C6 setup guide](examples/c6/README.en.md) for dependency versions. The software packages themselves are installed separately. If bundling any of them, check the actual version, build configuration, notices and source obligations.

## 建模与设计参考 · Modeling and design references

[建模脚本](examples/c6/model/)中的组装与导出调用 Blender Python API。该目录四份脚本均按 [GPL-3.0-or-later](examples/c6/model/COPYING) 提供。HMI 制作直接使用预渲染图，无需安装 Blender。

The optional assembly and export scripts use Blender's Python API. All four scripts in that directory are licensed under [GPL-3.0-or-later](examples/c6/model/COPYING). A pre-rendered image is sufficient for HMI authoring.

工业设计 Skill 独立表述设计方法，参考来源和选用原则见[设计来源](skills/hmi-industrial-design/references/sources.md)。不包含参考仓库的 Skill 正文、模板或图片。

The design Skill describes its own workflow. Its [references](skills/hmi-industrial-design/references/sources.md) identify earlier design approaches. No upstream Skill text, templates or artwork are included.
