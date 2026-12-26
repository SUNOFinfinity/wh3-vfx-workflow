# WH3 Character Port · weighted4 / DX11

专门测试不透明的角色表面，不需要把带权重的角色转换成静态 VFX。运行本目录 Character.ps1，或从 wh3-vfx-shader-port 入口指定 -Character。保留共享烘焙器的 WH3_VFX_BAKER 配置。依赖本机游戏资源、共享 Python、MSVC x64 / Windows SDK、DX11 和视频用 FFmpeg。只在新目录生成沙箱，不登记到 VFX 库，不写游戏。

    .\Character.ps1 -Check
    .\Character.ps1 -Source $src -Inspect -Out .\inventory
    .\Character.ps1 -Source $src -ShaderOnly -Out .\compile_test
    .\Character.ps1 -Source $src -Video -Out .\review_01

### 准备输入

- 仅用自己有权处理的材质。输入目录内 character.json 至少含 format = wh3-weighted4-source/1、name（小写开头，3–25 个英文小写字母、数字或下划线）、skeleton、material（相对路径）。只编译模式不需要几何。HLSL 片段实现 void applyMaterial(inout Surface s,float2 uv)，参考 weighted4.hlsl。禁止包含预处理指令。源文件不会作为宿主脚本运行。Inspect 读清单和文件信息，不执行源。
- 完整模式另给 fps、center=[x,y]、width、detail=[x,y,width]（单位米，正交宽度）、metalness、roughness。可选 absorption_test={front_min:0.85,edge_max:0.30}（JSON 键需引号），针对尼龙的保色及斜视吸光断言。可选 reference.png 是同机位首帧 720×1000 参考，用于外观对照。
- 每次运行一个材质。part0.bin 开始连续编号，1–32 个子网格，各自头部两个小端 uint32（顶点数、索引数），随后是 36 字节 WH3 weighted4 顶点和三角形 uint16 索引。按位置 half4、骨号 byte4、权重 byte4（和 255）、法线 UNORM8×4、UV half2、两个方向 UNORM8×4、色值四字节排列。至少有一个混合权重顶点。bones.json 为按游戏顺序排列的骨名，最多 256；pose.bin 是游戏坐标下每帧 256 行 3×4 的 float32 小端蒙皮矩阵，不足用单位矩阵填齐。
- b.dds 为 BC7 sRGB，n.dds 为 BC7 线性 AG 法线。两者 DX10 方形，256–4096 的 2 次幂。材质图本版按常量生成。template.xml 是 weighted4_character 原型材质。template.bin 取自项目自己的 RMV2 v8：4 级 LOD 的 252 字节文件头和首块无挂点的 2248 字节头。输出是单 LOD 测试体。源应为已审阅的项目导出，不接受任意未知模型。
- 这不是 Blender 节点自动转换器。先把节点逻辑转成材质函数，确认贴图空间与法线方向。请自行准备授权的完整输入。

### 验收与边界

检查 shader_pass.json 的四个条目、反射和 ir/manifest.json；再看 result.json、review/。保留原版顶点程序，分别编译 G-Buffer Standard 与 UI 的两种阴影配置，校验反射中的纹理和缓冲槽、输入布局、输出签名。在全新的 PFH5 沙箱重读 WSModel、材质、RMV2、DDS 与私有程序，验证寻址及依赖。二进制按本机版本生成，更新后需重跑。其他技术（包括高亮、选中、影子）沿用原版，不代表自定义表面在这些模式下也生效。

- shader-only 只证明编译与封装。D3D11_OFFSCREEN 指原版顶点程序的 GPU 回读与 CPU 对齐、原版和新 PS 都有绘制、覆盖及法线和运动通道对照通过。当前分支保持输入法线，不用于修改法线的实验。G-buffer 只取 0–3，目标 6 仅校验输出签名并绑定。未模拟完整战场的上一帧缓存、动态阴影或多实例。
- 战场材质对比查看 review/compare.png、map.png 和 -Video 输出的 native.mp4。D3D11 在原版和自定义 G-buffer 上直接运行本机 ps40_slm_highdef，使用真实几何深度、逆投影及游戏 HDR 环境贴图。正面与强侧光为固定测试灯，map 用 wh_thorek_01 的日光及环境色。audit/lighting.json 记录读取的资源和参数。此路径用单位阴影与 AO、固定曝光和柔肩曲线，不含实时地图探针、雾、云影、战斗后处理、血渍、染色或多实例。不能代替实机。
- ui.png 和 motion.mp4 仍为 UI PS 直接输出，不作战场依据。不透明角色的 G-buffer 覆盖检查读材质标志，不从反射强度判断。旧输入保持 base.a=0.5；要把自定义非金属 F0 传入战场，character.json 增加 use_surface_f0=true 和数值 specular（0 至 1 的控制值），在 applyMaterial 中设置 s.specular=0.08*该控制值。例：0.05 对应 F0=0.004。s.f90 仅为 UI 掠射目标，默认 1。
- 交接时一起保留 ir/、review/、反射、脚本和原始材质函数。骨矩阵是离线测试夹具。沙箱不含可装载的完整骨架、动作或单位挂接。禁止用普通 VFX 的签收和发布命令直接处理。验证游戏加载、光照与多实例要另做授权试装。

### 固定光照对照

`review/battle.png`、`oblique.png`、`sunlit.png` 为三种侧光、高位光与斜射光测试。视频可选 sunlit_review、oblique_review 或 battle_review，优先级从高到低。固定曝光 0.26，用来比较材质在特定光照下的差异，不表示实机效果。
