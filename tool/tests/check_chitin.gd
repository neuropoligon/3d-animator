extends SceneTree
## --headless --path <unpacked paired project> --fixed-fps 60 --script <this file>
const Actor=preload("res://character.gd")

func _initialize():
    call_deferred("_test")

# //#GPT: geometry and material fade together on ordinary and uncovered patches.
func _test():
    var actor=Actor.new()
    root.add_child(actor)
    assert(actor.configure("goblin"))
    var part=actor.meshes[0]
    var channel=part.find_blend_shape_by_name("g_size_chitin")
    assert(channel>=0 and actor._chitin.lid!=null)
    actor.grow_to("chitinForm",0)
    assert(actor.values.height==300 and actor.values.chitin==100)
    var count=0
    for clip in ["Walk","Run","Punch","Squat"]:
        actor.play(clip)
        actor.player.speed_scale=0
        for phase in [0,50,100]:
            actor.apply({"evolution":phase})
            var bones=[]
            for i in actor.skeleton.get_bone_count():
                bones.append(actor.skeleton.get_bone_rest(i))
            for shell in [0,25,50,75,100]:
                actor.apply({"chitin":shell})
                var w=shell*.01*(1.0-actor.evolution.blend)
                assert(is_equal_approx(part.get_blend_shape_value(channel),w))
                for i in bones.size():
                    assert(bones[i].is_equal_approx(actor.skeleton.get_bone_rest(i)))
                for mesh in [part]+actor._covered.values():
                    var material=mesh.get_surface_override_material(0)
                    if w==0:
                        assert(material==null)
                    else:
                        assert(material is ShaderMaterial)
                        assert(is_equal_approx(material.get_shader_parameter("strength"),w))
                for frame in 8:
                    actor.player.seek(actor.player.current_animation_length*frame/8.0,true)
                    await process_frame
                    assert(actor.player.current_animation==clip)
                    count+=1
    actor.grow_to("giantForm",0)
    actor.grow_to("chitinForm",.6)
    for i in 12:await process_frame
    assert(actor.values.chitin>0 and actor.values.chitin<100)
    var snap=JSON.parse_string(JSON.stringify(actor.settings()))
    await actor._transition.finished
    assert(actor.values.chitin==100)
    assert(actor.restore(snap))
    assert(is_equal_approx(actor.values.chitin,snap.values.chitin))
    snap.values.erase("chitin")
    assert(actor.restore(snap) and actor.values.chitin==0)
    print("Chitin OK ",count," poses, materials, rest transforms and profiles")
    quit()
