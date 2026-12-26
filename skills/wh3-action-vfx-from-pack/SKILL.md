---
name: wh3-action-vfx-from-pack
description: 从《全面战争：战锤3》MOD Pack 提取单位动作、骨骼轨迹和匹配的加权角色/武器模型，在 Houdini 与沙箱 L2 中逐帧对齐枪口焰、刀光、砸地或挂骨特效；签收后安全写回动作事件。不处理纯数值、图标或角色重绑定。
---

# 用原模型检查特效是否挂在动作上

美术判断交给 `vfx-art-direction`；这里负责动作、挂点、模型与事件。默认在 Houdini 制作，通用 IR 编译/审片用 `wh3-vfx-author-preview`，目标入包用 `wh3-vfx-bake-pack`。始终走 Route A：游戏目录只读，不改 `fxc/shaders.manifest`，不部署、不启动游戏、Terry 或管理器。

## 外部源先移植 Shader

非本工作流制作的独立特效，转交 $wh3-vfx-shader-port。也可在本 Skill 实体目录执行：

    .\ExternalPort.ps1 -Source $source -Name $id -Out $newFolder -Video
    .\Shaders.ps1 list --query hl_xp_

先编译所有程序，再组装效果并从沙箱回读 L2。-ShaderOnly 仅编译；-SandboxOnly 不持久登记。默认通过检查后写入共享烘焙器的实体库，不写 MOD。只有审阅可信的自包含页面才加 -TrustHtml。检查 result.json 和同帧对照（若有）。详细格式见共享烘焙器 EXTERNAL_PORT.md。复用登记后的材质或输出 ir/，按真实动作与骨骼挂点重新对位，在模型和特效同屏的沙箱里复核。

## Houdini 原生包与完整效果审片

已有 .pack 时优先区分完整原生效果与单材质测试。用本目录的 ExternalPort.ps1 -Source $pack -Native -Inspect -Out $inventory 读取 wrappers.json。确认主键后用 -Native -Wrapper $mainKey -Video 和新 -Out 跑完整移植；多入口不猜键，不借用独立测试层的签收。交接 ir/ 与对应的 review/，查阅共享 EXTERNAL_PORT.md 的原生章节。原生程序复用引擎资源，不走 GLSL 重写。

## 原创 Shader 与预览顺序

150 项原版与本机登记的原创程序共用一个目录。先做 L1，再回读沙箱包检查 L2 的绘制、时序与遗漏。RENDERED_UNCALIBRATED 可用于日常审片，不能当作实机校准。先修复遗漏、欠采样和无可见绘制的层。

用本目录 Shaders.ps1 list --query hl_ 查看本机库。只移植有权使用的可信输入。可选的 15 个原创适配项需要自行提供匹配的供体与样例；不假设已经安装。用 template 或 panel 取材质，保留 bridge=private 和 __wh3_builtin__ 引用。挂载、网格、UV 和时序见共享烘焙器 SHADER_BRIDGE.md 与 EXTERNAL_PORT.md。

### 防闪和地表投射

挂骨火焰与落地痕迹分层。地面效果以接触时刻为准，残痕定点，禁止随动作骨骼拖动；核对动作联调片的落点。
- 连续的静态网格快照按同一 wrapper、同一材质用途设置同名 rigid_emitters[].continuous_layer，等间隔且至少三帧。编译器做三帧平滑交接。吐息和尾流使用一整个生命周期的单载体，alpha_curve 为 [[0,0.01],[1,0.99]] 时钟，不逐帧重启。瞬发雷击不标为连续层。
- 焦土、灼痕、贴地裂缝用 decal_emitters。用本目录 Shaders.ps1 ground --wrapper my_effect --name soil --texture soil_tex --size 8 --life 3 生成发射器；另加 --emissive、独立名称和纹理生成热光层。焦土使用 decal_scorch、预乘；热光使用 decal_emissive、默认直通 alpha。RGBA 四边透明，禁止低空矩形面片和旧地裂载体。空中碎石单独做。
- 审查 temporal_sampling.stability、视频闪变告警和 *_ground_0/12.png。空帧、密度脉冲、缩小贴图边缘泄漏或重复闪变先修复再签收。详细规则见共享烘焙器 VFX_STABILITY.md。


把原创刚性网格绑定到动作 wrapper。检查挂点的局部轴、偏移和跟随，核对触发前、峰值、收尾的遮挡与 shader_review，避免把画面外或地面下的特效误判为 Shader 缺失。

## 1 · 先确定动作和模型，再选挂点

下文 `$source` 为只读输入 Pack，`$unit` 为单位键，`$work` 为独立工作目录。PowerShell 7.3+ 可设置 `$ErrorActionPreference='Stop'; $PSNativeCommandUseErrorActionPreference=$true`，任一命令非零即停。不要把原包设为沙箱输出。

```powershell
if (!$env:WH3_VFX_BAKER) { throw "Set WH3_VFX_BAKER first" }
$b = $env:WH3_VFX_BAKER; $py = & "$b\resolve_python.ps1"
$s = Join-Path $skill 'scripts'  # $skill 指本 SKILL.md 所在目录
& $py "$s\inspect_pack_actions.py" --pack $source --unit $unit --out "$work\actions.json"
& $py "$s\extract_action_motion.py" --pack $source --unit $unit --anim $slot --weapon-bones $bones --unit-scale $scale --scale-source $scaleEvidence --out-dir "$work\motion"
$motion = "$work\motion\action_motion.npz"
& $py "$s\export_action_model.py" --pack $source --unit $unit --motion $motion --out-dir "$work\actor"
$model = "$work\actor\actor_model.npz"
```

