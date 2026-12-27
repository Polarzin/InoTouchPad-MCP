# 许可与使用范围 · Licensing and use

[中文首页](README.md) · [English home](README.en.md) · [第三方声明 / Third-party notices](THIRD-PARTY.md)

## 项目许可

| 范围 | 适用许可 |
|---|---|
| 自有 MCP 和原厂编辑器适配代码、两份 Skill、文档、示例及原创演示素材 | [MIT](LICENSE)。两份 Skill 各自附有许可文本，单独复制时请保留 |
| [C6 建模目录](examples/c6/model/)下的四个 Blender Python 脚本 | [GPL-3.0-or-later](examples/c6/model/COPYING)，可选用 GPL 第 3 版或其后版本。预渲染的原创设备图随 MIT 示例提供 |
| 复用源码与外部软件 | [第三方声明](THIRD-PARTY.md)列有原始署名和条款。原厂软件、商标和第三方材料的权利仍归各自权利人 |

## 使用原厂编辑器

本项目由第三方独立开发。InoTouchPad、InoProShop、CODESYS 等名称仅用来说明兼容对象，不代表厂商背书。项目许可仅覆盖我们有权授权的内容，不授予任何厂商软件使用权。

- **使用者**自行安装并取得适用的原厂软件授权与工程访问权限。已验证环境为 Windows 中文版 InoTouchPad V1R7C01SPC6。适配器借助 Frida，在本机编辑器和模拟器进程内访问 Qt 对象和事件，部分编辑器操作依赖特定版本的内部偏移。运行前，请核对软件协议、保密约定和本机政策允许这种自动化方式。对受保护的工程，仅在原厂界面完成验证。切勿向助手提交密码、密钥或授权文件。
- **维护者与再分发者**应核实自己提供的代码和素材的来源及分发权，保留适用的许可和署名。使用者取得的安装或运行许可不会自动授予其他人分发权。
- **分发范围**不含原厂程序、DLL、图库、手册、授权文件、工程、运行数据库、依赖发行包或现场数据。案例动图展示自制界面在原厂 PC 运行时的效果和同次软件 PLC 采样回放。
- **本地资料**可能包含工程名称、连接信息、机器路径或厂商资源。请在本地保管工程、模板、会话回执、导出文件、日志和截图。提交问题时仅提供脱敏后的最小复现步骤。

## Project licenses

| Material | License |
|---|---|
| Our MCP and editor adapter code, both Skills, documentation, examples and original demo assets | [MIT](LICENSE). Each Skill includes a copy of the license. Keep it when copying a Skill separately. |
| The four optional Blender Python scripts in [the C6 model directory](examples/c6/model/) | [GPL-3.0-or-later](examples/c6/model/COPYING). You may use version 3 or any later version. Our pre-rendered machine image is part of the MIT example. |
| Reused source and external software | See [third-party notices](THIRD-PARTY.md) for credits and terms. Rights in vendor software, trademarks and third-party materials remain with their owners. |

## Working with the vendor editor

This is an independent project. Product names identify compatibility targets. No vendor endorsement is implied. The project licenses cover only material we can license. They grant no rights to vendor software.

- **Users** must obtain the appropriate software license and permission to work on each project. We tested the Chinese edition of InoTouchPad V1R7C01SPC6 on Windows. The adapter uses Frida to access Qt objects and events inside the local editor and simulator. Some editor operations depend on build-specific internal offsets. Check that your software agreement, confidentiality obligations and local policies allow this form of automation. Authenticate protected projects only in the vendor interface. Keep passwords, keys and license files out of the assistant.
- **Maintainers and redistributors** must check the provenance and distribution rights of the code and materials they supply and preserve applicable licenses and credits. A user's installation or runtime license does not automatically grant others distribution rights.
- **Distribution** excludes vendor programs, DLLs, galleries, manuals, activation files, native projects, runtime databases, dependency distributions and production data. Demo GIFs show our synthetic screens in the PC runtime alongside a replay of the same software PLC samples.
- **Local files** can contain project names, connection details, paths or vendor material. Keep projects, templates, session receipts, exports, logs and screenshots local. Share only sanitized, minimal reproductions.
