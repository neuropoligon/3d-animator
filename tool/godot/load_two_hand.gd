extends RefCounted

# Loads an external SF3D GLB. The weapon and any bow shape keys are embedded.
# The sampling rate is for conversion only, independent of the game's frame rate.
const SAMPLE_RATE := 192.0

# //#GPT: preserve the contact between both hands during the fast part of a stride.
static func instantiate(path: String, action: StringName, repeat: bool = true) -> Node3D:
    var doc := GLTFDocument.new()
    var state := GLTFState.new()
    var err := doc.append_from_file(path, state)
    if err != OK:
        push_error("Could not read %s (%s)" % [path, error_string(err)])
        return null
    var body := doc.generate_scene(state, SAMPLE_RATE) as Node3D
    if not body:
        push_error("Could not create " + path)
        return null
    var players := body.find_children("*", "AnimationPlayer", true, false)
    var player := players.front() as AnimationPlayer if not players.is_empty() else null
    if not player or not player.has_animation(action):
        push_error("Missing clip %s in %s" % [action, path])
        body.free()
        return null
    var clip := player.get_animation(action)
    clip.loop_mode = Animation.LOOP_LINEAR if repeat else Animation.LOOP_NONE
    player.play(action)
    player.advance(0.0)
    return body
