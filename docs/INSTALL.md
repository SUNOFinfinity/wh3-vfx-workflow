# 安装、体检与卸载

在**游戏目录之外**准备一份可写的仓库。下列命令都在仓库根目录用 PowerShell 运行，选一种安装方式即可。已有旧版时先看[升级说明](../CHANGELOG.md)。

## 选安装方式

| 场景 | 命令 |
| --- | --- |
| 首次安装五个 Skills 和基础工具 | 双击 `install.bat` |
| 在独立副本试用，不改变用户级设置 | `.\install.bat -Isolated` |
| 还要提取单位动作、检查 DB | `.\install.bat -WithActionTools` |
| 还要捕获可信 WebGL2 页面 | `.\install.bat -WithHtmlTools` |
| 隔离测试所有工具 | `.\install.bat -Isolated -WithActionTools -WithHtmlTools` |

`install.bat` 把参数传给 `install.ps1`。需要无人值守时用 `powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -Isolated`，按需追加选项。不要把仓库放在游戏、Skills 或另一套烘焙器目录里。

安装器创建或复用仓库内的 `.venv`，安装 Python 依赖，探测工具，合并根目录的 `wh3_vfx_config.json`，部署 Skills 并运行体检。正常安装写入 `$env:CODEX_HOME\skills`（未设时用 `$HOME\.codex\skills`），注册用户环境变量 `WH3_VFX_BAKER`。重启 Codex 后才会载入。保留仓库原位置，Skills 通过它调用烘焙器。

**保护已有安装**：遇到同名 Skill 默认停止；用户已登记其他烘焙器时不会自动切换。指定 `-SkillsDir` 只改变目标目录，不能替代 `-Isolated`。不要把目标指向链接或仓库源码。

## 隔离试用

在新副本运行隔离安装。它仍会使用本副本中的环境、工具和配置，五个 Skills 写到 `work/isolated-skills`，自定义目标也必须在本副本 `work/` 下。安装器退出后，在同一测试窗口中运行以下命令，让后续脚本明确使用这份副本：

~~~powershell
$env:WH3_VFX_BAKER = (Resolve-Path .\baker).Path
$env:WH3_VFX_CONFIG = (Resolve-Path .\wh3_vfx_config.json).Path
$env:WH3_VFX_CACHE_DIR = Join-Path $PWD 'work\cache'
$env:PYTHON_EXE = (Resolve-Path .\.venv\Scripts\python.exe).Path
$env:PYTHONUTF8 = '1'
& $env:PYTHON_EXE .\baker\check_registry.py --local
~~~

这些变量仅在当前窗口和其子进程中生效。隔离安装不会向正在使用的 Codex 注册 Skills。可以用[使用教程](USAGE.md)中的命令直接试跑。关闭测试窗口即可退出临时设置。

## 依赖与路径

| 用途 | 安装器处理 | 你需要提供或确认 |
| --- | --- | --- |
| 基础 | 在 `.venv` 安装 [requirements.txt](../requirements.txt) 中的 NumPy、Pillow、zstandard | Windows 10/11 x64、Python 3.10+ x64（含 venv、pip）、本机 WH3 |
| 纹理和视频 | 查找或下载 texconv、FFmpeg 到 `tools/` | 可用 `-TexconvPath`、`-FfmpegPath` 指定已有 exe |
| L2 与 Shader 移植 | 查找 ANGLE，检查 GLES3、D3D11 WARP 和编译器 | 同一发行版的 x64 `libEGL.dll`、`libGLESv2.dll`；可用 `-AngleDllDir` 指定目录，或放入 `tools/angle/` |
| 动作和 DB | `-WithActionTools` 查找或下载 RPFM CLI、WH3 schema、AssetEditor | 可指定 `-RpfmCli`、`-RpfmSchema`、`-AssetEditorDir`；后者需含 `Shared.GameFormats.dll` 和动画槽表 |
| HTML 捕获 | `-WithHtmlTools` 按锁文件安装 playwright-core，不下载浏览器 | Node.js 20+、npm、Edge；处理静态 GLSL/HLSL 不需要它们 |
| 其他 | 探测本地工具和可选库 | CSC 检查用 Node.js 18+；Houdini 场景用 `-HoudiniBinDir`；weighted4 角色用 MSVC x64 和 Windows SDK；原创供体可用 `-AuthoredDir` |

**自定义路径**：自动发现先检查 Steam 库，找不到时传 `-GameDir`（含 `Warhammer3.exe` 的目录）。指定 Python 用 `-PythonExe`，在创建新虚拟环境时生效。已安装后直接编辑根目录配置，字段见[模板](../wh3_vfx_config.example.json)。环境变量优先于 JSON，再到自动发现；JSON 的相对路径从配置文件所在目录解析。`WH3_VFX_CONFIG` 可指定另一份运行时配置。换电脑后重新创建环境，不复制别人的配置和 `.venv`。

**离线安装**：先在同平台、同 Python 版本的联网环境准备所有依赖 wheel，将它们放入 `tools/wheels/`。预置工具或指定本机路径，然后运行：

~~~powershell
.\install.bat -Isolated -SkipDownloads -Wheelhouse .\tools\wheels
~~~

`-SkipDownloads` 只停止工具下载和 npm 安装；省略 `-Wheelhouse` 时 pip 仍可能联网。离线启用 HTML 前还需按本仓库锁文件准备好本机 `node_modules/playwright-core`。

## 体检失败时

先看 `work/doctor_report.json` 的 `status`、`checks` 和 `paths`。体检在文件部署后执行；如果已安装但体检失败，改正配置后直接复查，不要为重跑体检覆盖 Skills。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
& $py .\baker\doctor.py --profile basic
# 按需增加检查：动作、静态 Shader 移植、HTML 捕获
& $py .\baker\doctor.py --profile action --port --html --json .\work\doctor_full.json
~~~

- ANGLE 能创建上下文但不能移植 GLSL：用 `--port` 实测转换，指定另一对兼容的 ANGLE DLL，不混用不同版本。
- 游戏更新后注册表或材质布局不符：运行 `check_registry.py --local`，记录失败的 Shader 名与游戏版本，暂停使用受影响的材质。
- 可选项缺失时只影响对应功能。分享体检报告前先去除个人路径。

## 卸载与恢复

~~~powershell
# 试用版
powershell -NoProfile -ExecutionPolicy Bypass -File .\uninstall.ps1 -Isolated
# 正式安装时改用下面这一条
# powershell -NoProfile -ExecutionPolicy Bypass -File .\uninstall.ps1
~~~

若曾指定 `-SkillsDir`，卸载时传相同目录。脚本仅归档标记为由当前仓库安装的 Skills，保留未标记或属于别处的同名目录。正常卸载在移除本仓库 Skills 且用户变量仍指向本仓库时清除该变量。环境、工具、配置、项目与本地 Shader 库保留。

归档位置见控制台的 `Saved previous skill`。同盘在 `work/skill-backups/`，跨盘在 Skills 目录旁的 `wh3-skill-backups/`。恢复时先卸载本版，再将所需的旧目录放回原位，恢复旧版仓库与对应的烘焙器配置，重启 Codex。确认旧版可用前保留归档。
