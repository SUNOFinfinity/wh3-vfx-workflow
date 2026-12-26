# Shader Bridge · 材质接入与沙箱烘焙

在 baker 目录打开 PowerShell，使用新工作目录。在使用者本人安装的 WH3 上读取材质、默认值、纹理和程序。本仓库的注册表只保存路由、参数类型、槽名和包内引用等索引信息。检查注册表用 `python check_registry.py`；加 `--local` 再核对本机的声明和默认材质布局。

## 原创程序与 L2 日常预览

- 从自己的 HLSL、GLSL 或可信 WebGL2 页面开始，见[外部移植](EXTERNAL_PORT.md)。成功登记的程序在本机 work/shader-library/external/。用 `Shaders.ps1 list --query hl_xp_` 查询，`template` 生成私有材质。需要同一源工程中的纹理和几何才能复现完整效果。
- 另有 15 个可选的原有接口：设置 WH3_AUTHORED_DIR 指向本人有权使用的库。按 `<程序名>/donor.pack` 查找；无供体不列为已安装。启用后核对材质声明、像素程序变体和依赖。仅用可信库；对无权分发的文件不要提交或分享。工作流不会往此目录写入。
- 对具备完整配套数据的程序，用 `Shaders.ps1 example 程序名 --out 新目录` 生成试样。四个基础接口需要 shapes/ 下相匹配的 NPZ，另外 11 项需各自的 sample.json 和 sample.npz。参数语义见 authored_programs.py 和 ub_programs.py。光带、云盒、双 UV、贴图切片和实例时钟不能仅凭名称互换。未随库提供试样时，使用自己的网格和 IR。
- 本机已登记程序使用 `bridge=private`、`__wh3_builtin__/` 引用。若用户已看过完整视频并授权，仅可用 `bake_from_ir.py --authored-candidate` 配合同次 `--review-signoff`、`--preview-pack`、`--ir`、只读 `--baseline-pack`、新 `--work-dir` 与新 `--pack 名称.l3_candidate.pack`。每个相关网格须有匹配的 DX11 实际绘制和完整回放证据。这是实机终验候选，不是发布许可。原版扩展 bridge 与未登记供体不能借此写入。

## 选材质，生成 IR

