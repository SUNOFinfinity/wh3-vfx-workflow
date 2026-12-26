float4 fx(float2 uv, float seconds){
    float d=length(uv-.5);
    float ring=exp(-97*abs(d-.3-.046*sin(5*seconds)));
    return float4(float3(.2,1.4,2.8)*ring,ring);
}
