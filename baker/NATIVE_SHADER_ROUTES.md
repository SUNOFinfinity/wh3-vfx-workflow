# 三种专用原生材质的用法

| 材质 | 挂载 | 检查点 |
|---|---|---|
| wh_vfx_mesh | meshes.material_id → WSModel | 三层滚动、遮罩和轮廓 |
| fx_animated_uvs_custom | particle_emitters.custom_material_id | 多层焰雾和接地软边 |
| wh3_vfx_rigid_emissive_dissolve | meshes.material_id → WSModel | 裁剪边缘与后景遮挡 |

在 manifest.json 的 materials 中加入对应条目。以下是最小材质块，并非完整特效。旧材质仍按原来的字段填写，不加新字段。

```json
{
  "crown": {
    "shader":"wh_vfx_mesh",
    "pack_path":"vfx/demo/crown.xml.material",
    "parameters":{"glow_strength":6.2},
    "texture_slots":{"t_xml_Texture_B":"commontextures/clouds_soft.dds"}
  },
  "corona": {
    "shader":"fx_animated_uvs_custom",
    "pack_path":"vfx/demo/corona.xml.material",
    "parameters":{"particle_vfx_func_fog_enable":false,"detail_distortion":0.24}
  },
  "slag": {
    "shader":"wh3_vfx_rigid_emissive_dissolve",
    "pack_path":"vfx/demo/slag.xml.material",
    "parameters":{"edge_emissive_colour":[1.0,0.36,0.07]}
  }
}
```

- 默认依次读取原版 wh2_vfx_lightning、fx_tze_fire_battle、wh3_dlc25_dissolve_pebble 材质，保留未覆盖的槽和参数。可指定 stock_material 为原版包内同 Shader、同布局的 .xml.material 路径。字段名大小写敏感，向量给数字数组。合法参数和槽见 native_vfx_profiles.py 的 TYPES、SLOTS。texture_slots 取项目纹理 ID 或可解析的 .dds 路径，auto_array 保持原值。仅写材质及其绑定，不写 HLSL。
- 粒子用 render_pass = FULLRES_DEFERRED_ALPHA、custom_material_id = corona；不用 texture_id、模板发射器、翻页、速度拉伸或普通光照控制。改 parameters.emissive，形态改 size_curve、alpha_curve 等。三档质量均要检查 material 路径。启用战场雾会在 L2 标记遗漏。
- 溶解采用有深度的刚体。用阈值、alpha 和发光边缘区分运动中燃烧和最终消失；材质本身不产生轨迹。轨迹可用独立根骨动画提供。

## 验证范围

沿用 [签收流程](WYSIWYG.md)。正常执行 preview_ir.py 时，native_profiles 记录 L2 实际读取的三路子集；needs_game_calibration 提醒新增路径待实机校准。严格重绘会对比原生路径、遥测和图像；跳过 L2 不能用作正式签收。原生模板来自本机 9.0.6.0，变更布局需重验。

L2 的流动网格复现滚动、扭曲、透明和深度淡化；自定义粒子的六矩透明仅合成本路径粒子，偏置、深度与混合常量仍需和战场比较；溶解执行遮挡、裁剪和发光边缘，受光采用预览光照，未复现完整战场延迟光照与阴影。沙箱与候选一致只验证打包前后，不表示游戏像素相同。
