extends Node3D
var cam:=Camera3D.new()
var yaw:=-.55
var lift:=.12
var zoom:=2.46
var center:=Vector3(0,.95,0)

func refresh() -> void:
	cam.size=zoom
	cam.position=center+Vector3(sin(yaw),lift,cos(yaw))*5
	cam.look_at(center)

func setup() -> void:
	add_child(cam)
	cam.projection=Camera3D.PROJECTION_ORTHOGONAL
	cam.current=true
	refresh()
	var env:=Environment.new()
	env.background_mode=Environment.BG_COLOR
	env.background_color=Color("#162332")
	env.ambient_light_source=Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color=Color("#e4edff")
	env.ambient_light_energy=.66
	cam.environment=env
	for v in [Vector4(-2,3,3,1.3),Vector4(2,1,-2,1.5),Vector4(3,1,1,.48)]:
		var lamp:=DirectionalLight3D.new()
		add_child(lamp)
		lamp.position=Vector3(v.x,v.y,v.z)
		lamp.light_energy=v.w
		lamp.look_at(Vector3.ZERO)
	var lines:=ImmediateMesh.new()
	var mat:=StandardMaterial3D.new()
	mat.shading_mode=BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color=Color("#334457")
	lines.surface_begin(Mesh.PRIMITIVE_LINES,mat)
	for i in range(-16,17):
		for j in [-4,4]:lines.surface_add_vertex(Vector3(j,-.002,i*.25))
		for j in [-4,4]:lines.surface_add_vertex(Vector3(i*.25,-.002,j))
	lines.surface_end()
	var grid:=MeshInstance3D.new()
	grid.mesh=lines
	add_child(grid)
