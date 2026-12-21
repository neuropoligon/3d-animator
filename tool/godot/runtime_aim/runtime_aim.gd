extends SkeletonModifier3D

# SF3D two-hand GLBs. Work in skeleton space, after the AnimationPlayer.
# Target may be an enemy bone attachment, a hit marker or a free Node3D.
var target: Node3D
var target_offset := Vector3.ZERO
var turn_speed := 7.5
var limited := false
var iterations := 0
var item: MeshInstance3D
var bow := false
var right: Arm
var left: Arm
var _meta: Dictionary
var _spine := PackedInt32Array()
var _head := -1
var _last_axis := Vector3.ZERO
var _units := 1.0

class Arm:
    var upper: int
    var fore: int
    var wrist: int
    var grip: Node3D
    var a: Transform3D
    var b: Transform3D
    var c: Transform3D
    var u: float
    var v: float
    var goal: Vector3
    var orientation: Basis
    var direction: Vector3
    var pole: Vector3

    func bind(sk: Skeleton3D, side: String) -> bool:
        grip = sk.find_child("SF3D_Grip_" + side, true, false) as Node3D
        if not grip or not grip.get_parent() is BoneAttachment3D:
            return false
        wrist = (grip.get_parent() as BoneAttachment3D).bone_idx
        if wrist < 0:
            return false
        fore = sk.get_bone_parent(wrist)
        if fore < 0:
            return false
        upper = sk.get_bone_parent(fore)
        return upper >= 0

    # //#GPT: recalculate lengths after morphs. Preserve the animated elbow plane.
    func read(sk: Skeleton3D) -> void:
        a = sk.get_bone_global_pose(upper)
        b = sk.get_bone_global_pose(fore)
        c = sk.get_bone_global_pose(wrist)
        u = a.origin.distance_to(b.origin)
        v = b.origin.distance_to(c.origin)
        direction = a.origin.direction_to(c.origin)
        pole = (b.origin - a.origin).slide(direction).normalized()

    func set_goal(point: Vector3, change: Basis) -> void:
        orientation = change * c.basis
        goal = point - orientation * grip.position

    func project(shift: Vector3) -> Vector3:
        var ray := goal + shift - a.origin
        var distance := ray.length()
        var bound := clampf(distance, absf(u - v) + .015 * (u + v), .988 * (u + v))
        return shift + ray.normalized() * (bound - distance)

    # //#GPT: law of cosines with a transported pole. Rotate bones only.
    func solve(sk: Skeleton3D, shift: Vector3) -> void:
        var delta := goal + shift - a.origin
        var d := delta.length()
        var axis := delta / d
        var along := (d*d + u*u - v*v) / (2.0*d)
        var bend := Quaternion(direction, axis) * pole
        if bend.length_squared() < .001:
            bend = Vector3.DOWN.slide(axis).normalized()
        var elbow := a.origin + axis * along + bend * sqrt(maxf(0.0, u*u - along*along))
        var shoulder := Basis(Quaternion(a.origin.direction_to(b.origin), a.origin.direction_to(elbow))) * a.basis
        var lower := Basis(Quaternion(b.origin.direction_to(c.origin), elbow.direction_to(goal + shift))) * b.basis
        var parent := sk.get_bone_global_pose(sk.get_bone_parent(upper)).basis
        sk.set_bone_pose_rotation(upper, (parent.inverse() * shoulder).orthonormalized().get_rotation_quaternion())
        sk.set_bone_pose_rotation(fore, (shoulder.inverse() * lower).orthonormalized().get_rotation_quaternion())
        sk.set_bone_pose_rotation(wrist, (lower.inverse() * orientation).orthonormalized().get_rotation_quaternion())

# //#GPT: bind once, do not edit an Animation resource or an imported scene.
func attach(actor: Node3D, enemy: Node3D) -> bool:
    var rigs := actor.find_children("*", "Skeleton3D", true, false)
    if rigs.size()!=1 or get_parent()!=null:
        return false
    var sk := rigs[0] as Skeleton3D
    right = Arm.new()
    left = Arm.new()
    if not right.bind(sk, "Right") or not left.bind(sk, "Left"):
        return false
    item = left.grip.get_node_or_null("IK_Bow") as MeshInstance3D
    bow = item != null
    if not bow:
        item = right.grip.get_node_or_null("IK_Spear") as MeshInstance3D
    if item == null:
        return false
    _meta = item.get_meta("extras", {})
    if not _meta.has("spacing") or (bow and item.get_blend_shape_count()==0):
        return false
    var prefix := sk.get_bone_name(right.wrist).trim_suffix("RightHand")
    for suffix in ["Spine", "Spine1", "Spine2"]:
        var id := sk.find_bone(prefix + suffix)
        if id >= 0:
            _spine.append(id)
    _head = sk.find_bone(prefix + "Head")
    _units = item.basis.get_scale().x
    target = enemy
    name = "SF3D_Aim"
    sk.add_child(self)
    return true

