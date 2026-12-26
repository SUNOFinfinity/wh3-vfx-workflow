// Character port v1: opaque weighted4 material. Slots come from the vanilla DX11 permutation.
struct VSOut {
 float4 pos:SV_Position; float4 prev:TEXCOORD10; float4 world:TEXCOORD0; float4 uv:TEXCOORD1;
 float4 n:TEXCOORD2; float4 t:TEXCOORD3; float3 aux:TEXCOORD4; float4 b:TEXCOORD5;
 nointerpolation float4 instance:TEXCOORD6; nointerpolation float2 fade:TEXCOORD7;
 nointerpolation uint id:POSITION2;
 float4 uv2:TEXCOORD8; float4 uv3:TEXCOORD9; float4 local:POSITION1; float4 tint:COLOR0;
 nointerpolation uint2 material:POSITION4;
};
cbuffer camera : register(b0) {
 float3 camera_position : packoffset(c0);
 float4 viewRows[4] : packoffset(c2);
 float4 vp[4] : packoffset(c10);
 float4 prevVP[4] : packoffset(c14);
 float4 viewport : packoffset(c39);
 float4 viewportOrigin : packoffset(c40);
 float4 jitter : packoffset(c64);
 float4 lastJitter : packoffset(c65);
};
#ifdef UI_PASS
#ifdef ENABLE_SHADOWS
#define SUN_SLOT b4
Texture2D t_xml_base_colour:register(t10);
Texture2D t_xml_material_map:register(t12);
Texture2D t_xml_normal:register(t13);
SamplerState s_xml_sampler:register(s5);
#else
#define SUN_SLOT b3
Texture2D t_xml_base_colour:register(t7);
Texture2D t_xml_material_map:register(t9);
Texture2D t_xml_normal:register(t10);
SamplerState s_xml_sampler:register(s3);
#endif
cbuffer lighting_VS_PS : register(SUN_SLOT) {
 float3 sun_direction : packoffset(c0.y);
 float3 sun_colour : packoffset(c1);
};
#else
Texture2D t_xml_base_colour:register(t0);
Texture2D t_xml_dither:register(t1);
Texture2D t_xml_material_map:register(t3);
Texture2D t_xml_normal:register(t4);
SamplerState s_xml_sampler:register(s0);
#endif
struct Surface {
 float3 base,N,T,B,V,Ng;
 float metal,rough,anisotropy,specular,coat,f90;
};
// MATERIAL
Surface surface(VSOut i){
 Surface s;
 s.base=t_xml_base_colour.Sample(s_xml_sampler,i.uv.xy).rgb;
 float2 m=t_xml_material_map.Sample(s_xml_sampler,i.uv.xy).rg;
 s.metal=m.x;s.rough=m.y;s.anisotropy=0;s.coat=0;s.specular=.04;s.f90=1;
 s.V=normalize(camera_position-i.world.xyz);
 s.Ng=normalize(i.n.xyz);s.T=normalize(i.t.xyz);s.B=normalize(i.b.xyz);
 float2 xy=t_xml_normal.Sample(s_xml_sampler,i.uv.xy).ag*2-1+1./255.;
 s.N=normalize(xy.x*s.T+xy.y*s.B+sqrt(saturate(1-dot(xy,xy)))*s.Ng);
 applyMaterial(s,i.uv.xy);
 return s;
}
#ifdef UI_PASS
struct UI {float4 color:SV_Target0;float coverage:SV_Target1;};
UI ENTRY(VSOut i){
 Surface s=surface(i);
 float3 L=normalize(-sun_direction),H=normalize(s.V+L);
 float nl=saturate(dot(s.N,L)),nv=saturate(dot(s.N,s.V)),nh=saturate(dot(s.N,H));
 float3 t=normalize(s.T-dot(s.T,s.N)*s.N),b=cross(s.N,t);
 float r=max(.04,s.rough*s.rough),aspect=sqrt(1-.9*s.anisotropy);
 float2 slope=float2(dot(t,H)*aspect,dot(b,H)/aspect)/r;
 float g=nh*nh+dot(slope,slope);
 float d=1/(3.14159*r*r*g*g+.0001);
 float3 f0=lerp(s.specular.xxx,s.base,s.metal);
 float3 F=lerp(f0,s.f90,pow(1-saturate(dot(s.V,H)),5));
 float3 sun=sun_colour/26500.;
 float3 diffuse=s.base*(1-s.metal)*(.39+.09*s.N.y+1.42*sun*nl);
 float3 refl=d*F*nl/(4*max(.12,nl*nv))+.035*s.coat*pow(nh,90);
 float3 grazing=pow(1-nv,2)*float3(.19,.28,.49)*s.anisotropy*.31;
 UI o;o.color=float4(diffuse+sun*refl+grazing,2);o.coverage=1;return o;
}
#else
struct MRT {
 float4 normal:SV_Target0;float4 base:SV_Target1;float4 material:SV_Target2;
 float2 motion:SV_Target3;uint id:SV_Target6;
};
float2 project(float3 p,float4 m[4]){
 float4 v=float4(p,1);return float2(dot(m[0],v),dot(m[1],v))/dot(m[3],v);
}
MRT ENTRY(VSOut i){
 clip(i.instance.w-t_xml_dither.SampleLevel(s_xml_sampler,(i.pos.xy-viewportOrigin.xy)/8,0).r);
 Surface s=surface(i);
 float3 v=float3(dot(viewRows[0].xyz,s.N),dot(viewRows[1].xyz,s.N),dot(viewRows[2].xyz,s.N));
 float2 axis=dot(v.xy,v.xy)>0?normalize(v.xy):float2(.707,.707);
 MRT o;
 o.normal=float4(saturate(.5+.5*sqrt(saturate(.5+.5*v.z))*axis),0,0);
 // WH3 standard lighting decodes nonmetal F0 as 0.08 * base.a.
 // Only opt-in materials change the legacy game default.
 float reflectance=.5;
#ifdef USE_SURFACE_F0
 reflectance=saturate(s.specular / .08);
#endif
 o.base=float4(saturate(lerp(s.base,dot(s.base,float3(.21,.71,.07)).xxx,i.fade.y)),reflectance);
 o.material=float4(saturate(float2(s.metal,s.rough)),1,7./255);
 o.motion=(project(i.world.xyz,vp)-jitter.yz)-(project(i.prev.xyz,prevVP)-lastJitter.xy);
 o.id=i.id;return o;
}
#endif
