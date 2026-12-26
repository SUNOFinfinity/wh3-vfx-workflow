# 发布候选验证记录

本轮在独立仓库副本、独立虚拟环境与 `work/isolated-skills/` 下测试。Windows x64、PowerShell 5.1、Python 3.12.14；本机游戏 9.0.6.0 只读。预览使用 ANGLE GLES3 / D3D11 和 DX11 WARP。测试使用脚本生成的 IR、骨架、模型、工作包及随附的代码示例。游戏数据和本地渲染结果不随仓库分发。

## 已跑通的范围

| 检查 | 本次结果 | 能证明什么 |
| --- | --- | --- |
| 安装、升级、卸载 | 新建虚拟环境；同名冲突停止；显式升级归档；隔离卸载、经 `install.bat` 重装五个 Skills；动作 + HTML 体检通过 | 支持本地工具、离线 wheel、锁定的 npm 依赖和 Python zstandard 回退 |
| 原生注册表 | 150 个唯一键，7 个专用、143 个扩展，957 个候选引用；150 项本机声明与默认布局核对通过 | 路由、模板和本机依赖可解析；没有逐个渲染 957 个材质 |
| 扩展通路 L1 | 143 个 wrapper、564 个沙箱条目，L1-A、L1-B 通过 | IR 可编译并从 PFH5 回读 |
| 全量试样 L2 | 150/150 为 `rendered`，双机位 × 4 时相，1,200 个视图样本 | 每个 Shader 至少有一次可见绘制，未作战场色彩校准 |
| 接入台 | Edge 本地打开；筛选出 7 个专用项，查看水波参数并导出清单 | 能查找和生成 IR 输入 |
| 常规预览与烘焙 | 416×234、2 秒、60 fps；5 项资源、120 帧解码画面一致，雪地对照与 0°/12° 坡面一致，保留基线无关条目 | 样例从沙箱到候选回放一致 |
| 动作同屏 | 合成双骨测试杆跟随预览 73 帧，峰值变化 11,385 像素，无遗漏；另跑双层移植特效 73 帧 | 触发时间、挂点跟随和同屏合成可用；移植层仍为未校准 |
| 自有程序和外部移植 | 双层 GLSL/HLSL 实际绘制、登记并重新审片；原创候选 15 项资源、72 帧一致。普通烘焙即使传 `--skip-l2` 也会拒绝该样例，未生成目标包 | 覆盖本地登记、严格候选和越界拒绝。另有 15 个可选接口仅核对本地供体匹配，未全量渲染 |
| WebGL2 | 离线 Edge 对照自包含示例 0.2、0.6、1.0 秒三帧 | 能捕获源画面并对照 L2；曝光和背景有差异 |
| 原生包导入 | 从合成沙箱导入 3 层，原生候选 5 项资源、128 帧及两组坡面诊断匹配 | 验证整包回放与坡面文件复验 |
| weighted4 角色 | 环境检查与合成 HLSL 的 4 个变体编译通过 | 只验证到 `-ShaderOnly` |
| 单元回归 | 5 项战斗实体检查、6 项防闪与动作窗口检查通过 | 包括失败解码、候选保护、静止贴花、单次闪光与重复闪变 |

## 复现 150 项检查

在已配置的独立副本根目录执行。`check_registry.py` 不带 `--local` 时只校验公共索引。全量试样需要本机游戏、兼容的渲染环境和新的输出目录。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m unittest discover -s baker -p 'test_*.py' -v
if ($LASTEXITCODE) { throw '单元测试失败' }
& $py .\baker\check_registry.py --local
if ($LASTEXITCODE) { throw '检查注册表与游戏版本' }
& $py .\baker\bridge_lab.py --all-new --patch .\baker\l2_preview_inputs.json --effect public_studio --out .\work\studio_ir
if ($LASTEXITCODE) { throw '试样生成失败' }
& $py .\baker\preview_ir.py --ir .\work\studio_ir --out-dir .\work\studio_review --bridge-only
if ($LASTEXITCODE) { throw 'L1 失败' }
& $py .\baker\lrci_scan.py --studio --ir .\work\studio_ir --pack .\work\studio_review\public_studio_sandbox_preview.pack --out .\work\studio_150
if ($LASTEXITCODE) { throw '渲染中断' }
$report = Get-Content .\work\studio_150\coverage.json -Encoding UTF8 -Raw | ConvertFrom-Json
if ($report.counts.rendered -ne 150) { throw '逐项查看 coverage.json 的 status 和 reason' }
powershell -NoProfile -ExecutionPolicy Bypass -File .\skills\wh3-vfx-author-preview\Shaders.ps1 panel --samples .\work\studio_150 --out .\work\panel.html
~~~

`--bridge-only` 只生成和检查扩展通路沙箱；下一步 `--studio` 另外加载 7 个专用试样。每项以 256×144 拍摄 8 次，对照同机位空场。通过要求有实际可见绘制，且至少一个视图中有 16 个像素以上的任一通道变化达到 3/255。出现 `weak_or_empty` 或 `sample_failed` 时检查单项 JSON、时相与宿主，不以命令退出码代替总数。

[试样补丁](../baker/l2_preview_inputs.json)显式设置展示参数与纹理引用，包括为 `rigid_lava` 和 `vfx_water_wave` 重定向缺失的 DDS。水波试样抬高 1 米展示，避免把平面误当贴地载体。它们是隔离试样，不是原游戏场景。常规、动作、移植与烘焙的复现命令见[使用教程](USAGE.md)。

## 尚需验证

- **其他电脑**：干净系统上从网络自动下载解包 texconv、FFmpeg、RPFM、schema 和 AssetEditor，以及默认用户目录部署。本轮复用了已安装的外部工具，未写用户级 Skills 和环境变量。
- **真实工程**：自有 MOD 的具体模型与动作提取、Houdini 场景、真实 `.anm.meta` 写回、完整 weighted4 角色表现、第三方多通道工程适配。未运行 Assembly Kit / Terry。
- **L3 实机**：由持有授权素材的使用者确认战斗载入、技能或事件触发、动作混合与退出、不同天气下的材质色彩、遮挡、复杂地形、各画质档和多单位性能。未启动游戏，未部署候选包。
