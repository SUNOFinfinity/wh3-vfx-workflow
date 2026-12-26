# 外部特效 → Shader → WH3 特效 → L2

已有一个独立制作的特效时，把源工程或材质导出交给 $wh3-vfx-shader-port，说明要对照的时刻。无需先用制作 Skill 重做特效。输出使用项目下尚不存在的目录。

## 第一次运行

先设置 WH3_VFX_BAKER 指向发布仓库的 baker 目录；见[安装教程](../docs/INSTALL.md)。

    $tool = Join-Path (Split-Path -Parent $env:WH3_VFX_BAKER) 'skills\wh3-vfx-shader-port'
    & "$tool\Run.ps1" -Check
    & "$tool\Run.ps1" -Source "$tool\assets\halo" -Name halo -Out .\halo_01 -SandboxOnly
    & "$tool\Run.ps1" -Source "$tool\assets\lens.html" -TrustHtml -Name solar_lens -Out .\lens_01 -Video
    Start-Process .\lens_01\comparison.html

制作、动作与烘焙 Skill 均提供 ExternalPort.ps1。四个工作流也可运行 .\Shaders.ps1 external --help；预览器入口为 wh3_true_preview.py --external-port --help。

- -Inspect 只列出源文件、类型、大小和可读 uniform，不运行页面或编译。
- -ShaderOnly 编译到 shaders/，生成反射、donor.pack、bindings.json 和 shader_pass.json，不组装效果、不登记。完整运行会从原始源重新核对，避免沿用失效的编译结果。
- 默认全流程在 Shader 阶段全部通过后才创建效果清单，烘焙独立包、L2 双机位抽帧并登记验证过的新增程序。-SandboxOnly 跳过登记，IR 留有局部 donor。-Video 额外回读 60 fps 审片，视频检查失败时不登记。
- -Times 0.2,0.6,1.0 可覆盖采样秒数，递增且小于 duration。每层至少在一个采样时刻可见；很短的层手工增加采样。新名称为 2–39 位小写英文字母、数字或下划线，以字母开头。多层自动追加 _1、_2，预留对应长度，或单独指定 id。

## 选择源格式

1. 可执行页面：仅限确认可信的本地自包含 WebGL2 HTML，显式 -TrustHtml 后才用独立离线 Edge 打开。提供 window.renderAt(seconds) 重绘完整画面，禁用并行的自主渲染循环。捕获实际链接的 VS/FS、参数、静态三角形、浮点 position 和 uv、混合及可读的单张 2D 纹理。需要直通 UV 和静态几何；不自动移植 VS 变形、实例化、屏幕空间、离屏合成或相机矩阵。没有时间钩子只能用 -ShaderOnly 抽取快照。动态标量至少给三个时刻检验线性关系。可用 {"capture":"scene.html","duration":3,"times":[0.2,1.4,2.8]} 包装。已捕获的 capture.json 使用原帧时间。
2. 数据文件：自包含 .frag/.glsl 使用 GLSL ES；.hlsl/.fx 入口为 float4 fx(float2 uv, float seconds)。单文件默认放在正面 UV 平面，只代表材质试样。Three.js 可交 fragmentShader 和 uniforms 的 JSON，或带 material、geometry、textures 的 JSON；需要先展开 include 和运行时宏。geometry 读取 BufferGeometry.data.attributes.position / uv 和可选 index。材质节点或任意 JS 源不能直接当成完整场景。
3. 多层特效：交 effect.json 或包含它的目录。Houdini 请先导出已三角化、带 UV 的 OBJ 或 NPZ（vertices N×3、uvs N×2、indices M×3），并提供独立着色器；.hip 本身只做盘点。可用 layers[].matrix 指定按行书写的 4×4 仿射矩阵，Y 向上。用 start、life 和 position_curve / scale_curve / rotation_deg_curve 表达刚性运动，曲线沿用共享 IR。顶点动画、体积缓存和粒子模拟需另做宿主适配。
4. 已编译的 .pack 可用 -Native 导入完整原生效果；旧入口默认仅隔离私有材质。截图和视频只能作对照。

### effect.json 示例

    {
      "duration": 2.5,
      "times": [0.2, 1.1, 2.2],
      "references": ["begin.png", "peak.png", "end.png"],
      "layers": [
        {"id":"sun_core", "source":"sun.frag", "mesh":"core.obj",
         "clock":{"phase":[1.5,0]}, "uniforms":{"gain":1.4},
         "textures":{"noise":"noise.png"}, "alpha":"straight"},
        {"shader":"hl_xp_solar_lens", "start":0.1, "life":2.3}
      ]
    }

路径相对于清单，不能越出工程。references 可省略，每个时刻对应一张 PNG。首层示范外部源，第二层按已安装名称复用；不是要求每个项目都要有两层。源也可用 fragment 直接给出 GLSL ES 文本。常用时间名 time、iTime、uTime、u_time 默认映射秒数；显式 clock 的每项为 [倍速, 偏移]，目标使用引擎时钟，不保证每次触发归零。其余常数填写 uniforms。UV 可用 vUv 等或用 uv 数组声明映射名。alpha 支持 straight、premultiplied、additive、additive_premul。最多一张活跃 sampler2D，HLSL 自行声明 t_xml_diffuse_1（t1）及 s0，textures 键用 diffuse。仅支持静态网格像素程序，地面贴花和加权模型不得强行套用此入口。

## 已有 Houdini 导出的原生 .pack：保留完整效果

