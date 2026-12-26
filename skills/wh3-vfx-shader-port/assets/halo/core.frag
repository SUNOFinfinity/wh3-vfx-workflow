precision highp float;
varying vec2 vUv;
uniform float uTime;
void main(){
    float v=exp(-12.*length(vUv-.5))*(.78+.22*cos(5.*uTime));
    gl_FragColor=vec4(vec3(3.,.95,.16)*v,v);
}