func draw_length() -> float:
    var value := 0.0
    var n := item.get_blend_shape_count()
    for i in n:
        value += item.get_blend_shape_value(i) * float(i+1) / n
    return lerpf(_meta.brace, _meta.draw, value)

func _rotate(sk: Skeleton3D, id: int, change: Basis) -> void:
    var parent := sk.get_bone_global_pose(sk.get_bone_parent(id)).basis
    var basis := change * sk.get_bone_global_pose(id).basis
    sk.set_bone_pose_rotation(id, (parent.inverse() * basis).orthonormalized().get_rotation_quaternion())

func _axis() -> Vector3:
    var main := left if bow else right
    var basis := main.c.basis * main.grip.basis * item.basis
    return (basis.y if bow else basis.z).normalized()

func _limit(axis: Vector3, goal: Vector3) -> Vector3:
    var azimuth := atan2(axis.x,axis.z)
    var yaw := wrapf(atan2(goal.x,goal.z)-azimuth,-PI,PI)
    var pitch := asin(clampf(goal.y,-1,1))
    var angle := azimuth + clampf(yaw,-1.45,1.45)
    limited = absf(yaw)>1.45 or absf(pitch)>.76
    return Basis(Vector3.UP,angle) * (Basis(Vector3.RIGHT,-clampf(pitch,-.76,.76)) * Vector3.BACK)

# //#GPT: aim the rigid shaft or the nock-to-handle line at the live
# target. Correct the ray again after both reach constraints have moved it.
func _process_modification_with_delta(delta: float) -> void:
    var sk := get_skeleton()
    if not is_instance_valid(target) or not target.is_inside_tree() or not is_instance_valid(item):
        _last_axis = Vector3.ZERO
        limited = false
        return
    var point := sk.to_local(target.to_global(target_offset))
    right.read(sk)
    left.read(sk)
    var middle := (right.a.origin + left.a.origin) * .5
    if not point.is_finite() or middle.distance_to(point) < .20 * _units:
        limited = true
        return
    var axis := _axis()
    var to := _limit(axis,middle.direction_to(point))
    var delayed := false
    if _last_axis.length_squared()>.9 and turn_speed>0.0 and delta>0.0:
        var angle := _last_axis.angle_to(to)
        if angle>delta*turn_speed:
            to = _last_axis.slerp(to,delta*turn_speed/angle).normalized()
            delayed = true
    _last_axis = to
    var yaw := wrapf(atan2(to.x,to.z)-atan2(axis.x,axis.z),-PI,PI)
    var tilt := asin(to.y)-asin(clampf(axis.y,-1,1))
    var side := Vector3.UP.cross(to).normalized()
    for id in _spine:
        var part := 1.0/_spine.size()
        var turn := Basis(Vector3.UP,clampf(yaw*.83,-1.03,1.03)*part)
        _rotate(sk,id,Basis(side,-tilt*.46*part)*turn)
    right.read(sk)
    left.read(sk)
    axis = _axis()
    var pivot := right.c * right.grip.position
    var length := (draw_length() if bow else float(_meta.spacing)) * _units * right.c.basis.get_scale().x
    var shift := Vector3.ZERO
    var desired := to if limited or delayed else pivot.direction_to(point)
    for k in 6:
        var change := Basis(Quaternion(axis,desired))
        right.set_goal(pivot,change)
        left.set_goal(pivot+desired*length,change)
        shift = Vector3.ZERO
        for j in 18:
            var prev := shift
            shift = left.project(right.project(shift))
            if shift.distance_squared_to(prev)<1e-12:
                break
        if limited or delayed:
            break
        var next := (pivot+shift).direction_to(point)
        if next.distance_squared_to(desired)<1e-12:
            break
        desired = next
    for arm in [right,left]:
        var d: float = arm.a.origin.distance_to(arm.goal+shift)
        if d>=arm.u+arm.v or d<=absf(arm.u-arm.v)+.0001:
            limited = true
            return
    right.solve(sk,shift)
    left.solve(sk,shift)
    if _head>=0:
        var head := sk.get_bone_global_pose(_head)
        var gaze := to if limited or delayed else head.origin.direction_to(point)
        var q := Quaternion(head.basis.z.normalized(),gaze)
        _rotate(sk,_head,Basis(Quaternion.IDENTITY.slerp(q,minf(1,.68/maxf(q.get_angle(),.001)))))
    iterations += 1
