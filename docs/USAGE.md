# 从第一条预览到可复验的工作包

在仓库根目录的 PowerShell 运行。先完成[安装](INSTALL.md)。如果还在使用另一套工作流，先按隔离试用设置本窗口的环境变量。示例只向 `work/` 输出；每次试验用新目录，避免合并不同轮次的签收记录。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$shaders = '.\skills\wh3-vfx-author-preview\Shaders.ps1'
$port = '.\skills\wh3-vfx-shader-port\Run.ps1'
~~~

## 1. 选原生材质

~~~powershell
& $py .\baker\check_registry.py --local
powershell -NoProfile -ExecutionPolicy Bypass -File $shaders list --query water
powershell -NoProfile -ExecutionPolicy Bypass -File $shaders panel --out .\work\materials.html
~~~

用浏览器打开 `work/materials.html`，筛选目标宿主，查看槽位和参数。导出清单后，检查纹理 ID、网格、包内路径和 wrapper 键。若需带 150 个本机试样的面板，按[全量检查](VALIDATION.md)先渲染再嵌入。导出的静态面板不是实时着色预览。

`dedicated` 表示专用通路，`bridge` 表示扩展材质。`candidate` 只代表找到匹配程序；`rendered` 才表示试样确有绘制。`sandbox_only` 不可走常规发布。蒙皮、地形等必须保留对应宿主。详见[材质接入](../baker/SHADER_BRIDGE.md)。

## 2. 制作和审片

可以直接对 Codex 说：

> 用 `$wh3-vfx-author-preview` 做一圈从地面向外扩散的金色冲击波。中心先闪，碎光落后半拍。给我正侧双机位视频、雪地对照和坡面诊断，先别写 MOD。

先用附带的程序生成样例，熟悉文件交接。若已跑过 README 中的同名示例，直接查看结果。

~~~powershell
& $py .\examples\generate_smoke_ir.py --out .\work\smoke_ir
& $py .\baker\preview_ir.py --ir .\work\smoke_ir --out-dir .\work\smoke_review --keep-sandbox-pack --fps auto --width 416 --height 234 --compare-env snow_prologue
~~~

在 `work/smoke_review/` 按顺序检查：

1. `*_l1_ir_report.json` 和 `*_l1_pack_report.json`：清单、引用和二进制都通过。
2. `*_l2_preview.mp4`：看完整播放，尤其是首尾空帧、连续层交接与闪变。看 `*_l2_diag.png`、雪地对照、`*_ground_0.png` 和 `*_ground_12.png`，检查亮度、透明边与贴坡。
3. `*_preview_signoff.json` 是机器记录，仍须人工确认。`PARTIAL`、缺失层、欠采样或仅做 L1 都不能替代签收。`RENDERED_UNCALIBRATED` 表示已绘制，未对齐实机。改过 IR、程序、素材或烘焙器后要重新审片。

## 3. 让特效跟随骨骼

下面生成一根带两个骨骼的测试杆，在第 0.5 秒从杆端触发上一步的效果。它适合检查跟随和偏移，不需要提取游戏角色。

~~~powershell
& $py .\examples\generate_action_fixture.py --out .\work\rig
& $py .\skills\wh3-action-vfx-from-pack\scripts\preview_action_vfx.py `
  --pack .\work\smoke_review\smoke_golden_burst_sandbox_preview.pack --wrapper smk_smoke_golden_burst `
  --motion .\work\rig\action_motion.npz --model .\work\rig\actor_model.npz --attach-bone tip `
  --vfx-start 0.5 --vfx-end 2.5 --tracking true --camera-distance 2.8 --guides true --out-dir .\work\action
~~~

查看 `work/action/action_vfx.mp4` 和 `action_review.json`。实际项目要从有权使用的包提取**同一单位、动作和骨架**，核对时间、旋转、挂点以及跟随方式。合成测试杆不能用来签收真实动作事件。

> 用 `$wh3-action-vfx-from-pack` 从我指定的工作包提取该单位的开火动作，核对枪口骨骼。给我带参考轴和不带参考轴的同屏预览，暂不改 `.anm.meta`。

确认真实动作后，再分别授权烘焙效果和写回事件。挂接后重新检查最后那份包。见[动作流程](../skills/wh3-action-vfx-from-pack/SKILL.md)。

## 4. 移植自有 Shader

先确认源码、纹理和几何均获准使用。未知工程用 `-Inspect` 盘点，不执行附带脚本。下面的 GLSL + HLSL 样例只写沙箱，不登记到本地库：

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File $port -Check
powershell -NoProfile -ExecutionPolicy Bypass -File $port -Source .\skills\wh3-vfx-shader-port\assets\halo -Name demo_halo -Out .\work\halo_trial -Video -SandboxOnly
~~~

检查 `shader_pass.json`、`l2.json`、`result.json` 与 `review/`，分别确认编译、实际绘制和整段视频。`-ShaderOnly` 只编译。需要复用时，换新输出目录并去掉 `-SandboxOnly`，通过后登记至 `work/shader-library/external/`。首次登记会更新 IR，做候选包前用登记后的 IR 和 `--keep-sandbox-pack --fps 60` **重新出片**。

只有在安装 HTML 组件并确认页面可信、可离线执行后才使用 `-TrustHtml`。随附页面提供三个时刻的源画面对照：

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File $port -Source .\skills\wh3-vfx-shader-port\assets\lens.html -Name solar_lens -Out .\work\lens_trial -TrustHtml -SandboxOnly
~~~

打开 `work/lens_trial/comparison.html` 看形状和时间变化。源端与 L2 的背景、曝光可能不同。Three.js 静态导出、Houdini 网格、原生包 `-Native` 与限制见[输入规范](../baker/EXTERNAL_PORT.md)。供体库和自有源码互相独立；没有供体也能运行以上示例。

## 5. 从签收沙箱烘焙到新包

下面只使用第 2 步的常规效果和一个临时合成基线。先审片，确认本次使用的 IR、签收 JSON、沙箱包来自同一轮。在真实项目中换成独立只读基线、明确授权的目标与新构建目录。

~~~powershell
if (Test-Path .\work\base.pack) { throw '请换用新的测试目录' }
if (Test-Path .\work\candidate.pack) { throw '不要覆盖已有目标' }
& $py -c "import sys; sys.path.insert(0,'baker'); from pfh5 import write_standalone_pfh5; write_standalone_pfh5('work/base.pack', {'test/keep.txt':b'keep'})"
if ($LASTEXITCODE) { throw '基线生成失败' }
& $py .\baker\bake_from_ir.py --ir .\work\smoke_ir `
  --review-signoff .\work\smoke_review\smoke_golden_burst_preview_signoff.json `
  --preview-pack .\work\smoke_review\smoke_golden_burst_sandbox_preview.pack `
  --baseline-pack .\work\base.pack --pack .\work\candidate.pack --work-dir .\work\bake
if ($LASTEXITCODE) { throw '停止挂接，检查签收和回放报告' }
~~~

看 `work/bake/*_l2_parity.json` 中的资源比对、匹配帧数和像素一致性。确认旧条目仍在、目标键和宿主正确。若后续还合并了数据库或动作事件，按[成品检查](../skills/wh3-vfx-bake-pack/SKILL.md)重新验证。

**专用候选路径**：已登记原创程序仅可按条件走 `--authored-candidate`；`wh3-native-vfx/1` 导入包走 `--native-candidate`。两者都要求同次完整审片与明确授权，输出到全新的 `*.l3_candidate.pack`，不覆盖正式包。扩展原生材质不能借这两个参数转为常规发布。最终触发、天气、复杂地形和性能仍须实机验证。
