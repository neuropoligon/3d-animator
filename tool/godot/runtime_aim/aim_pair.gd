extends Node3D
const Loader = preload("res://load_two_hand.gd")
const Aim = preload("res://runtime_aim.gd")
const MODELS := ["lean_175","strong_200","giant_300"]
const ACTIONS := ["SpearWalk","SpearThrust","BowDraw"]
var actor: Node3D
var opponent: Node3D
var marker: Marker3D
var rig: Skeleton3D
var target_rig: Skeleton3D
var player: AnimationPlayer
var enemy_player: AnimationPlayer
var aim: Aim
var mode: int

# //#GPT: reuse a matching lower-body cycle on the archer. Individual
# weapon animations in the source files stay unchanged.
func _walking_draw(model: String) -> void:
    var walker := Loader.instantiate("res://models/"+model+"_spear_ik.glb","SpearWalk")
    var other := _player(walker)
    var source := other.get_animation("SpearWalk")
    var result := player.get_animation("BowDraw").duplicate() as Animation
    for i in source.get_track_count():
        var path := source.track_get_path(i)
        if path.get_subname_count()==0:
            continue
        var bone := String(path.get_subname(0))
        if not (bone.ends_with("Hips") or bone.ends_with("Leg") or bone.ends_with("Foot") or bone.ends_with("ToeBase")):
            continue
        var track := result.add_track(source.track_get_type(i))
        result.track_set_path(track,path)
        var count := source.track_get_key_count(i)
        for rep in 3:
            for j in count:
                if rep>0 and j==0:
                    continue
                var time := (rep+source.track_get_key_time(i,j)/source.length)*result.length/3.0
                result.track_insert_key(track,time,source.track_get_key_value(i,j))
    player.get_animation_library("").add_animation("DrawWalking",result)
    player.play("DrawWalking")
    walker.free()

func _player(body: Node3D) -> AnimationPlayer:
    return body.find_children("*","AnimationPlayer",true,false)[0] as AnimationPlayer

func _skin(body: Node3D,color: Color) -> void:
    var mat := StandardMaterial3D.new()
    mat.albedo_color=color
    mat.roughness=.61
    for mesh in body.find_children("*","MeshInstance3D",true,false):
        if mesh.skin:
            mesh.material_override=mat

# //#GPT: put the marker on the opponent, independently of weapon animation.
func setup(index: int, action: int, moving_bow:=true) -> void:
    mode=action
    var model: String=MODELS[index]
    var weapon: String="bow" if action==2 else "spear"
    actor=Loader.instantiate("res://models/"+model+"_"+weapon+"_ik.glb",ACTIONS[action])
    opponent=Loader.instantiate("res://models/opponent.glb","Walk")
    add_child(opponent)
    add_child(actor)
    actor.rotation.y=deg_to_rad(-35 if action==2 else -54)
    rig=actor.find_children("*","Skeleton3D",true,false)[0]
    target_rig=opponent.find_children("*","Skeleton3D",true,false)[0]
    player=_player(actor)
    enemy_player=_player(opponent)
    if action==2 and moving_bow:
        _walking_draw(model)
    player.speed_scale=0
    enemy_player.speed_scale=0
    marker=Marker3D.new()
    marker.name="AimPoint"
    opponent.add_child(marker)
    aim=Aim.new()
    if not aim.attach(actor,marker):
        push_error("Could not bind SF3D two-hand rig")
    _skin(actor,Color("bf9d7c"))
    _skin(opponent,Color("668ab4"))
    for mesh in opponent.find_children("*","MeshInstance3D",true,false):
        mesh.layers=2

func sample(seconds: float, manual:=Vector2.ZERO, auto_move:=true) -> void:
    var t := fposmod(seconds,player.current_animation_length)
    player.seek(t,true)
    var phase := seconds*1.28-.9
    var x := 1.32*sin(phase) if auto_move else manual.x
    var z := 2.45+.32*cos(.87*phase)
    opponent.position=Vector3(x,0,z)
    opponent.rotation.y=PI+atan2(x,z)
    var height := .49+.41*sin(phase*1.63) if auto_move else manual.y
    enemy_player.seek(fposmod(seconds*.83,enemy_player.current_animation_length),true)
    var chest := target_rig.get_bone_global_pose(target_rig.find_bone("mixamorigSpine2")).origin
    var head := target_rig.get_bone_global_pose(target_rig.find_bone("mixamorigHead")).origin
    var goal := target_rig.to_global(chest.lerp(head,lerpf(-1.25,1.14,height)))
    marker.global_position=goal+opponent.global_basis.z*.115

# //#GPT: measure the actual post-modifier attachments independently of the IK solver.
func measure() -> Vector2:
    var prop := aim.item
    var data: Dictionary=prop.get_meta("extras")
    var bow := aim.bow
    var axis := prop.global_basis.y if bow else prop.global_basis.z
    var angle := rad_to_deg(axis.angle_to(marker.global_position-prop.global_position))
    var off := aim.right.grip if bow else aim.left.grip
    var point := Vector3(0,0,data.spacing-data.rear)
    if bow:
        point.y=-aim.draw_length()
    return Vector2(angle,1000*off.global_position.distance_to(prop.to_global(point)))
