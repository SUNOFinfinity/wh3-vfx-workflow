---
name: wh3-vfx-bake-pack
description: 用户已经审片并明确授权写入指定工作区 MOD 包时使用。核对《全面战争：战锤 3》Route-A 特效的宿主、基线与签收沙箱，逐条回读 PFH5，从成品包重绘并交接 L3 终验。
metadata:
  short-description: "按已审沙箱烘焙战锤3特效，核验战斗实体引用和成品包"
---

# 把用户审过的特效写进指定包

## 外部源先移植 Shader

非本工作流制作的独立特效，转交 $wh3-vfx-shader-port。也可在本 Skill 实体目录执行：

    .\ExternalPort.ps1 -Source $source -Name $id -Out $newFolder -Video
    .\Shaders.ps1 list --query hl_xp_

先编译所有程序，再组装效果并从沙箱回读 L2。-ShaderOnly 仅编译；-SandboxOnly 不持久登记。默认通过检查后写入共享烘焙器的实体库，不写 MOD。只有审阅可信的自包含页面才加 -TrustHtml。检查 result.json 和同帧对照（若有）。详细格式见共享烘焙器 EXTERNAL_PORT.md。若只有外部源，先转入独立沙箱审片。已有已审 IR 时不要重新移植替换签收物。用 Shaders.ps1 check 对照 IR 和沙箱；新登记仅表示材质可复用，不跳过候选与发布限制。

## Houdini 原生包与完整效果审片

已有 .pack 时优先区分完整原生效果与单材质测试。用本目录的 ExternalPort.ps1 -Source $pack -Native -Inspect -Out $inventory 读取 wrappers.json。确认主键后用 -Native -Wrapper $mainKey -Video 和新 -Out 跑完整移植；多入口不猜键，不借用独立测试层的签收。交接 ir/ 与对应的 review/，查阅共享 EXTERNAL_PORT.md 的原生章节。原生程序复用引擎资源，不走 GLSL 重写。

发现 wh3-native-vfx/1 清单，请使用专用分支，而非通用 Route-A 校验或 --authored-candidate。Shaders.ps1 check 必须匹配完整沙箱，用户审过完整视频并授权后，仅可用 bake_from_ir.py --native-candidate 配合同次 --ir、--preview-pack、--review-signoff、只读 --baseline-pack、新 --work-dir 与新 --pack 名称.l3_candidate.pack。该路径逐帧复核，保留原包；并不完成技能或动作挂接。重新出片用 preview_ir.py --native --ir $ir --out-dir $newReview。

## 原创 Shader 与预览顺序

150 项原版与本机登记的原创程序共用一个目录。先做 L1，再回读沙箱包检查 L2 的绘制、时序与遗漏。RENDERED_UNCALIBRATED 可用于日常审片，不能当作实机校准。先修复遗漏、欠采样和无可见绘制的层。

用本目录 Shaders.ps1 list --query hl_ 查看本机库。只移植有权使用的可信输入。可选的 15 个原创适配项需要自行提供匹配的供体与样例；不假设已经安装。用 template 或 panel 取材质，保留 bridge=private 和 __wh3_builtin__ 引用。挂载、网格、UV 和时序见共享烘焙器 SHADER_BRIDGE.md 与 EXTERNAL_PORT.md。

### 防闪和地表投射

原有签收不含防闪数据时重新生成预览；候选包回读重算时序，核对地表两张隔离图、时相与逐帧视频。不得跳过失败项。
- 连续的静态网格快照按同一 wrapper、同一材质用途设置同名 rigid_emitters[].continuous_layer，等间隔且至少三帧。编译器做三帧平滑交接。吐息和尾流使用一整个生命周期的单载体，alpha_curve 为 [[0,0.01],[1,0.99]] 时钟，不逐帧重启。瞬发雷击不标为连续层。
- 焦土、灼痕、贴地裂缝用 decal_emitters。用本目录 Shaders.ps1 ground --wrapper my_effect --name soil --texture soil_tex --size 8 --life 3 生成发射器；另加 --emissive、独立名称和纹理生成热光层。焦土使用 decal_scorch、预乘；热光使用 decal_emissive、默认直通 alpha。RGBA 四边透明，禁止低空矩形面片和旧地裂载体。空中碎石单独做。
- 审查 temporal_sampling.stability、视频闪变告警和 *_ground_0/12.png。空帧、密度脉冲、缩小贴图边缘泄漏或重复闪变先修复再签收。详细规则见共享烘焙器 VFX_STABILITY.md。


正式写入限制见下文。另有独立终验候选路径：用户认可审片后，全部 bridge 均为本机登记原创且已逐层出图，才可用 bake_from_ir.py --authored-candidate 配合 --review-signoff、--preview-pack、--baseline-pack、全新 --work-dir 和新建 --pack 名称.l3_candidate.pack。只读基线，复验每帧；不得借此覆盖正式 MOD。候选可作为下一项的只读基线，最后合并终验。

## 写入前的三个判定

### 先查本次实际用到的 Shader

$skill 为本 SKILL.md 所在目录。使用与制作、动作共用的动态目录。拿到已审 IR 和沙箱时先核对实际材质，再做后面的发布判定：

