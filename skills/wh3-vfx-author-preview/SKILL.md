---
name: wh3-vfx-author-preview
description: 制作、修改或审片《全面战争：战锤 3》Route-A 战斗特效时使用。从标准 IR 编译独立沙箱包，回读生成 L2 视频、诊断图和签收记录；不写目标 MOD 包。
metadata:
  short-description: "战锤3特效制作、沙箱预览与审片"
---

# 从沙箱回读用户要审的特效

把“效果怎么做”和“写进哪个 MOD”分开。本阶段只在独立工作目录生成 IR、沙箱包和预览；游戏目录和目标 MOD 保持只读，不启动 Terry、游戏或管理器。特效风格由需求决定。

## 外部源先移植 Shader

非本工作流制作的独立特效，转交 $wh3-vfx-shader-port。也可在本 Skill 实体目录执行：

    .\ExternalPort.ps1 -Source $source -Name $id -Out $newFolder -Video
    .\Shaders.ps1 list --query hl_xp_

先编译所有程序，再组装效果并从沙箱回读 L2。-ShaderOnly 仅编译；-SandboxOnly 不持久登记。默认通过检查后写入共享烘焙器的实体库，不写 MOD。只有审阅可信的自包含页面才加 -TrustHtml。检查 result.json 和同帧对照（若有）。详细格式见共享烘焙器 EXTERNAL_PORT.md。把输出 ir/ 作为制作起点，补全场景时序、宿主和地面贴花；修改后重新运行 preview_ir.py。

## Houdini 原生包与完整效果审片

已有 .pack 时优先区分完整原生效果与单材质测试。用本目录的 ExternalPort.ps1 -Source $pack -Native -Inspect -Out $inventory 读取 wrappers.json。确认主键后用 -Native -Wrapper $mainKey -Video 和新 -Out 跑完整移植；多入口不猜键，不借用独立测试层的签收。交接 ir/ 与对应的 review/，查阅共享 EXTERNAL_PORT.md 的原生章节。原生程序复用引擎资源，不走 GLSL 重写。

## 原创 Shader 与预览顺序

150 项原版与本机登记的原创程序共用一个目录。先做 L1，再回读沙箱包检查 L2 的绘制、时序与遗漏。RENDERED_UNCALIBRATED 可用于日常审片，不能当作实机校准。先修复遗漏、欠采样和无可见绘制的层。

用本目录 Shaders.ps1 list --query hl_ 查看本机库。只移植有权使用的可信输入。可选的 15 个原创适配项需要自行提供匹配的供体与样例；不假设已经安装。用 template 或 panel 取材质，保留 bridge=private 和 __wh3_builtin__ 引用。挂载、网格、UV 和时序见共享烘焙器 SHADER_BRIDGE.md 与 EXTERNAL_PORT.md。

### 防闪和地表投射

优先以 --fps auto 审片。保留沙箱及地表隔离图，核对远景、贴地镜头、峰值、衰减和坡面。
- 连续的静态网格快照按同一 wrapper、同一材质用途设置同名 rigid_emitters[].continuous_layer，等间隔且至少三帧。编译器做三帧平滑交接。吐息和尾流使用一整个生命周期的单载体，alpha_curve 为 [[0,0.01],[1,0.99]] 时钟，不逐帧重启。瞬发雷击不标为连续层。
- 焦土、灼痕、贴地裂缝用 decal_emitters。用本目录 Shaders.ps1 ground --wrapper my_effect --name soil --texture soil_tex --size 8 --life 3 生成发射器；另加 --emissive、独立名称和纹理生成热光层。焦土使用 decal_scorch、预乘；热光使用 decal_emissive、默认直通 alpha。RGBA 四边透明，禁止低空矩形面片和旧地裂载体。空中碎石单独做。
- 审查 temporal_sampling.stability、视频闪变告警和 *_ground_0/12.png。空帧、密度脉冲、缩小贴图边缘泄漏或重复闪变先修复再签收。详细规则见共享烘焙器 VFX_STABILITY.md。


单独检查各个 WSModel 的 lrci.authored、visible_draws 和峰值，并看双机位成片。原创试样只验证材质，实际效果需回读自己的时序。已审本机登记原创可交给烘焙流程生成独立终验候选，不作正式签收。

## 做出可审的预览

### 从原版目录选材质

先在动态共享目录按宿主、用途和预览能力筛选。不默认只用旧的七种。$skill 为本 SKILL.md 所在目录，所有输出都放在项目的新路径。

