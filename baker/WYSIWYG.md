# WH3 Route-A｜锁定审片再烘焙

第一优先是同一份原生资源在审片和交付时表现一致。在已对照的通路内优化画质。新 Shader、混合或渲染阶段先单独校准，不能凭原版出现过或两次 L2 相同就认定实机一致。

## 先在独立目录出片

在本目录打开 PowerShell。$ir 指向原始 IR，$review 指向本次独立审片目录。用全新的目录保存每一版。

~~~powershell
$py = & .\resolve_python.ps1
& $py .\preview_ir.py --ir $ir --out-dir $review --keep-sandbox-pack --fps auto --supersample 2 --env daylight --compare-env snow_prologue
if ($LASTEXITCODE) { throw '预览未完成' }
$signoff = (Get-ChildItem -LiteralPath $review -Filter '*_preview_signoff.json' -File).FullName
~~~

检查视频、相位图、诊断图、环境对照和 JSON。要求三项 PASS、omissions 为空、temporal_sampling.undersampled 为 false。auto 只对短时单次刚体层评估采样，取 24 / 30 / 60 中漏采更少、峰值覆盖更好的最低并列帧率。其他动作需要和骨骼对位时显式指定动作帧率（如 --fps 30）。不修改游戏播放速度。手工 24 fps 可能被判定采样不足，按报告重出预览。不要使用 L3 测试别名作为签收包。

## 只有审片通过并获准后才生成交付候选

$baseline 是当前宿主包的只读基线，$candidate 为新的独立候选包，$build 为新的空目录；三者不能复用审片路径。托管工程仍须走其原有注册、重建与发布步骤。

~~~powershell
& $py .\bake_from_ir.py --ir $ir --review-signoff $signoff --baseline-pack $baseline --pack $candidate --work-dir $build
if ($LASTEXITCODE) { throw '未通过，不要发布' }
~~~

检查 *_l2_parity.json 的 status、assets_equal、matched_video_frames、pixel_equal 与 timing，且确认进程成功退出。该报告代表替换前检查，不代表发布授权。审片 JSON 记录绝对路径，请保留原文件和目录。旧 --preview-pack 如果与新格式同名签收文件放在一起，会自动走严格复验。缺少新签收记录的旧调用、显式跳过 L2 的旧调用均不构成所见即所得证据；新流程不可跳过 L2。L2 报漏层时停止替换，不要手改 JSON 绕过。

L2 对比只核验两个包由同一预览器重绘的结果。正常集成的变化、天气与遮挡、地形深度、多单位负载仍按实机对照。当前诊断器不完整模拟半分辨率合成，也不接受未知活动片段。