~~~powershell
$py = & .\resolve_python.ps1
$work = Join-Path $env:TEMP ('WH3_shader_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
& $py .\bridge_panel.py --out "$work\接入台.html"
& $py .\shader_bridge.py list --route mesh --query brightness
& $py .\shader_bridge.py describe wh3_vfx_basic_mesh
~~~

打开接入台，改数值或 DDS 路径，导出 manifest.json 到空的 $work\ir 目录。浏览器下载重名文件时请保持文件名为 manifest.json。也可跳过网页用下一条命令生成，不要两者同时覆盖：

~~~powershell
& $py .\bridge_lab.py --shader wh3_vfx_basic_mesh wh3_vfx_custom_basic --effect sb_swirl --out "$work\ir"
if ($LASTEXITCODE) { throw '未生成 IR' }
& $py .\preview_ir.py --ir "$work\ir" --out-dir "$work\inspect" --bridge-only
if ($LASTEXITCODE) { throw '检查 L1 报告与缺失的资源路径' }
~~~

读取 *_l1_ir_report.json、*_l1_pack_report.json、*_preview_signoff.json 和 *_sandbox_preview.pack。--bridge-only 只审计二进制和引用，报告 SKIPPED_BRIDGE_ONLY，不生成容易误读的空镜头。需要查看混合场景时改用 --keep-sandbox-pack --fps auto；没有对应 L2 着色实现的层会被记录为 omissions，整片 PARTIAL。不得据此判定实机颜色、蒙皮或接地合格。bake_from_ir.py 对含 bridge 字段的 IR 一律拒绝发布，包括 --skip-l2。原有七条专用通路沿用原接口，不加 bridge。

## 嵌入自己的 IR

把导出的材质对象放入 materials，使用独立的 vfx/...xml.material 路径。bridge 为 vanilla 时，使用注册表选定的真实材质，不合并同一 Shader 下不同实例的槽位。stock_material 可改成 describe 列表中的同 Shader 实例。parameters 的标量、向量、布尔值使用 JSON 原生类型；texture_slots 取纹理 ID 或包内 DDS。重名纹理槽按原顺序标为 slot、slot#2 等。数组和场景输入保留原值。

- 普通网格可通过 meshes.*.material_id 走自建静态 RMV2，或保留原版宿主。
- 原版宿主使用 stock_wsmodel、wsmodel_pack_path、material_id 三个字段。仅替换引用目标材质的节点，保留原始几何、部件与 LOD。蒙皮和场景类必须走此路；不会为其凭空生成骨骼、动作或实时地形输入。
- 粒子和自定义贴花通过 particle_emitters.*.custom_material_id 挂接 ps_custom_shader；以导出的 render_pass 为准，三档质量需一致。生成的发射器是接线样例，不复制原版整个动作特效。
- rigid_lava 与 vfx_water_wave 的默认材质各有一张无法解析的 DDS。用 --patch 文件显式重定向。文件是以 Shader 名为键、以 parameters / texture_slots / sort_override 为值的对象。避免把测试替代图误当原作。

## 原创 Shader 来源包

~~~powershell
& $py .\shader_bridge.py discover --pack $source --out "$work\private"
if ($LASTEXITCODE) { throw '没有合格的独立像素入口，查看拒绝原因' }
~~~

生成 discovery.json、materials.json 和仅含依赖的 donor.pack。将 donor.pack 放在自己的 IR 目录，把 materials.json 的条目合到 manifest.json 的 materials 下，用对应 material_id 绑定网格。加入接入台时用 bridge_panel.py --private-ir <该 IR 目录> --out <新页面路径>。页面只导出原创材质对象，不携带二进制文件。

支持 D 类输入：已编译、单个 SM5 延迟透明 Technique、原生静态 vs40_main、复用已知原版源标识的独立 PS 入口。按本机清单和原始宏序列复算每个必需变体的资源地址，检查输出签名。只取私有材质、独立声明、所需程序与私有 DDS；不运行来源代码、不复制特效事件和原版覆盖。原版键覆盖、缺少变体、未知源标识、非匹配阶段不进入本通路。原始 HLSL 的编译与游戏端新源注册仍属于上游，不在这里猜测地址。

## LRCI · 从实际沙箱包自动渲染

接入台选「L2 程序匹配」筛选能识别的程序。候选检查针对着色器和默认材质，不代表任意宿主能画出来。只想看一个模板时，一次导出一个 IR。用上面的 $work 和 $py：

~~~powershell
& $py .\bridge_lab.py --shader wh3_vfx_basic_mesh --effect sb_swirl_dx --out "$work\dx_ir"
& $py .\preview_ir.py --ir "$work\dx_ir" --out-dir "$work\dx_preview" --keep-sandbox-pack --fps auto
~~~

对自己的 IR 直接运行第二行。只用可信的本地程序包：L1 只做检查；L2 在本机 D3D11 WARP 执行通过筛选的 SM5 字节码。离线沙箱指独立包和输出目录，不是恶意代码隔离环境。没有游戏进程、DLL 注入或正式包写入。

- 输出中的 lrci 按 WSModel 记录真实材质路径、VS/PS 来源、参数字节、贴图槽、绘制次数及有正 HDR 输出的次数。visible_draws 测量的是经过深度测试的独立层，不能证明叠完所有层后仍然醒目。
- RENDERED_UNCALIBRATED：各请求环境均有对应的渲染证据，尚未校准。PARTIAL：检查 omissions、shader_bridge 与对应模型。SKIPPED_BRIDGE_ONLY：只做了 L1。三者都不允许发布。
- 150 个原版程序接入共享 L2。原有专用材质仍走专用字段，私有 PS 仍受原有白名单和字节码限制。扩展通路仅允许登记的原版 shader 与原版程序。用所选主通道的原始 DXBC 像素程序；不是逐项重放引擎所有 pass、宏排列和顶点程序。
- 透明、G-buffer、延迟不透明、折射、全分辨率透明粒子和贴花使用各自输入。蒙皮看绑定姿态；VAT 需要位置、法线、UV 三张有效图集。粒子用模拟发射器、单粒子透明度矩和离散图集帧；贴花使用平面地表法线。照明、阴影、雾、地形和群体交叠与实机有差异。逐项看 report.approximations、variant 和 omissions_other_passes。PS 未使用的附加通道不做发布背书。
- 带 LRCI 原版扩展层的结果仍限沙箱。调试时先看实际 IR 的 omissions、可见帧和相机；初始材质全黑、缺图、出画、超出深度或依赖特定环境都可能没有输出。屏幕空间 PS 比对请统一分辨率，使用 --supersample 1。

批量重建候选清单并按单个原版宿主检查：

~~~powershell
& $py .\bridge_lab.py --all-new --patch .\l2_preview_inputs.json --effect sb_inventory --out "$work\batch"
& $py .\preview_ir.py --ir "$work\batch" --out-dir "$work\inventory" --bridge-only
& $py .\lrci_scan.py --studio --ir "$work\batch" --pack "$work\inventory\sb_inventory_sandbox_preview.pack" --out "$work\rendered"
& $py .\bridge_panel.py --samples "$work\rendered" --out "$work\L2.html"
~~~

只运行 lrci_scan.py --out 新目录 会筛选程序，不渲染。附带配套的 bridge_lab IR 和沙箱包才会逐项采样，保留 coverage.json 与双机位图。blocked 是不满足当前适配条件，sample_failed 是通过静态筛选但没有取得出图证据。

--studio 先核对 IR 对应的实际包；143 个独立 wrapper 加 7 个原版专用材质（借用独立发射器，不声称回读了 7 个专用 IR）。仅在样片里按包围盒调整取景与尺寸，折射使用棋盘背景。每个程序两个机位各四个时刻；rendered 需要有独立层输出，且至少一帧相对同机位同时刻空场有 16 个以上像素的通道变化达到 3/255。weak_or_empty 需要另看宿主和参数。这是可见性检查，不能用作实机校准。可加 --only 后跟程序名抽查。

四个技能的 Shaders.ps1 panel --samples 样片目录 --out 新文件.html 都可以嵌入固定样片。l2_preview_inputs.json 只用于显式选择的独立样片：2 份补全缺图，6 份更改遮罩、贴图或材质参数。面板用“载入预览参数”选择这些输入，“还原”改回原值。修改材质后需重新渲染。五个图集模板采用原版分格和演示帧率，不复刻原始发射器时序。

## 扩展与维护

bridge_index.py --catalog <原版图谱 catalog 目录> --out <新注册表路径> 读取扫描器生成的 SQLite、汇总和 CSV，再从本机取实际模板，生成 shader_registry.json。安装版本依据 WH3 9.0.6.0。游戏更新后先重建原版索引和临时注册表，比较条目变化及缺失资源，再替换本目录注册表并重启相关 Python 进程。

新 PS 符合现有输入约定时无需按名称添加分支。需要扩展环境输入时，先在 lrci.py 中补齐依赖和校验，再用真实包对比。已校准的通路可迁入专用接口，重新生成注册表。
