extends RefCounted

var materials: Array[ShaderMaterial]=[]
var parts: Array[MeshInstance3D]=[]
var lid: BaseMaterial3D
var base_colour: Color

# //#GPT: bind only the main skin and the removable body patches. Equipment,
# eyes and teeth keep their own materials. Uniforms belong to this actor.
func bind(body: MeshInstance3D, patches: Array) -> void:
	var atlas: Texture2D
	if ResourceLoader.exists("res://chitin.jpg"):
		atlas=load("res://chitin.jpg")
	else:
		var image=Image.new()
		if image.load_jpg_from_buffer(FileAccess.get_file_as_bytes("res://chitin.jpg"))!=OK:
			push_error("Missing chitin atlas")
			return
		atlas=ImageTexture.create_from_image(image)
	for i in body.mesh.get_surface_count():
		var material=body.get_active_material(i) as BaseMaterial3D
		if material and material.resource_name=="eyelid_skin":
			lid=material.duplicate()
			base_colour=lid.albedo_color.srgb_to_linear()
			body.set_surface_override_material(i,lid)
	var shader=Shader.new()
	shader.code="""shader_type spatial;
uniform sampler2D skin : source_color, filter_linear_mipmap_anisotropic;
uniform sampler2D shell : source_color, filter_linear_mipmap_anisotropic;
uniform sampler2D bump : hint_normal, filter_linear_mipmap_anisotropic;
uniform vec3 tint;
uniform float strength;
void fragment() {
	ALBEDO=tint*mix(texture(skin,UV).rgb,texture(shell,UV).rgb,strength);
	NORMAL_MAP=texture(bump,UV).xyz;
	ROUGHNESS=mix(.55,.54,strength);
	METALLIC=.05*strength;
}
"""
	for part in [body]+patches:
		var source=part.get_active_material(0) as BaseMaterial3D
		if not source or not source.albedo_texture:
			continue
		var m:=ShaderMaterial.new()
		m.shader=shader
		m.set_shader_parameter("skin",source.albedo_texture)
		m.set_shader_parameter("shell",atlas)
		m.set_shader_parameter("bump",source.normal_texture)
		var c=source.albedo_color.srgb_to_linear()
		m.set_shader_parameter("tint",Vector3(c.r,c.g,c.b))
		materials.append(m)
		parts.append(part)

# //#GPT: restore the authored material at zero and respect external debug overrides.
func apply(amount:float) -> void:
	if lid:
		var tint=base_colour*Color(.20,.33,1.27)
		lid.albedo_color=base_colour.lerp(tint,amount).linear_to_srgb()
	for i in materials.size():
		var material=materials[i]
		var current=parts[i].get_surface_override_material(0)
		if current and current!=material:
			continue
		if amount>0:
			material.set_shader_parameter("strength",amount)
			if not current:
				parts[i].set_surface_override_material(0,material)
		elif current:
			parts[i].set_surface_override_material(0,null)