已有 WH3 原生包时先看入口，不要从单个材质试样推断全片。默认不带 -Native 的旧 .pack 命令仍只隔离私有材质。原生模式保留引擎已编译的数据，不执行 HIP、工程脚本或任意新 Shader。

    $tool = Join-Path (Split-Path -Parent $env:WH3_VFX_BAKER) 'skills\wh3-vfx-shader-port'
    & "$tool\Run.ps1" -Source $sourcePack -Native -Inspect -Out .\inventory_01
    Get-Content .\inventory_01\wrappers.json
    & "$tool\Run.ps1" -Source $sourcePack -Native -Wrapper $mainKey -Video -Out .\take_01

多入口必须指定 -Wrapper，按 wrappers.json 的库引用、启用层数和工程说明确认，不能猜文件名。-Wrapper 隐含 -Native。-Times 以秒计；-FramingM 为底部高度、顶部高度、底视镜头半径（米）。省略 -Video 只抽帧，无完整审片记录。原生模式不做 Shader 登记，始终只写全新项目目录。可加 -Times 0.64,2.9,6.5,7.46,8.14,8.78,9.1 -FramingM (-16,44,36)。

**交接两件东西：** ir/ 和同次 review/。ir/manifest.json 是 wh3-native-vfx/1 原生中间表示，ir/resources.pack 是只含主入口及其依赖的资源容器。检查时重新解析、核对每层与每个资产。保留原始 XML、动画、RMV2、贴图、材质和混合方式，不把它们拆成可随意编辑的普通 Route-A 网格。修改请从源重新导入。review/ 内的独立沙箱另含按库名生成的 particle_effects_tables 注册分片。L2 使用公共渲染器、双机位和 60 fps，记录所有层的模拟活跃帧与清场情况。活跃不代表每层都未被遮挡；RENDERED_UNCALIBRATED 不是用户批准，也不是实机校准。

支持有界时长、显式启用的本地库、每层同名行为链与渲染栈、可由 L2 解析的原版材质、静态及单根动画网格和粒子。重复层名、嵌套库、无限循环、原版覆盖、主入口依赖私有程序、缺失依赖或 L2 遗漏时停止。未引用的另一个 wrapper、诊断 Shader、任意 DB/脚本均不随包搬运。原生导入不是任意 MOD、任意 HIP 或任意 DLL 的转换器。

### 核对与候选烘焙

    $b = $env:WH3_VFX_BAKER
    $py = & "$b\resolve_python.ps1"
    $ir = '.\take_01\ir'
    $review = '.\take_01\review'
    $sandbox = "$review\${mainKey}_sandbox_preview.pack"
    & "$tool\Shaders.ps1" check --ir $ir --sandbox $sandbox
    # 需要重新审片时用此命令生成新目录，签收和沙箱须同时切换
    & $py "$b\preview_ir.py" --native --ir $ir --out-dir .\review_02

用户认可完整视频、明确指定只读基线并授权生成候选后，调用共享烘焙器：

    & $py "$b\bake_from_ir.py" --native-candidate --ir $ir --baseline-pack $baseline --preview-pack $sandbox --review-signoff "$review\${mainKey}_preview_signoff.json" --work-dir .\verify_01 --pack .\effect.l3_candidate.pack

只允许全新的 .l3_candidate.pack。要求资源逐项相同、时间覆盖不变、基线无资源冲突及重复注册、候选整段视频逐帧回读一致。仅追加效果资产和库注册；不会自动修改宿主技能、CSC、命中事件、原包或游戏目录。宿主引用与最终实机验证仍需按工程完成。不能拿测试闪光的记录替代主效果。


## 如何交给其他工作流

- 读 result.json：BLOCKED 时检查 stage、error；SHADER_ONLY 不是完整特效。若 comparison 为 NO_TIMED_REFERENCE，只有 L2 证据，无源同帧对照。comparison.html 的方向键切换时刻；三维镜头自动构图，不代表像素一致。
- 查看 l2.png、l2.json 的绘制次数、遗漏和稳定性。-Video 的 review/ 含视频和签收记录。RENDERED_UNCALIBRATED 表示未做实机校准。请在实际动作或弹道宿主中复核。
- 自动登记只针对本流程编译的新程序；位置为发布仓库 work/shader-library/external/batch-*/hl_xp_*/。保留源、HLSL、反射和自包含 donor。相同翻译结果和绑定纹理复用；同名不同内容拒绝覆盖，请换版本名。首次登记改写了 IR 的程序引用；如需原创候选，先从登记后的 ir/ 重新运行 preview_ir.py --keep-sandbox-pack --fps 60，审阅新视频并使用对应签收，不能沿用登记前的审片。完整批次以目录重命名提交，重新启动命令即可发现。命令不向游戏、MOD 或独立前置包写入。
- 交接 ir/ 目录，或在任一 Skill 执行以下命令复用材质。在签收后按 [候选规则](SHADER_BRIDGE.md) 另行处理；新材质登记不等于批准发布。

    .\Shaders.ps1 list --query hl_xp_
    .\Shaders.ps1 template hl_xp_solar_lens --path vfx/my_effect/lens.xml.material
    # 首次登记后用更新的 IR 再出片，核对同一轮生成的沙箱。
    & "$tool\Shaders.ps1" check --ir $ir --sandbox $sandbox --out .\lens_check.json

运行依赖共享烘焙器、其 resolve_python.ps1 选定的解释器、本机 WH3 资源和 DX11/ANGLE；HTML 另外使用 Node.js 20+、Edge 和 -WithHtmlTools 单独安装的 playwright-core。默认安装不需要旧会话、node_modules 全局目录或旧输出包。
