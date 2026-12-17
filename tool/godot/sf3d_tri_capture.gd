extends RefCounted
## Diagnostic only. Rasterize one point per posed vertex into an addressable RGB atlas.
const MASK := 1 << 19
const CODE := """
uniform int tri_base;
uniform int tri_axis;
uniform vec2 tri_size;
uniform vec3 tri_origin;
uniform float tri_height;
varying float tri_q;
void vertex() {
"""
const END := """
	vec3 coord = ((MODEL_MATRIX*vec4(VERTEX,1.0)).xyz-tri_origin)/tri_height;
	tri_q = floor(131072.5+coord[tri_axis]*65536.0);
	int id = VERTEX_ID+tri_base;
	vec2 pixel = vec2(float(id%int(tri_size.x)),float(id/int(tri_size.x)));
	POSITION = vec4((pixel+0.5)/tri_size*2.0-1.0,0.5,1.0);
	POINT_SIZE = 1.0;
}
void fragment(){
	vec3 rgb = (vec3(mod(tri_q,64.0),mod(floor(tri_q/64.0),64.0),floor(tri_q/4096.0))*4.0+2.0)/255.0;
	ALBEDO = OUTPUT_IS_SRGB ? rgb : mix(rgb/12.92,pow((rgb+0.055)/1.055,vec3(2.4)),greaterThan(rgb,vec3(0.04045)));
}
"""
var batches := []
var surfaces := []
var cameras := []
var bind_points := PackedVector3Array()
var total := 0
var supported := true

# //#GPT: Keep original skin, mesh space, morph targets and all SF3D shader deformations.
func add(mi: MeshInstance3D, item: int, stream: FileAccess) -> void:
	var mesh := ArrayMesh.new()
	for i in mi.mesh.get_blend_shape_count(): mesh.add_blend_shape(mi.mesh.get_blend_shape_name(i))
	if mesh.get_blend_shape_count(): mesh.blend_shape_mode=mi.mesh.blend_shape_mode
	for s in mi.mesh.get_surface_count():
		if mi.mesh.surface_get_primitive_type(s)!=Mesh.PRIMITIVE_TRIANGLES: continue
		var arrays := mi.mesh.surface_get_arrays(s)
		var count: int = arrays[Mesh.ARRAY_VERTEX].size()
		var ids: PackedInt32Array
		if arrays[Mesh.ARRAY_INDEX]==null:
			ids=PackedInt32Array(range(count))
		else: ids=arrays[Mesh.ARRAY_INDEX]
		stream.store_buffer((ids as PackedInt32Array).to_byte_array())
		arrays[Mesh.ARRAY_INDEX]=null
		var src := mi.get_active_material(s)
		var prefix := "shader_type spatial;\nrender_mode unshaded;\n"+CODE
		if src is ShaderMaterial:
			var code: String = src.shader.code
			var start := code.find("void vertex() {")
			var stop := code.find("vec4 v = MODELVIEW_MATRIX * vec4(VERTEX")
			if start<0 or stop<start:
				supported=false
				push_warning("Unsupported capture shader: "+str(mi.name))
				continue
			prefix=code.left(stop).replace("render_mode ","render_mode unshaded, ").replace("void vertex() {",CODE)
		var mat := ShaderMaterial.new()
		mat.shader=Shader.new()
		mat.shader.code=prefix+END
		mat.set_shader_parameter("tri_base",total)
		var flags: int = mi.mesh.surface_get_format(s)&Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_POINTS,arrays,mi.mesh.surface_get_blend_shape_arrays(s),{},flags)
		mesh.surface_set_material(mesh.get_surface_count()-1,mat)
		var label := mi.mesh.surface_get_material(s)
		surfaces.append([item,total,count,ids.size(),label.resource_name if label else ""])
		bind_points.append_array(arrays[Mesh.ARRAY_VERTEX])
		total+=count
		batches.append([src,mat])
	if not mesh.get_surface_count(): return
	var proxy := MeshInstance3D.new()
	proxy.mesh=mesh
	proxy.layers=MASK
	proxy.cast_shadow=GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	proxy.ignore_occlusion_culling=true
	proxy.extra_cull_margin=100
	mi.add_sibling(proxy)
	proxy.transform=mi.transform
	proxy.skin=mi.skin
	proxy.skeleton=mi.skeleton
	for i in mesh.get_blend_shape_count(): proxy.set_blend_shape_value(i,mi.get_blend_shape_value(i))

# //#GPT: Store projection separately from physical positions. Ignore camera depth bias.
func camera(cam: Camera3D, centre: Vector3, height: float) -> void:
	var tr := cam.global_transform.affine_inverse()
	var rows := []
	for axis in [Vector3.RIGHT,Vector3.UP,Vector3.BACK]:
		var v: Vector3 = tr.basis.transposed()*axis
		rows.append([v.x,v.y,v.z,axis.dot(tr*centre)/height])
	cameras.append(rows)

# //#GPT: Copy live uniforms only once per pose. Three packed coordinates serve all three views.
func save(room, viewport, output: String, frame: int) -> bool:
	var cam: Camera3D = room._cam
	var original := cam.cull_mask
	cam.cull_mask=MASK
	var size: Vector2i = viewport.get_texture().get_size()
	if total>size.x*size.y: return false
	for entry in batches:
		var source = entry[0]
		var mat = entry[1]
		if source is ShaderMaterial:
			for param in source.shader.get_shader_uniform_list():
				mat.set_shader_parameter(param.name,source.get_shader_parameter(param.name))
		mat.set_shader_parameter("tri_size",Vector2(size))
		mat.set_shader_parameter("tri_height",room._h)
		mat.set_shader_parameter("tri_origin",room._target)
	var stream := FileAccess.open(output.path_join("%03d.xyz"%frame),FileAccess.WRITE)
	for axis in 3:
		for entry in batches: entry[1].set_shader_parameter("tri_axis",axis)
		await RenderingServer.frame_post_draw
		var image: Image = viewport.get_texture().get_image()
		image.convert(Image.FORMAT_RGB8)
		if axis==0 and frame==0:
			print("TRI_ATLAS ",total," ",size," ",image.get_pixel(0,0)," ",image.get_pixel(0,size.y-1))
		if image.get_pixel(0,0)==Color.BLACK: image.flip_y()
		stream.store_buffer(image.get_data().slice(0,total*3))
	stream.close()
	cam.cull_mask=original
	return true

# //#GPT: Map posed triangle IDs back to the same mesh in bind space for the SF3D fitter.
func finish(output: String) -> void:
	var bind_file := FileAccess.open(output.path_join("bind.bin"),FileAccess.WRITE)
	if bind_file:
		bind_file.store_buffer(bind_points.to_byte_array())
		bind_file.close()
	var stream := FileAccess.open(output.path_join("triangles.json"),FileAccess.WRITE)
	stream.store_string(JSON.stringify({"surfaces":surfaces,"cameras":cameras,"vertices":total}))
	stream.close()
