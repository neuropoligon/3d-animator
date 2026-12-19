extends SceneTree
## Rendered regression test for the archer_wiry_1 Godot export with shirt,
## trousers, bracers and cuirass. Run with a GPU and --resolution 1320x864.
## Pass an optional existing directory after -- to save diagnostic frames.
## Use --goblin for the starting form, --giant for the 300 cm preset.

func _initialize():
    call_deferred("_test")

func material(sh,tex):
    var m=ShaderMaterial.new()
    m.shader=sh
    m.set_shader_parameter("map",tex)
    return m

# //#GPT: label skin by its rest position so a moving arm cannot be confused
# with the waist. Check both the main body and the sections restored on unequip.
func label_skin(body,sh):
    var v=body.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
    var g=body.mesh.surface_get_blend_shape_arrays(0)[body.find_blend_shape_by_name("goblin")][Mesh.ARRAY_VERTEX]
    var img=Image.create(256,ceili(v.size()/256.0),false,Image.FORMAT_RGBAF)
    for i in v.size():
        var p=g[i] if body.mesh.blend_shape_mode==Mesh.BLEND_SHAPE_MODE_NORMALIZED else v[i]+g[i]
        img.set_pixel(i%256,i/256,Color(p.x,p.y,p.z))
    body.set_surface_override_material(0,material(sh,ImageTexture.create_from_image(img)))

func has_skin(frame):
    frame.convert(Image.FORMAT_RGB8)
    return frame.get_data().find(255)>=0

# //#GPT: test both giant forms at the same gait times and angles.
func _test():
    var scene=load("res://lab.tscn").instantiate()
    root.add_child(scene)
    for k in 6:await process_frame
    var args=OS.get_cmdline_user_args()
    # //#GPT: run the same regression at either end of the paired skin.
    var giant=args.has("--giant") or args.has("--chitin")
    var goblin=args.has("--goblin") or giant
    var folder=args[0] if not args.is_empty() and not args[0].begins_with("--") else ""
    var failures=0
    var count=0
    var a=scene.actor
    var stage=scene.stage
    var sh=Shader.new()
    sh.code="""shader_type spatial;
render_mode unshaded,cull_disabled;
uniform sampler2D map:filter_nearest;
varying vec3 point;
void vertex(){point=texelFetch(map,ivec2(VERTEX_ID%256,VERTEX_ID/256),0).xyz;}
void fragment(){
    float x=abs(point.x),y=point.y;
    bool belt=y>.412 && y<.62;
    bool armpit=y>.645 && y<.789 && x>.071 && x<.227;
    ALBEDO=belt?vec3(1.,0.,0.):(armpit?vec3(0.,1.,0.):vec3(0.));
}
"""
    var black=StandardMaterial3D.new()
    black.albedo_color=Color.BLACK
    black.shading_mode=BaseMaterial3D.SHADING_MODE_UNSHADED
    black.cull_mode=BaseMaterial3D.CULL_DISABLED
    for m in a.meshes:
        for i in m.mesh.get_surface_count():
            m.set_surface_override_material(i,black)
        if m==a.meshes[0] or String(m.name).begins_with("covered_by_"):
            label_skin(m,sh)
    var env=stage.camera.environment
    env.background_color=Color.BLACK
    stage.viewport.msaa_3d=Viewport.MSAA_DISABLED
    for child in stage.viewport.get_children():
        if child is MeshInstance3D:
            child.visible=false
    for key in ["undercloth_shirt","trousers_wool","cuirass_leather","bracer_leather"]:
        if not a.equipment.has(key):
            push_error("Missing test item "+key)
            quit(1)
            return
        a.equip(key,false)
    await process_frame
    await RenderingServer.frame_post_draw
    if not has_skin(stage.viewport.get_texture().get_image()):
        push_error("No skin detected with clothing removed")
        quit(1)
        return
    a.equip("undercloth_shirt",true)
    a.equip("trousers_wool",true)
    a.equip("undercloth_coif",false)
    if giant:
        a.grow_to("chitinForm" if args.has("--chitin") else "giantForm",0)
        assert(a.values.height==300 and a.values.giant==100)
    for build in ["full","muscle"]:
        for pose in ["Walk","Punch","Run","Squat",""]:
            scene.change_clip(pose)
            a.apply({"lean":0,"full":100 if build=="full" else 0,"muscle":100 if build=="muscle" else 0,"evolution":0 if goblin else 100,"height":300 if giant else (100 if goblin else 230)})
            for index in 12:
                var t=(index%6)/6.0
                var yaw=[.65,-.9,1.3,2.4,-2.5,2.9][index%6]+(PI if index>=6 else 0.)
                if pose!="":scene.scrub(t)
                for armour in [false,true]:
                    for item in ["bracer_leather","cuirass_leather"]:a.equip(item,armour)
                    scene.refresh()
                    var target=Vector3(0,.6 if pose!="Squat" else .42,0)*stage.height
                    stage.camera.position=target+Vector3(sin(yaw),-.15 if index>5 else .12,cos(yaw))*1.36*stage.height
                    stage.camera.look_at(target)
                    await process_frame
                    await RenderingServer.frame_post_draw
                    var frame=stage.viewport.get_texture().get_image()
                    count+=1
                    if has_skin(frame):
                        failures+=1
                    if not folder.is_empty():
                        frame.save_png(folder+"/"+("a" if armour else "s")+build+pose+str(index)+".png")
        print(build," done")
    print("Giant" if giant else ("Goblin" if goblin else "Orc")," visible skin in ",failures," of ",count," checks.")
    quit(0 if failures==0 and count==240 else 1)
