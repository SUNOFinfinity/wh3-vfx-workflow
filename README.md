# WH3 VFX Workflow

为《全面战争：战锤 3》制作特效的 Windows 工具集。用 Codex 描述想要的效果，或直接运行命令行。**先看从沙箱包回读的视频，再决定是否烘焙。** 游戏目录只作输入，工作流不启动游戏或修改全局 Shader 清单。

[安装与卸载](docs/INSTALL.md) · [从预览到烘焙](docs/USAGE.md) · [升级说明](CHANGELOG.md) · [实测结果与复现](docs/VALIDATION.md)

## 先选一条工作流

| 想完成的事 | Codex Skill | 先验收什么 |
| --- | --- | --- |
| 制作光环、爆发、轨迹或贴地效果 | [`$wh3-vfx-author-preview`](skills/wh3-vfx-author-preview/SKILL.md) | 双机位视频、环境对照、地表与闪变诊断 |
| 让枪口焰、刀光跟随动作 | [`$wh3-action-vfx-from-pack`](skills/wh3-action-vfx-from-pack/SKILL.md) | 单位与特效同屏，检查挂骨、方向、起止帧 |
| 把已签收的效果写入指定工作包 | [`$wh3-vfx-bake-pack`](skills/wh3-vfx-bake-pack/SKILL.md) | 基线、资源回读、成品重绘和逐帧比对 |
| 移植自有 GLSL、HLSL、WebGL2 或原生效果包 | [`$wh3-vfx-shader-port`](skills/wh3-vfx-shader-port/SKILL.md) | 编译反射、实际绘制、源与 L2 同时刻对照 |
| 调整造型、材质和节奏 | [`$vfx-art-direction`](skills/vfx-art-direction/SKILL.md) | 轮廓、明暗层次、动作重音 |

## 第一次安装

准备 Windows 10/11 x64、Python 3.10+ x64 和本机正版游戏；使用 Skills 时还需要 Codex。把仓库解压或克隆到**游戏目录外**的可写文件夹。

~~~powershell
git clone https://github.com/SUNOFinfinity/wh3-vfx-workflow.git
cd wh3-vfx-workflow
~~~

- **新装常规制作与烘焙**：双击 `install.bat`。体检通过后重启 Codex。
- **同时需要动作工具和 HTML 捕获**：先安装 Node.js 20+（含 npm）与 Edge，改用 `.\install.bat -WithActionTools -WithHtmlTools`。
- **已有自用 Skills 或其他烘焙器**：在单独的副本中运行 `.\install.bat -Isolated`。只部署到本副本的 `work/isolated-skills/`，不更换用户级烘焙器。参见[隔离试用](docs/INSTALL.md)。

也可以直接在仓库根目录的 PowerShell 试跑，不需要先配置 Codex：

~~~powershell
$py = '.\.venv\Scripts\python.exe'
& $py .\baker\check_registry.py --local
& $py .\examples\generate_smoke_ir.py --out .\work\smoke_ir
& $py .\baker\preview_ir.py --ir .\work\smoke_ir --out-dir .\work\smoke_review --keep-sandbox-pack --fps auto --width 416 --height 234 --compare-env snow_prologue
~~~

打开 `work/smoke_review/smoke_golden_burst_l2_preview.mp4` 看金色爆发。保留同目录的签收 JSON、诊断图和沙箱包。再次运行请换新目录。

## 150 个原生 Shader 的支持范围

**7 个专用通路 + 143 个扩展通路**，覆盖 102 个网格、31 个蒙皮、7 个地形、8 个粒子和 2 个贴花 Shader。四个工作流共用 [注册表](baker/shader_registry.json)、`Shaders.ps1` 和本地材质接入台。公开索引记录名称、参数类型、槽位及 957 个材质候选的引用；实际默认值、纹理、程序与宿主从使用者本机读取。

- **L1** 检查 IR（效果清单和输入）与编译后的包。**L2** 从包重绘，检查可见性、时序和资源一致性。**L3** 在游戏内验证挂接、色彩、天气、遮挡与性能。
- 本次 150/150 个隔离试样均有可见输出。扩展通路及 VAT 保持 `sandbox_only`；专用通路仍要通过各自检查。完整试样可见不代表所有材质、任意场景或所有宿主均可发布。
- 可选的 15 个原创程序接口不计入原生数量。只连接本地授权库，不附供体。自有源码可独立移植，无需这 15 个程序。原创与原生导入包的专用候选输出只供 L3 验证。

进阶：[制作规范](baker/WH3_VFX_AUTHORING_SPEC.md) · [材质与接入台](baker/SHADER_BRIDGE.md) · [防闪和地表](baker/VFX_STABILITY.md) · [外部移植](baker/EXTERNAL_PORT.md) · [角色材质](baker/character_port/CHARACTER.md)

## 分发边界

项目代码采用 [MIT](LICENSE)。[第三方说明](THIRD_PARTY_NOTICES.md)列出随附组件、按需安装的工具和自备输入。仓库不含官方游戏文件、私人 MOD 或第三方供体。工作包、预览面板、截图和导出文件可能引用或含有本地素材，请勿把工作目录当作发布包。
