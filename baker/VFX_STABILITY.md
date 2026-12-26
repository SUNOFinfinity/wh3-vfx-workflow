# 连续特效与贴地特效

四个工作流使用同一份 WH3_VFX_BAKER。运行 Shaders.ps1 check --ir 项目目录 --sandbox 已编译沙箱.pack 可核对已烘焙时序、贴花和材质。变更 IR 或升级烘焙器后重新走 preview_ir.py --keep-sandbox-pack --fps auto，原签收不能证明新代码的结果。

## 烟雾、吐息与闪光
- 单发、单粒子窗口独立于粒子可见寿命。普通窗口上限 75 ms，短粒子优先避免到期重发。真实瞬发不要加 continuous_layer。很短的连续片段改用一整个生命周期的图集，或在入场前留出预滚时间。
- hl_ub_breath_r2 和 hl_ub_wake_r2 的实例 alpha 是图集时钟，分别适配 109 和 72 帧配套数据。每段用一个载体、alpha_curve=[[0,0.01],[1,0.99]]。不可把不相容的数据直接改名套用。
- 对按顺序播放、等间隔的静态网格快照，在各 rigid_emitters 元素写同名 continuous_layer，例如 "plume_left"。不同 wrapper、不同用途分开。hl_sf9_volume_r2 与 hl_sf9_flux_r2 的短帧序列也识别前缀_fNNN_后缀。至少三张；透明度使用三帧余弦权重，保留每张的峰值及采样中心，不能叠加骨骼运动或把时钟当覆盖率。逐帧的旧着色器无法靠透明度交接，必须迁移到支持权重的版本。
- 仅短时高亮不是故障。视频检查针对连续往返的大面积突变；告警位置在 telemetry.stability.flash_frames，按视频零基帧号看前后两帧。合法连击也可能触发，需核实，不要隐藏发射器换取通过。

## 接触地面
固定贴花按时间单次发射，去除拖尾供体的 SpawnSpacing，同时开启 ParticlesSpawnOnTerrain（出生贴地）和 ParticlesFollowTerrain（后续贴地）。旧包中的单粒子地贴带非零距离间距时，静止 L2 不再假定它已经发射；请用当前烘焙器重新生成。移动拖尾不属于这个固定贴花通路。
在任一工作流目录使用 Shaders.ps1 ground --wrapper fx --name ash --texture soil --size 8 --life 3 --offset 1 0 2，输出一个发射器对象，加入 decal_emitters。--size 是边长（米）；半径动画沿用既有 radius_curve 字段。地面与热光分层，不复制低空大平面或旧的动态地表壳。保留独立立体碎石。
- 焦土贴图：usage=decal_scorch，premultiply_alpha=true，输入直通 RGBA；着色器使用预乘、保留光照。发光层另用 --emissive，usage=decal_emissive，默认不预乘。两者都用 BC7_UNORM_SRGB、非平铺，建议 2048×2048。源图每边至少留短边的 1/128 透明边，向内做不规则羽化，不能烘焙底色。编译器会处理缩小后边界仍有颜色的 BC7 块；2×2 和 1×1 无内部像素，使用透明尾级。
- 每个贴花重置模板缩放、透明度、随机运动，统一三个画质档并开启贴地。动作、投射物联调仍应分别确认挂点、定点和跟随方式。
- L2 使用包内实际 BC7 各级纹理。主镜头之外，*_ground_0.png / *_ground_12.png 隔离地表，在最多六个峰值时刻拍摄。检查边缘、贴坡和是否可见。候选回放比较两张图和对应遥测。

## 检查范围
temporal_sampling.stability 按 30/60/120/144 Hz、四个相位和补充子帧检查连续层的合计权重与 over 覆盖率；这些是曲线采样，不是四次 GPU 实机渲染。内部空点或显著周期性下陷会阻止签收。L2 视频在选定帧率额外检查两个镜头的屏幕亮度。坡面是受控测试，未模拟任意真实地形或真实帧调度。原创 Shader 仍须遵循既有授权与最终实机校准要求。回归：使用 resolve_python.ps1 返回的解释器运行 test_vfx_stability.py。
