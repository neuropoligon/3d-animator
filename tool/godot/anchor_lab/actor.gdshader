shader_type spatial;
render_mode cull_disabled, specular_schlick_ggx;
uniform sampler2D shapes : filter_nearest, repeat_disable;
uniform sampler2D poses : filter_nearest, repeat_disable;
uniform sampler2D repairs : filter_nearest, repeat_disable;
uniform sampler2D albedo_map : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform vec3 tint;
uniform vec3 gain;
uniform float time_row;
uniform int branch;
uniform ivec2 widths;
uniform float relax;
uniform float lift;
uniform bool clay;
uniform bool plated;
uniform float rough;

//#GPT: interpolate the skeletal palette, never skin with mixed joint indices.
vec4 sample_row(sampler2D source,int col){
 int r=int(time_row);
 int last=textureSize(source,0).y-1;
 return mix(texelFetch(source,ivec2(col,r),0),texelFetch(source,ivec2(col,min(r+1,last)),0),fract(time_row));
}

void vertex(){
 ivec2 idx=ivec2(round(UV2));
 vec3 result=vec3(0.0);
 vec3 normal_sum=vec3(0.0);
 for(int i=0;i<3;i++){
  if(gain[i]==0.0){continue;}
  int k=i==0?0:branch*2+i;
  ivec2 q=ivec2(idx.x*20+4*k,idx.y);
  vec4 p=texelFetch(shapes,q,0);
  vec4 n=texelFetch(shapes,q+ivec2(1,0),0);
  vec4 j=texelFetch(shapes,q+ivec2(2,0),0);
  vec4 w=texelFetch(shapes,q+ivec2(3,0),0);
  int fix_id=int(branch==0?p.w:n.w);
  if(plated && p.w == -2.0){
   float compression=-1.0-n.w;
   p.z=mix(p.z,-0.05,compression);
   p.y=mix(p.y,1.43+float(k==2)*.07+float(k==1||k==4)*.03,compression*.34);
  }
  p.w=1.0;
  n.w=0.0;
  vec3 v=vec3(0.0);
  vec3 norm=vec3(0.0);
  for(int l=0;l<4;l++){
   if(w[l]>0.0){
    int col=3*(k*55+int(j[l]));
    vec4 a=sample_row(poses,col);
    vec4 b=sample_row(poses,col+1);
    vec4 c=sample_row(poses,col+2);
    v+=vec3(dot(a,p),dot(b,p),dot(c,p))*w[l];
    norm+=vec3(dot(a,n),dot(b,n),dot(c,n))*w[l];
   }
  }
  if(fix_id>=0 && relax>0.0){
   int id=branch*3*widths.x+i*widths[branch]+fix_id;
   v+=relax*sample_row(repairs,id).xyz;
  }
  result+=gain[i]*v;
  normal_sum+=gain[i]*norm;
 }
 VERTEX=result+vec3(0.0,lift,0.0);
 NORMAL=normalize(normal_sum);
}
void fragment(){
 vec3 albedo=texture(albedo_map,UV).rgb*tint;
 ALBEDO=clay?vec3(0.47,0.54,0.62):albedo;
 ROUGHNESS=rough;
 SPECULAR=0.24;
}