从清单选槽名/编号或精确虚拟路径；多候选用 `--table`、精确动作、`--variant` 或明确的 `--wsmodel`。缩放查实际单位→变体；`$bones` 是以逗号分隔的真实骨名。没有匹配模型时说明原因，可单独交付骨架；不把替身当成原模型。独立动作也可查，但只有实际 fragment 绑定可用于回写。详见[动作及双容器](references/action-pack-chain.md)。

## 2 · 在 Houdini 用动作制作 IR

### 选原版 Shader，再绑定动作层

确定挂点后先从本 Skill 的动态共享目录查材质，不要把单位模型的材质当成特效材质。以下命令中 $s 沿用上文：

~~~powershell
$sh = Join-Path (Split-Path $s) 'Shaders.ps1'
& $sh list --query lightning
& $sh template wh2_vfx_mesh_lightning --path vfx/my_unit/arc.xml.material
~~~

将返回的对象放入 materials，按目录的 binding 绑定网格或发射器。独立试样用本 Skill 的 Shaders.ps1 panel --out 新页面.html。骨骼跟随只管 wrapper 坐标，不会使静态网格变为蒙皮宿主。需要原版宿主时保留导出的 stock_wsmodel。

```powershell
$hy = & "$b\resolve_hython.ps1"
& $hy "$s\build_action_scene.py" --motion $motion --model $model --out "$work\action.hip"
```

打开场景拖时间轴：`action_model` 是蒙皮模型，`action_guides` 是可单独显示的骨架和武器轨迹。以实际接触/开火事件与轨迹核对发力时刻；将骨局部偏移和旋转记录下来，别用武器骨原点代替枪口。以引导点/曲线做发射源，将资产和 manifest 写入标准 `$ir`，按 baker 的 authoring spec 导出。[坐标、蒙皮及四项发射器检查](references/houdini-motion-bridge.md)。

## 3 · 在同一沙箱看触发前、触发、峰值和收尾

```powershell
& $py "$b\preview_ir.py" --ir $ir --out-dir "$work\sandbox" --keep-sandbox-pack
$sandbox = "$work\sandbox\${effect}_sandbox_preview.pack"
$joint = @('--pack',$sandbox,'--wrapper',$wrapper,'--motion',$motion,'--attach-bone',$bone,'--tracking',$tracking,'--vfx-start',$start,'--vfx-end',$end,'--offset-pos',$offset,'--offset-rot',$rotation)
& $py "$s\preview_action_vfx.py" @joint --model $model --out-dir "$work\review"
```

`$effect` 为 IR 的 effect_id；`$wrapper` 为实际键。先看 L1-A/B、通用签收 JSON，再打开联调 MP4 和拼图。模型默认不盖骨线；加 `--guides true` 可叠加，省略 `--model` 是纯骨架。对比跟随与定点用同一骨名，分别传字符串 `true` / `false`。L2 的 PASS 只表示该镜头的触发和空间对位；事件 EndTime、动作混合、同步处决和实机材质只在 L3 终验。

联调 JSON 的 shader_review 按实际材质记录通路和 LRCI 绘制。RENDERED_UNCALIBRATED 可检查对位，不作发布签收。凡是 sandbox_only 都停在沙箱，不写动作事件。

## 4 · 签收后，先入特效，再写动作事件

仅在用户审过对应版本并明确指定可写工作区目标后执行。下例 `$baseline` 是特效入包前基线；`$eventBase` 是入包后、写事件前的另一份基线。两者不可互换。

```powershell
$signoff = "$work\sandbox\${effect}_preview_signoff.json"
& $py "$b\bake_from_ir.py" --ir $ir --pack $target --baseline-pack $baseline --preview-pack $sandbox --review-signoff $signoff --work-dir "$work\bake"
if ($LASTEXITCODE) { throw '烘焙未通过，停止写入' }
# $eventBase 必须是全新路径，保存当前已烘焙版本。
# --apply 会自动在 $eventBase 独占创建并核对备份。
$event = @('--pack',$target,'--baseline-pack',$eventBase,'--anim-meta',$metaPath,'--vfx-key',$wrapper,'--start',$start,'--end',$end,'--bone-index',$index,'--offset-pos',$offset,'--offset-rot',$rotation,'--tracking',$tracking,'--review',"$work\review\action_review.json")
& $py "$s\inject_anm_meta_vfx.py" @event
if ($LASTEXITCODE) { throw '事件计划未通过，停止写入' }
& $py "$s\inject_anm_meta_vfx.py" @event --apply
if ($LASTEXITCODE) { throw '动作事件写入未通过' }
& $py "$b\spec_validator.py" --pack $target --entities-only
if ($LASTEXITCODE) { throw '战斗实体检查未通过，停止交付' }
```

回读必须命中同一 EFFECT 的键、时间、骨、偏移与 tracking，以及每个松散/容器副本。交付视频、联调记录、两份基线与目标；双人处决和上下身混合明确标「混合状态仅 L3 实机可终验」。

| 症状 | 第一项检查 |
|---|---|
| 枪焰在手腕、特效在脚底或头顶 | 比较骨原点与模型实际枪口/接触面；检查骨索引、偏移所属坐标系及变体缩放。 |
| 刀光歪 90°、模型不随动作 | 用真实骨四元数叠线；核对骨顺序与逆绑定姿态，不靠交换轴或静态摆模型修正。 |
| 改了 META 却不触发 | 先读槽引用，再核对松散和每个 animpack 副本；注册 wrapper 本身不会创建触发。 |
| 切段截断、残留或偏心甩飞 | 分查事件结束、发射器/粒子寿命、infinite_life、空间和枢轴；动作切换留给实机。 |
