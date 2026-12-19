extends SceneTree
## Run in a paired Godot lab with --headless --fixed-fps 60 --script <this file>.
const Actor=preload("res://character.gd")
var pose: Array[Vector3]=[]
var actor: Actor
var ids:=PackedInt32Array()

func _initialize():
    call_deferred("_test")

# //#GPT: verify both hands in world units after all modifiers have been applied.
func sample():
    pose.clear()
    for i in ids:
        pose.append(actor.skeleton.to_global(actor.skeleton.get_bone_global_pose(i).origin))

# //#GPT: the front of the jaw must move rigidly with the eyes. Otherwise
# raising the trapezius folds the mouth even before a squat starts.
func check_giant_face():
    var body=actor.meshes[0]
    var rest=body.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
    var shapes=body.mesh.surface_get_blend_shape_arrays(0)
    var normalized=body.mesh.blend_shape_mode==Mesh.BLEND_SHAPE_MODE_NORMALIZED
    var g=shapes[body.find_blend_shape_by_name("goblin")][Mesh.ARRAY_VERTEX]
    var bulk=shapes[body.find_blend_shape_by_name("g_size_giant")][Mesh.ARRAY_VERTEX]
    var sample_count=0
    var shift=Vector3.ZERO
    for i in rest.size():
        var p=g[i] if normalized else rest[i]+g[i]
        if absf(p.x)>.045 or p.y<.849 or p.y>.918 or p.z<.024:continue
        var offset=bulk[i]-rest[i] if normalized else bulk[i]
        if sample_count==0:shift=offset
        assert(shift.distance_to(offset)<.00001)
        sample_count+=1
    assert(sample_count>500)
    print("Giant face OK, vertices ",sample_count)

# //#GPT: test the giant preset and independently check both channels across the pair.
func _test():
    actor=Actor.new()
    root.add_child(actor)
    assert(actor.configure("goblin"))
    check_giant_face()
    var sk=actor.skeleton
    for side in ["Left","Right"]:
        for joint in ["Arm","ForeArm","Hand","HandMiddle3","Foot"]:
            var index=sk.find_bone("mixamorig_"+side+joint)
            assert(index>=0)
            ids.append(index)
    sk.skeleton_updated.connect(sample)
    var count=0
    var lowest=10.0
    for key in ["longLean","longStrong","giantForm"]:
        actor.grow_to(key,0)
        var goal=actor.values.longArms
        var bulk=actor.values.giant
        assert(bulk==(100 if key=="giantForm" else 0))
        if key=="giantForm":
            assert(actor.values.height==300 and actor.values.muscle==100)
        var length=0.0
        for step in 11:
            actor.apply({"longArms":step*10})
            var forearm=sk.get_bone_rest(ids[2]).origin.length()
            assert(forearm>length)
            length=forearm
        actor.apply({"longArms":goal})
        for clip in ["Walk","Run","Punch","Squat"]:
            actor.play(clip)
            actor.player.speed_scale=0
            for stage in [0,50,100]:
                actor.apply({"evolution":stage})
                assert(actor.values.longArms==goal and actor.values.giant==bulk)
                for id in ["undercloth_shirt","bracer_leather"]:
                    if not actor.equipment.has(id):continue
                    var gear=actor.equipment[id]
                    for shape in ["size_longArms","g_size_longArms","size_giant","g_size_giant"]:
                        var slot=gear.find_blend_shape_by_name(shape)
                        var weight=actor.meshes[0].find_blend_shape_by_name(shape)
                        assert(slot>=0 and weight>=0)
                        assert(is_equal_approx(gear.get_blend_shape_value(slot),actor.meshes[0].get_blend_shape_value(weight)))
                for f in 24:
                    actor.player.seek(f/24.0*actor.player.current_animation_length,true)
                    await process_frame
                    await process_frame
                    assert(pose.size()==10)
                    for i in [0,5]:
                        for j in 2:
                            var expected=sk.get_bone_rest(ids[i+j+1]).origin.length()*actor.model.scale.x
                            assert(absf(pose[i+j].distance_to(pose[i+j+1])-expected)<.001)
                        assert(pose[i+3].is_finite())
                        lowest=minf(lowest,pose[i+3].y)
                    count+=1
    actor.apply({"longArms":0,"full":100})
    actor.play("Run")
    actor.player.speed_scale=0
    actor.player.seek(.24,true)
    actor.grow_to("longLean",.55)
    for k in 12:await process_frame
    assert(actor.values.longArms>0 and actor.values.longArms<83)
    assert(is_equal_approx(actor.player.current_animation_position,.24))
    var snap=JSON.parse_string(JSON.stringify(actor.settings()))
    await actor._transition.finished
    assert(actor.values.longArms==83 and actor.values.height==175 and actor.values.lean==76)
    assert(actor.restore(snap))
    assert(is_equal_approx(actor.values.longArms,snap.values.longArms))
    snap.values.erase("longArms")
    assert(actor.restore(snap) and actor.values.longArms==0)
    actor.grow_to("giantForm",.6)
    for k in 12:await process_frame
    assert(actor.values.giant>0 and actor.values.giant<100)
    assert(actor.player.current_animation=="Run")
    await actor._transition.finished
    assert(actor.values.height==300 and actor.values.giant==100)
    assert(actor.restore(snap) and is_equal_approx(actor.values.giant,snap.values.giant))
    snap.values.erase("giant")
    assert(actor.restore(snap) and actor.values.giant==0)
    print("Long arms and giant OK, poses ",count," minimum distal joint height (m) ",lowest)
    quit()