~~~powershell
$sh = Join-Path $skill 'Shaders.ps1'
& $sh check --ir $ir --sandbox $sandbox --out .\shader_preflight.json
if ((Get-Content .\shader_preflight.json -Raw | ConvertFrom-Json).sandbox_only.Count) { throw '有仅限沙箱的材质，停止正式写入' }
~~~

check 比较材质和关联的程序依赖、原版宿主绑定，不代替完整包校验。可用 list --query 名称片段 定位通路。7 个专用材质仍按原有条件审查，VAT 只验证几何。143 个 bridge 原版模板可走 preview_ir.py 沙箱烘焙；含 bridge 的 IR 不能进入正式写包，包括用户接受画面限制时。不要删除 bridge、改签收状态或跳过 L2 来绕过。

- **审的是哪一版？** 取同次预览的 IR、`*_preview_signoff.json` 和保留的 `*_sandbox_preview.pack`。核对 effect_id、wrapper 及两项 L1 状态。用户尚未审片、IR 已改或缺少对应沙箱时，先回 `$wh3-vfx-author-preview`。`SKIPPED_L3_ONLY` 没有 L2 视频；`PARTIAL` 必须先修复遗漏并重新出片。
- **游戏沿哪条链触发？** 从实际技能阶段、投射物 display/explosion 或 vortex 找到特效键；有 CSC 的宿主核对 `VFX_ELEMENT` 与 `host_binding.wrappers[].vfx_key`。声明 `host_csc` 后由烘焙器从基线或原版解码检查。新增 `particle_effects_tables` 分片只完成注册，不会建立玩法引用。需要改 DB 或 CSC 时，仅在已授权挂接范围内编辑并回读。
- **从哪份包重建？** 确认用户指定的是工作区目标，基线与目标为不同文件。首次写入可从现有目标创建单独的基线备份，以后只读复用。如果目标有基线之外的新改动，先解决版本差异，不要覆盖其他人的工作。游戏目录保持只读，不启动游戏、Terry 或管理器。

## 战斗载入检查：不要让空的实体特效引用进入成品

只要包内有 `db/battle_entities_tables`，就检查**全部分片和全部实体**。从同类原版实体继承 `entity_effects`，不要因为是永远飞行、没有脚步或不需要扬尘就清空它。雷霆飞艇用 `hovering_effects`，投石机用 `artillery_effects`；其他单位按实际模板选，不批量套用。悬浮类型的脚步、扬尘子槽允许为空。

共享烘焙器在宿主预检、L1-B 和候选包替换前自动检查。空值、未解析到 `battle_entity_effects_junctions_tables.key` 的键、成品中无效的非空子引用或无法解码的表都会阻止交付。按报告的分片、实体键和字段修源表再导入。解析范围是本包、声明的依赖和原版 `db.pack`；自定义依赖须能在包旁或游戏 data 中找到。解码使用 RPFM_CLI、RPFM_SCHEMA 以及 WH3_DATA_DIR。纯特效包不需要额外的实体表。

**若烘焙后又挂接动作、合并宿主或改过 DB，必须对准备交付的那一份包再执行以下检查**，不能拿沙箱或修改前的报告代替。失败就停在分发前，保留上一版；这项检查不替代整包 L1-B、L2 或实机战斗载入。

~~~powershell
$baker = $env:WH3_VFX_BAKER
$py = & "$baker\resolve_python.ps1"
& $py "$baker\spec_validator.py" --pack $target --entities-only --json-out "$build\battle_entities.json"
if ($LASTEXITCODE) { throw '战斗实体引用未通过，停止交付' }
~~~

## 从签收记录复用镜头，而不是重新猜参数

下例可在任意工作目录运行；确认 `WH3_VFX_BAKER` 指向发布仓库下的 baker。首次使用或换环境先体检。下例中的文件变量对应上面已核对的 IR、签收 JSON、沙箱、目标、基线及独立输出目录：

```powershell
$baker = $env:WH3_VFX_BAKER
$py = & "$baker\resolve_python.ps1"
& $py "$baker\doctor.py"
if ($LASTEXITCODE) { throw '先修复 doctor 报出的必需项' }
& $py "$baker\bake_from_ir.py" --ir $ir --pack $target --baseline-pack $baseline --preview-pack $sandbox --review-signoff $signoff --work-dir $build
if ($LASTEXITCODE) { throw '烘焙未通过，停止后续挂接和交付' }
```

旧签收若没有 l2_recipe 或完整采样证据，重新出片。不要用 L3 别名测试包、--skip-l2 或仅有抽帧的记录替代。

1. **替换前**：候选包须通过 L1-A、逐条资源比对、L1-B 和逐帧 L2 复验。查看 *_l2_parity.json 的 status、assets_equal、matched_video_frames、pixel_equal。失败不替换目标，先修复原因。
2. **替换时**：核对当前版本；已有目标按其最新内容合并，备份到旁边的 backups/。若有并发写入、同路径内容冲突或重复注册，停止并核对授权和版本。
3. **交付**：给出目标、恢复基线、实际宿主键、写入条目数与回读证据。真实战场中的触发、天气、复杂地形或多单位并发仍需 L3。
