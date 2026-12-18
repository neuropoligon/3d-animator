extends RefCounted

# //#GPT: The open end of a shoulder shell must not sever or collapse the upper arm.
static func relief(rig: Skeleton3D, press: Dictionary, find: Callable, body_space: Transform3D) -> Dictionary:
	var moves := press.duplicate()
	for side in ["left","right"]:
		var joint: int = find.call(rig,side+"arm")
		var elbow: int = find.call(rig,side+"forearm")
		if joint<0 or elbow<0: continue
		var start := body_space*rig.get_bone_global_rest(joint).origin
		var axis := body_space*rig.get_bone_global_rest(elbow).origin-start
		var length := axis.length()
		if length<0.0001: continue
		for key in press:
			var t := (Vector3(key)*0.001-start).dot(axis)/axis.length_squared()
			if t<=0.10 or t>0.85: continue
			var w := smoothstep(0.10,0.34,t)
			var delta: Vector3 = press[key]
			moves[key]=delta.lerp(Vector3.ZERO,w)
	return moves

# //#GPT: Rounded, tapered guard in units of the measured forearm shell.
# Resolve near the closest end and along the wall in a single smooth pass.
const MAIL_RIM = """
void seat_mail_rim(inout vec3 p){
	for(int k=0;k<2;k++){
		vec4 a=sf_cuff_start[k];
		if(a.w<=0.0) continue;
		vec3 line=sf_cuff_end[k].xyz-a.xyz;
		float h=length(line)/a.w;
		if(h<0.01) continue;
		vec3 axis=line/(h*a.w);
		vec3 offset=(p-a.xyz)/a.w;
		float z=dot(offset,axis);
		vec3 radial=offset-z*axis;
		float radius=length(radial);
		float end_gap=max(-z,z-h);
		if(end_gap>=.38 || radius>=1.26 || radius<.001) continue;
		float wall=radius-mix(1.14,.93,clamp(z/h,0.0,1.0));
		float side=smoothstep(-.4,.4,wall-end_gap);
		float gap=mix(end_gap,wall,side);
		vec3 push=mix(z<h*.5 ? -axis : axis,radial/radius,side);
		// Avoid pulling distant layers across the axis of a folded arm.
		float depth=clamp(.10-gap,0.0,.30)*smoothstep(.20,.60,radius);
		p+=push*(a.w*depth);
	}
}
"""

# //#GPT: The forearm can pass the ribs. Restrict its support plane to
# the corresponding sleeve by projecting rest vertices onto the upper arm.
static func bind_sleeve_mask(node,guards: Array) -> void:
	if guards.is_empty() or not node.part.mesh: return
	var rig: Skeleton3D = node.rig
	for s in node.part.mesh.get_surface_count():
		var sm = node.part.get_surface_override_material(s)
		if not sm in node.mail_materials: continue
		var hook := "vec4 v = MODELVIEW_MATRIX * vec4(VERTEX"
		if sm.shader.code.contains(hook) and not sm.shader.code.contains("void seat_mail_rim("):
			var sh := Shader.new()
			sh.code=sm.shader.code.replace("void vertex() {",MAIL_RIM+"void vertex() {").replace(hook,"seat_mail_rim(VERTEX);\n"+hook)
			sm.shader=sh
		var v: PackedVector3Array = preload("sf3d_equip.gd")._relative(rig,node.part)*node.part.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]
		var img := Image.create_empty(256,ceili(v.size()/256.0),false,Image.FORMAT_RG8)
		for g in guards:
			var origin := rig.get_bone_global_rest(g[1]).origin
			var axis := rig.get_bone_global_rest(g[2]).origin-origin
			if axis.length_squared()<1e-9: continue
			for i in v.size():
				var offset := v[i]-origin
				var t := axis.dot(offset)/axis.length_squared()
				if t<.15 or t>1.45: continue
				var dist := (offset-t*axis).length()/axis.length()
				var w := smoothstep(.15,.43,t)*(1.0-smoothstep(.48,.75,dist))
				if w>0.0:
					img.set_pixel(i%256,i>>8,Color(w,0,0) if g[11]==0 else Color(0,w,0))
		sm.set_shader_parameter("sf_sleeve_mask",ImageTexture.create_from_image(img))
