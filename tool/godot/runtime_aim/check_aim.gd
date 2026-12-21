extends SceneTree
const Pair = preload("res://aim_pair.gd")

func _initialize():
    call_deferred("_test")

# //#GPT: sample a moving target, a rotated root and three different
# body scales. Measure from the rendered item rather than requested poses.
func _test():
    var failed := false
    for action in 3:
        for index in 3:
            var pair := Pair.new()
            root.add_child(pair)
            pair.setup(index,action)
            pair.position=Vector3(1.5,.4,-2)
            pair.scale=Vector3.ONE*[.92,1.05,1.58][index]
            pair.rotation.y=.73
            var peak := Vector2.ZERO
            var worst := 0
            var previous := Vector3.ZERO
            var max_step := 0.
            for k in range(-4,301):
                var t := maxf(0,k/60.)
                pair.sample(t)
                await process_frame
                if k<0:
                    continue
                var residual := pair.measure()
                if residual.x>peak.x: worst=k
                peak=peak.max(residual)
                var p := pair.aim.right.grip.global_position
                if k>0: max_step=maxf(max_step,p.distance_to(previous))
                previous=p
                if not residual.is_finite() or pair.aim.limited or residual.x>.15 or residual.y>1.0:
                    failed=true
            print(Pair.MODELS[index]," ",Pair.ACTIONS[action]," peak_deg=",snapped(peak.x,.0001)," mm=",snapped(peak.y,.001)," t=",worst," step=",snapped(max_step,.001))
            # Keep the entire animation still while moving the marker.
            pair.sample(.7,Vector2(-1.3,.21),false)
            for j in 18: await process_frame
            var start := pair.aim.item.global_basis
            pair.marker.position+=Vector3(-2.2,.37,0)
            for j in 28: await process_frame
            var angle := rad_to_deg(start.orthonormalized().get_rotation_quaternion().angle_to(
                pair.aim.item.global_basis.orthonormalized().get_rotation_quaternion()))
            print("  paused turn=",snapped(angle,.01)," error=",pair.measure())
            if angle<10.0 or pair.measure().x>.15:
                failed=true
            pair.opponent.free()
            await process_frame
            await process_frame
            pair.free()
    quit(1 if failed else 0)
