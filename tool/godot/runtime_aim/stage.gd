extends Node
const Pair = preload("res://aim_pair.gd")
var pair: Pair
var view: SubViewport
var close: SubViewport
var camera: Camera3D
var detail: Camera3D
var guide: MeshInstance3D
var contact: MeshInstance3D
var bull: MeshInstance3D
var ring: MeshInstance3D
var near_ring: MeshInstance3D
var dims: Vector2i

func _material(color: String, luminous:=false) -> StandardMaterial3D:
    var mat:=StandardMaterial3D.new()
    mat.albedo_color=Color(color)
    mat.roughness=.8
    if luminous:
        mat.shading_mode=BaseMaterial3D.SHADING_MODE_UNSHADED
    return mat

func _mesh(shape: PrimitiveMesh, mat: Material, layer:=1) -> MeshInstance3D:
    var node:=MeshInstance3D.new()
    node.mesh=shape
    node.layers=layer
    node.material_override=mat
    node.cast_shadow=GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
    view.add_child(node)
    return node

func _ball(r: float, color: String) -> MeshInstance3D:
    var ball:=SphereMesh.new()
    ball.radius=r
    ball.height=2*r
    return _mesh(ball,_material(color,true),2)

func _ring(color: String, radius: float) -> MeshInstance3D:
    var shape:=TorusMesh.new()
    shape.inner_radius=radius-.012
    shape.outer_radius=radius+.012
    return _mesh(shape,_material(color,true),2)

func _viewport(at: Vector2, size: Vector2i) -> SubViewport:
    var vp:=SubViewport.new()
    vp.size=size
    vp.render_target_update_mode=SubViewport.UPDATE_ALWAYS
    vp.msaa_3d=Viewport.MSAA_2X
    add_child(vp)
    var tex:=TextureRect.new()
    tex.texture=vp.get_texture()
    tex.position=at
    add_child(tex)
    return vp

func _camera(vp: SubViewport, size: float) -> Camera3D:
    var cam:=Camera3D.new()
    cam.projection=Camera3D.PROJECTION_ORTHOGONAL
    cam.near=.01
    cam.size=size
    var env:=Environment.new()
    env.background_mode=Environment.BG_COLOR
    env.background_color=Color("192739")
    env.ambient_light_source=Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color=Color("dfecff")
    env.ambient_light_energy=.29
    cam.environment=env
    vp.add_child(cam)
    cam.make_current()
    return cam

# //#GPT: one simulation for both views so the hand contact shown below
# is the pose actually aiming at the moving opponent above.
func build(index: int, action: int, at: Vector2, size: Vector2i, inset: Vector2, small: Vector2i) -> void:
    dims=size
    view=_viewport(at,size)
    view.world_3d=World3D.new()
    close=_viewport(inset,small)
    close.world_3d=view.world_3d
    pair=Pair.new()
    view.add_child(pair)
    pair.setup(index,action)
    camera=_camera(view,3.74)
    camera.position=Vector3(-4.3,3.20,-.61)
    camera.look_at(Vector3(0,1.03,1.51))
    detail=_camera(close,1.38 if action==2 else 1.24)
    detail.cull_mask=1
    for desc in [[Vector3(-42,-33,0),Color("fff0d6"),.61],[Vector3(-32,141,0),Color("b1d6ff"),.38],[Vector3(-22,70,0),Color("fff2e4"),.16]]:
        var light:=DirectionalLight3D.new()
        view.add_child(light)
        light.rotation_degrees=desc[0]
        light.light_color=desc[1]
        light.light_energy=desc[2]
        light.shadow_enabled=desc[2]>.60
        light.directional_shadow_max_distance=12
    var floor_mesh:=PlaneMesh.new()
    floor_mesh.size=Vector2(45,45)
    _mesh(floor_mesh,_material("132134"),2).position.y=-.028
    var dash:=BoxMesh.new()
    dash.size=Vector3(.012,.002,14)
    var grid:=_material("35465b",true)
    for x in range(-6,7):
        _mesh(dash,grid,2).position=Vector3(x,-.016,0)
        var line:=_mesh(dash,grid,2)
        line.rotation.y=PI/2
        line.position=Vector3(0,-.016,x)
    ring=_ring("527fa5",.54)
    near_ring=_ring("cb9265",.53)
    bull=_ball(.062,"ff6249")
    bull.material_override.no_depth_test=true
    bull.material_override.render_priority=3
    contact=_ball(.023,"ffcd60")
    var rod:=CylinderMesh.new()
    rod.top_radius=.006
    rod.bottom_radius=.006
    rod.height=1.
    guide=_mesh(rod,_material("ffd574",true),2)

func sync() -> void:
    var ik:=pair.aim
    var prop:=ik.item
    var origin:=prop.global_position
    var dir:=(prop.global_basis.y if ik.bow else prop.global_basis.z).normalized()
    var point:=pair.marker.global_position
    var length:=maxf(.0,(point-origin).dot(dir))
    bull.position=point
    contact.position=origin+dir*length
    var start:=.07 if ik.bow else .98
    guide.visible=length>start
    guide.transform=Transform3D(Basis(Quaternion(Vector3.UP,dir)).scaled_local(Vector3(1,maxf(.001,length-start),1)),origin+dir*(start+length)*.5)
    ring.position=pair.opponent.position+Vector3.UP*.004
    near_ring.position=pair.actor.position+Vector3.UP*.004
    var mid:=(ik.left.grip.global_position+ik.right.grip.global_position)*.5
    var center:=mid.lerp(pair.rig.to_global(pair.rig.get_bone_global_pose(pair.rig.find_bone("mixamorigSpine2")).origin),.23)
    detail.position=center+Vector3(-1.54,.32,1.38)
    detail.look_at(center)