~~~powershell
$sh = Join-Path $skill 'Shaders.ps1'
& $sh list --route mesh --query lightning
& $sh panel --out .\Shader接入台.html
& $sh template wh3_vfx_basic_mesh --path vfx/my_effect/core.xml.material --out .\core.json
~~~

panel 可调整参数、贴图后导出；template 只取材质对象，合入 materials 并给每个实例唯一包内路径。7 个专用材质沿用各自字段，不加 bridge。143 个原版扩展模板使用 bridge=vanilla，导出的试样 IR 含示例宿主，不能覆盖已有设计。mesh 用 meshes.material_id；weighted、terrain 保留 stock_wsmodel；particle、decal 走 particle_emitters.custom_material_id 和真实 render_pass。缺图按槽补齐，VAT 需自己的三张图集。细节见 baker 的 SHADER_BRIDGE.md。

1. 先定触发宿主、挂点、尺度、持续时间和主要观察机位。按用途选择天柱/漩涡、弹道、爆炸/冲击波、循环光环或流体/破碎原型。用 Houdini 或程序生成 IR；字段查 baker 的 `manifest.schema.json`，采样、坐标、材质和原版依据查同目录 `WH3_VFX_AUTHORING_SPEC.md`。
2. 下例可在任意工作目录运行；确认 `WH3_VFX_BAKER` 指向发布仓库下的 baker。首次使用或环境变化先体检，再编译到独立的输出目录：

```powershell
$baker = $env:WH3_VFX_BAKER
$py = & "$baker\resolve_python.ps1"
& $py "$baker\doctor.py"
if ($LASTEXITCODE) { throw '先修复 doctor 报出的必需项' }
& $py "$baker\preview_ir.py" --ir $ir --out-dir $preview --keep-sandbox-pack --env daylight --cam-mode auto --supersample 2 --fps auto
```

3. 审片依据必须来自同一份沙箱的回读：L1-A 验 IR，L1-B 验包；L2 产出 MP4、双视角时相图、Raw/Bloom/合成诊断图及 `*_preview_signoff.json`。打开成片和关键帧，检查出场、峰值、收尾与镜头遮挡；循环效果还要看首尾衔接。若有遗漏，以签收 JSON 的 `l2_preview_status` 和 `omissions` 为准。

检查签收 JSON 的 material_routes 和 lrci。candidate 只是静态匹配，RENDERED_UNCALIBRATED 表示沙箱有绘制证据但未实机校准。没有 L2 实现的层可用 --bridge-only 单独检查引用，不能据此签收画面。仅限沙箱的材质不得提交正式写包。

## 针对缺陷选检查

| 观察到的问题 | 先查什么 |
|---|---|
| 流光遮罩失效、流向反了 | `wh_vfx_mesh_vertex_anim` 的全局遮罩取 **R**；三层纹理分别按通道权重采样。检查 UV.y、scroll 方向和线性 coverage。 |
| 软粒子发黑、贴花有框或翻页不动 | 区分粒子 shader 的显式 alpha 转换与网格纹理 alpha；检查预乘方式、压缩后 mip 边缘。静态选格是 `vs_cell_texture`，动画翻页是 `vs_animated_texture`。 |
| 主形拉远被裁、贴地层悬空或火星拉成针 | 查量化后 bbox、pivot、CullDistances 与拉伸 cap；用 `--slope-deg 18` 看贴合，分别试 `ground` 和 `beam` 机位。 |
| 白爆或跨环境观感不稳 | 拆看 Raw、Bloom、最终图；用 `--compare-env snow_prologue chaos_arbaal dark_forge middenheim` 在同一包、时相和机位对照。`daylight/dusk` 是工作室曝光。 |
| VAT 主体未出现在最终画面 | 分清三张二维 float4 VAT 与三维 half4 流场。核对 `*_vat_geometry.png` 首/中/末帧、bbox 和 UV；几何通过不能替代延迟材质受光验收。 |

已有宿主 CSC 时，可在 wrapper 声明 `host_csc` 并用 `--host-pack` 指定只读基线。需要人工 L3 测试包时才加 `--l3-sandbox`；`--l3-only` 会跳过 L2 视频。

交付可打开的 MP4、时相图、诊断图、签收 JSON 及对应的 `*_sandbox_preview.pack`。L1 有错先修 IR；L2 为 `PARTIAL` 时，先定位遗漏并修复，不将未绘制层当成实机验收。无仅限沙箱的材质、用户认可预览并明确指定写入目标后，再交给 `$wh3-vfx-bake-pack`。
