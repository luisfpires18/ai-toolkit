# Engine smoke test for the Blender toolkit, run headless by asset/engines/smoke.py:
#   godot --headless --path <fixture project> --script res://smoke.gd
# Loads every GLB in the project, reports what Godot imported (and the .import settings of the textures named in
# textures.json), plays every clip in its AnimationPlayer for the clip's length and reports the final bone positions,
# and loads every SpriteFrames .tres, as JSON to the path in the SMOKE_OUT environment variable. Facts only;
# compare.py decides. Runs in _initialize, once the root is in the tree, so the AnimationPlayer can play.
extends SceneTree


func _initialize():
	var report = {"engine": "godot", "version": Engine.get_version_info()["string"], "models": {}, "textures": {},
		"playback": {}, "sprites": {}}
	for file in DirAccess.get_files_at("res://"):
		if file.ends_with(".glb"):
			report["models"][file] = model("res://" + file)
			report["playback"][file] = playback("res://" + file)
		if file.ends_with(".tres"):
			report["sprites"][file] = sprites("res://" + file)
	if FileAccess.file_exists("res://textures.json"):
		var spec = JSON.parse_string(FileAccess.get_file_as_string("res://textures.json"))
		for file in spec:
			var config = ConfigFile.new()
			if config.load("res://" + file + ".import") != OK:
				report["textures"][file] = "not imported"
				continue
			var params = {}
			for key in config.get_section_keys("params"):
				params[key] = config.get_value("params", key)
			report["textures"][file] = params
	var out = FileAccess.open(OS.get_environment("SMOKE_OUT"), FileAccess.WRITE)
	out.store_string(JSON.stringify(report, "  "))
	out.close()
	quit()


func v(p):
	return [p.x, p.y, p.z]


func model(path):
	var scene = load(path).instantiate()
	var meshes = []
	for node in scene.find_children("*", "MeshInstance3D", true, false):
		var xform = Transform3D()
		var walk = node
		while walk != null and walk != scene:
			xform = walk.transform * xform
			walk = walk.get_parent()
		var mesh = node.mesh
		var materials = []
		var centres = {}
		var triangles = 0
		var along = 0
		var against = 0
		for s in mesh.get_surface_count():
			var material = mesh.surface_get_material(s)
			var name = material.resource_name if material else str(s)
			materials.append(name)
			var arrays = mesh.surface_get_arrays(s)
			var vertices = arrays[Mesh.ARRAY_VERTEX]
			var normals = arrays[Mesh.ARRAY_NORMAL]
			var indices = arrays[Mesh.ARRAY_INDEX]
			if indices == null or indices.is_empty():
				indices = PackedInt32Array(range(vertices.size()))
			triangles += indices.size() / 3
			var centre = Vector3()
			for p in vertices:
				centre += p
			centres[name] = v(xform * (centre / max(1, vertices.size())))
			for i in range(0, indices.size() - 2, 3):
				var a = vertices[indices[i]]
				var b = vertices[indices[i + 1]]
				var c = vertices[indices[i + 2]]
				var face = (b - a).cross(c - a)
				if face.length_squared() < 1e-20 or normals == null or normals.is_empty():
					continue
				var n = normals[indices[i]] + normals[indices[i + 1]] + normals[indices[i + 2]]
				if face.dot(n) >= 0:
					along += 1
				else:
					against += 1
		var size = mesh.get_aabb().size * xform.basis.get_scale()
		meshes.append({"name": String(node.name), "triangles": triangles, "materials": materials, "size": v(size),
			"rotation": v(xform.basis.get_euler()), "scale": v(xform.basis.get_scale()), "centres": centres,
			"normals_along_winding": along, "normals_against_winding": against})
	var bones = 0
	for skeleton in scene.find_children("*", "Skeleton3D", true, false):
		bones += skeleton.get_bone_count()
	var clips = []
	for player in scene.find_children("*", "AnimationPlayer", true, false):
		for clip in player.get_animation_list():
			clips.append(String(clip))
	clips.sort()
	return {"meshes": meshes, "bones": bones, "clips": clips, "lod_group": 0}


func to_scene(node, scene):
	var xform = Transform3D()
	while node != null and node != scene:
		xform = node.transform * xform
		node = node.get_parent()
	return xform


# Each clip played from the start for its own length by the engine's AnimationPlayer, then every bone's position.
func playback(path):
	var scene = load(path).instantiate()
	root.add_child(scene)
	var skeletons = scene.find_children("*", "Skeleton3D", true, false)
	var clips = {}
	for player in scene.find_children("*", "AnimationPlayer", true, false):
		for clip in player.get_animation_list():
			var animation = player.get_animation(clip)
			player.play(clip)
			player.seek(0.0, true)
			player.advance(animation.length)
			var pose = {}
			for skeleton in skeletons:
				var xform = to_scene(skeleton, scene)
				for i in skeleton.get_bone_count():
					pose[skeleton.get_bone_name(i)] = v(xform * skeleton.get_bone_global_pose(i).origin)
			clips[String(clip)] = {"length": animation.length, "loop_mode": animation.loop_mode,
				"position": player.current_animation_position, "played": animation.length, "pose": pose}
			player.stop()
	root.remove_child(scene)
	scene.free()
	return clips


func sprites(path):
	var frames = load(path)
	if not frames is SpriteFrames:
		return "not a SpriteFrames"
	var animations = {}
	for name in frames.get_animation_names():
		var textured = 0
		for i in frames.get_frame_count(name):
			var texture = frames.get_frame_texture(name, i)
			if texture != null and (not texture is AtlasTexture or texture.atlas != null):
				textured += 1
		animations[String(name)] = {"frames": frames.get_frame_count(name), "textured": textured,
			"speed": frames.get_animation_speed(name), "loop": frames.get_animation_loop(name)}
	return animations
