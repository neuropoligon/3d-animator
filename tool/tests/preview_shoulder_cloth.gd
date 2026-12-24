extends SceneTree
## Standalone A/B preview for a generated wardrobe. No scene or GLB is saved.
const E=preload("res://sf3d_equip.gd")
const Lining=preload("res://sf3d_lining.gd")
const CLOTH="""
shader_type spatial;
render_mode cull_disabled;
void vertex() {
    VERTEX+=NORMAL*UV2.y;
}
void fragment() {
    float x=UV.x;
    float y=UV.y;
    float z=UV2.x;
    float edge=min(.40-x,min(x+.66,.94-length(vec2((y+.32)*.92,z))));
    if (edge<0.) discard;
    float hem=1.-smoothstep(.028,.039,edge);
    float t=atan(z,y);
    vec2 grid=vec2(34.*x+5.*t,34.*x-5.*t);
    vec2 seams=smoothstep(vec2(.72),vec2(.995),cos(grid));
    float quilt=mix(max(seams.x,seams.y),.3,smoothstep(.35,1.3,fwidth(x)*34.));
    float stitch=smoothstep(.68,.95,cos(74.*t))*(1.-smoothstep(.002,.006,abs(edge-.018)));
    ALBEDO=mix(vec3(.053,.047,.042)*(1.-.39*quilt),vec3(.025,.022,.021),hem)+vec3(.067,.051,.035)*stitch;
    ROUGHNESS=.94;
}
"""
# //#GPT: reuse the masked body triangles, binding and weights so both sleeves bend with the arm.
func make_sleeves(body:MeshInstance3D,sk:Skeleton3D):
    var cloth=ArrayMesh.new()
    var mat=ShaderMaterial.new()
    mat.shader=Shader.new()
    mat.shader.code=CLOTH
    var transform=sk.global_transform.affine_inverse()*body.global_transform
    for side in ["left","right"]:
        var arm=E._bone_named(sk,side+"arm")
        var fore=E._bone_named(sk,side+"forearm")
        if min(arm,fore)<0:return null
        var center=sk.get_bone_global_rest(arm).origin
        var axis=sk.get_bone_global_rest(fore).origin-center
        var span=axis.length()
        if span<.001:return null
        axis/=span
        var up=Vector3.UP.slide(axis).normalized()
        var across=axis.cross(up)
        for surface in body.mesh.get_surface_count():
            var a=body.mesh.surface_get_arrays(surface)
            if a[Mesh.ARRAY_BONES]==null or a[Mesh.ARRAY_NORMAL]==null:continue
            var verts=a[Mesh.ARRAY_VERTEX]
            var idx=a[Mesh.ARRAY_INDEX]
            if idx==null:continue
            var band=PackedInt32Array()
            var ids=PackedInt32Array()
            var remap={}
            var uv=PackedVector2Array()
            var uv2=PackedVector2Array()
            for j in range(0,idx.size(),3):
                var p=(transform*verts[idx[j]]-center)/span
                if p.length_squared()>3.3:continue
                for i in [idx[j],idx[j+1],idx[j+2]]:
                    if not remap.has(i):
                        remap[i]=ids.size()
                        ids.append(i)
                        var v=(transform*verts[i]-center)/span
                        uv.append(Vector2(axis.dot(v),up.dot(v)))
                        uv2.append(Vector2(across.dot(v),span*.021))
                    band.append(remap[i])
            if ids.is_empty():continue
            Lining.compact(a,ids,verts.size())
            a[Mesh.ARRAY_INDEX]=band
            a[Mesh.ARRAY_TEX_UV]=uv
            a[Mesh.ARRAY_TEX_UV2]=uv2
            cloth.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,a,[],{},body.mesh.surface_get_format(surface)&Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS)
            cloth.surface_set_material(cloth.get_surface_count()-1,mat)
    if not cloth.get_surface_count():return null
    var sleeve=MeshInstance3D.new()
    sleeve.name="ShoulderClothPreview"
    sleeve.mesh=cloth
    sleeve.skin=body.skin
    sleeve.transform=body.transform
    sleeve.skeleton=body.skeleton
    body.get_parent().add_child(sleeve)
    print("CLOTH ",body.name," ",cloth.get_surface_count()," ",transform)
    return sleeve

func _initialize():
    run.call_deferred()

# //#GPT: compare the identical frozen pose with and without fabric at two distances.
func run():
    var room=load("res://wardrobe.tscn").instantiate()
    root.add_child(room)
    for i in 12:await process_frame
    for node in room.get_children():
        if node is CanvasLayer or node is Control:node.visible=false
    var sk=E.skeleton_of(room._model)
    var player=room._player
    player.speed_scale=0.0
    var distance=room._dist
    var path=OS.get_environment("SF3D_CLOTH_PREVIEW")
    if path.is_empty():quit(1);return
    for tag in OS.get_environment("SF3D_CLOTH_KITS").split(",",false):
        for k in room._worn:
            if k.begins_with("pauldron_"):
                for mi in room._worn[k]:mi.visible=k=="pauldron_"+tag
        E._hide_body(room._model)
        var sleeve=make_sleeves(E._skin_mesh(room._model),sk)
        if sleeve==null:quit(2);return
        for clip in ["GreatSlash","GuardIdle"]:
            player.play(clip,0.0)
            var frames=range(40) if clip=="GreatSlash" else [0]
            if OS.get_environment("SF3D_CLOTH_QUICK")=="1" and clip=="GreatSlash":frames=[17,13,26]
            for frame in frames:
                player.seek(frame/30.,true)
                sk.force_update_all_bone_transforms()
                await process_frame
                for view in ["near","far"]:
                    room._target=room._bone_world(sk,"LeftShoulder" if view=="near" else "Spine")
                    room._yaw=deg_to_rad(65 if view=="near" else 38)
                    room._dist=distance/(3.8 if view=="near" else .93)
                    room._pitch=.05 if view=="near" else -.32
                    room._place_camera()
                    for state in ["off","on"]:
                        sleeve.visible=state=="on"
                        await process_frame
                        await RenderingServer.frame_post_draw
                        var file="%s/%s_%s_%s_%s_%02d.jpg"%[path,tag,clip,view,state,frame]
                        if root.get_texture().get_image().save_jpg(file,.96)!=OK:quit(3);return
        sleeve.free()
        print("PREVIEW_OK ",tag)
    quit()
