---
name: wh3-vfx-shader-port
description: 将未按战锤3制作流程创作的外部特效先做 Shader 提取、移植、编译和注册，再烘焙特效并在 L2 回读。适用于独立 WebGL2 页面、Three.js 材质、GLSL ES、HLSL、Houdini 导出的静态网格特效，或要求先烘焙 Shader 再烘焙效果的任务。不直接写入 MOD。
---

# 外部特效：先移植 Shader，再烘焙效果

在本 Skill 的实体目录运行 Run.ps1。共享烘焙器由 WH3_VFX_BAKER 指定；在发布仓库中也可直接使用同仓库的 baker。先读烘焙器下的 EXTERNAL_PORT.md 选择入口和约束。只处理用户有权移植的源。

1. 运行 .\Run.ps1 -Check。查找真正的绘制程序、贴图、几何和时间轴。目录来源不明时先用 -Inspect，只做盘点。视频、截图是参考，不能从中提取程序。专用多通道工程必须另备授权的宿主适配器。
2. 给项目分配小写英文标识和全新输出目录。已有材质用 shader 指定。缺少几何时可用 -ShaderOnly 单独测试编译。HTML 只有审阅确认可信、自包含并获准执行才加 -TrustHtml，否则索取静态导出。禁止执行来源工程附带的任意脚本。
3. 完整任务默认跑一次 .\Run.ps1 -Source $source -Name $id -Out $out -Video。先核验 shader_pass.json 和反射，再看 ir/、audit/、l2.json、review/。仅试验或不许登记时加 -SandboxOnly。发生 BLOCKED 时读 result.json，按报错修复，不要跳过 L2、换成近似模板或贴一张参考帧冒充移植。
4. 比较 comparison.html 的源与 L2 同时刻画面，检查亮度、形状、层序、透明边缘、节奏和闪烁；没有时间参考就明确缺口。抽帧不代替全程视频。报告每个程序的新建、复用或阻塞情况、实际绘制、IR 位置以及还要适配的宿主。
5. 新程序通过沙箱验证后由烘焙器写入实体共享库。用 .\Shaders.ps1 list --query hl_xp_ 查找。将 IR 交回制作、动作、弹效或烘焙工作流；挂点、轨迹、命中分支和签收仍需在相应流程完成。首次登记后若要做原创候选，从更新的 IR 重新用 preview_ir.py --keep-sandbox-pack --fps 60 审片。登记不等于批准写入游戏；不得自行部署或覆盖 MOD。

## Houdini 原生包与完整效果审片

已有 .pack 时优先区分完整原生效果与单材质测试。用本目录的 Run.ps1 -Source $pack -Native -Inspect -Out $inventory 读取 wrappers.json。确认主键后用 -Native -Wrapper $mainKey -Video 和新 -Out 跑完整移植；多入口不猜键，不借用独立测试层的签收。交接 ir/ 与对应的 review/，查阅共享 EXTERNAL_PORT.md 的原生章节。原生程序复用引擎资源，不走 GLSL 重写。

发现 wh3-native-vfx/1 清单，请使用专用分支，而非通用 Route-A 校验或 --authored-candidate。Shaders.ps1 check 必须匹配完整沙箱，用户审过完整视频并授权后，仅可用 bake_from_ir.py --native-candidate 配合同次 --ir、--preview-pack、--review-signoff、只读 --baseline-pack、新 --work-dir 与新 --pack 名称.l3_candidate.pack。该路径逐帧复核，保留原包；并不完成技能或动作挂接。重新出片用 preview_ir.py --native --ir $ir --out-dir $newReview。

## 四权重角色材质（独立沙箱）

处理 weighted4_character 不透明角色绑定模型时，先读共享烘焙器 character_port/CHARACTER.md。使用 .\Run.ps1 -Character -Check，再用 .\Run.ps1 -Character -Source $src -Out $new -Video。$src 为带 character.json 的已审阅导出目录，入口支持 -Inspect 与 -ShaderOnly。角色分支不套用静态 VFX 网格、库注册或候选发布流程。区分 G-buffer 测试光照、UI 离屏绘制与战场实机，未授权不部署。

## 随附样例

- assets\halo：不启动浏览器，包含 GLSL 与 HLSL 两个程序。
- assets\lens.html：可信的自包含 WebGL2 示例，提供 renderAt(seconds) 和三帧对照。使用 -Name solar_lens -TrustHtml。用全新的 -Out，测试时可加 -SandboxOnly。
