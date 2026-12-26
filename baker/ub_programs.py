"""Local profile contracts. Templates use a private mesh ABI, not generic particle cards."""
import shutil,json
LABELS={
'hl_sf9_flux':('金雷 · 分支电弧与碎石','UV1.x 模式与视角族，UV1.y 线宽或时钟，顶点色×2，覆盖率用平方根编码。'),
'hl_sf9_volume':('金雷 · 体积云和冲击尘','UV0.x 参数行，UV0.y 方位，顶点 RGB 为盒内坐标。A 为 3D 切片图集，B 为 16 位参数。'),
'hl_sf9_bed':('中心地裂','中心地裂，UV1 存水平位置与高度，非通用平面。'),
'hl_ub_fault':('践踏与冲锋 · 岩壳破裂','UV0 岩层纹理，UV1 相对坐标与高度，颜色通道控制深度、热度和冲击类型。'),
'hl_ub_breath':('体积吐息','双通道密度温度场。UV0.x 参数行，UV0.y 切片帧号，RGB 局部盒坐标。'),
'hl_ub_wake':('冲锋 · 体积尘浪','缓存的三维尾流密度，左右镜像使用各自图集；UV0.x 参数行。'),
'hl_ub_scorch':('冲锋与吐息 · 灼痕','贴地热历史或沟槽距离场，UV0 为纹理位置，UV1 为帧与类型。')}
for _base in ('hl_sf9_flux','hl_sf9_volume','hl_ub_breath','hl_ub_wake'):
    _label,_usage=LABELS[_base]
    _clock=_base in ('hl_ub_breath','hl_ub_wake')
    LABELS[_base+'_r2']=(_label+' · 连续版',_usage+(' 单载体；alpha 0.01→0.99 为时钟。' if _clock else ' 逐帧快照使用 continuous_layer 连续权重。'))
SUITE={k:('vfx/hl/'+k+'/sample.xml.material',*v) for k,v in LABELS.items()}
def export_sample(name,dest,root,template):
    src=root/name
    m=json.loads((src/'sample.json').read_text('utf8'))
    m['materials']['main']=template(name,'vfx/hl/'+name+'/preview.xml.material')
    shutil.copyfile(src/'sample.npz',dest/'sample.npz')
    (dest/'manifest.json').write_text(json.dumps(m,indent=2),encoding='utf8')
    print(dest/'manifest.json')
