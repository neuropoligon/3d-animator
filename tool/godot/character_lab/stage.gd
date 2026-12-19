extends SubViewportContainer
## Camera controls stay in the model viewport, independent of slider input.
var viewport := SubViewport.new()
var camera := Camera3D.new()
var height := 1.0
var reach := 1.18
var yaw := .22
var pitch := .09
var zoom := 1.0
var dragging := false
var portrait := false
var head := Vector3.ZERO
var distance_to_head := .55

# //#GPT: common lighting and a metre grid for comparing all three rigs.
func _ready() -> void:
	stretch = true
	viewport.own_world_3d = true
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	viewport.msaa_3d = Viewport.MSAA_2X
	add_child(viewport)
	viewport.add_child(camera)
	camera.fov = 29
	camera.near = .01
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("192331")
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("dbe4ff")
	env.ambient_light_energy = .66
	camera.environment = env
	for settings in [[Vector3(-42,-33,0),Color("fff0d6"),1.05],
			[Vector3(-24,135,0),Color("b1dbff"),1.6],[Vector3(-15,46,0),Color("f7f8ff"),.46]]:
		var light := DirectionalLight3D.new()
		light.rotation_degrees = settings[0]
		light.light_color = settings[1]
		light.light_energy = settings[2]
		viewport.add_child(light)
	var lines := ImmediateMesh.new()
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.vertex_color_use_as_albedo = true
	lines.surface_begin(Mesh.PRIMITIVE_LINES,material)
	for i in range(-24,25):
		lines.surface_set_color(Color("364657") if i%4==0 else Color("273444"))
		for j in [-6,6]:
			lines.surface_add_vertex(Vector3(i*.25,-.005,j))
		for j in [-6,6]:
			lines.surface_add_vertex(Vector3(j,-.005,i*.25))
	lines.surface_end()
	var grid := MeshInstance3D.new()
	grid.mesh = lines
	viewport.add_child(grid)
	resized.connect(frame)
	frame()

func frame() -> void:
	var target := Vector3.UP * .5 * height
	var dir := Vector3(sin(yaw)*cos(pitch), sin(pitch), cos(yaw)*cos(pitch))
	var distance := height * 2.45 * maxf(1.0,reach*size.y/maxf(1.0,size.x))
	if portrait:
		target=head
		distance=distance_to_head
	camera.position = target + dir * distance / zoom
	camera.look_at(target)

# //#GPT: stay centred on the fitted skull throughout a movement or height change.
func follow(actor:Node3D) -> void:
	var human: bool=actor.config.species=="human"
	var sk: Skeleton3D=actor.skeleton
	var bone:=sk.find_bone("head" if human else "mixamorig_Head")
	if bone<0:
		return
	var unit: float=actor.model.scale.x
	head=sk.to_global(sk.get_bone_global_pose(bone).origin)+Vector3(0,.045,.026)*unit
	distance_to_head=(.64 if human else .52)*unit*(1.0+actor.values.head*.01)
	frame()

func reset_camera() -> void:
	yaw=.22
	pitch=.09
	zoom=1
	frame()

func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		if event.button_index == MOUSE_BUTTON_LEFT:
			dragging = event.pressed
		elif event.pressed and event.button_index in [MOUSE_BUTTON_WHEEL_UP,MOUSE_BUTTON_WHEEL_DOWN]:
			zoom = clampf(zoom * (1.12 if event.button_index==MOUSE_BUTTON_WHEEL_UP else 1.0/1.12), .6, 3.5)
			frame()
	if event is InputEventMouseMotion and dragging:
		yaw -= event.relative.x * .008
		pitch = clampf(pitch + event.relative.y * .007,-1.45,1.45)
		frame()
