# Asset toolkit API

One line per public name: `module.function(args) -> return: purpose`. Read this, not the source. Everything runs inside Blender (`bpy`) except `cli.py engine smoke`, `source`, `provenance` and `usage`. Units: metres, +Z up, front faces -Y. `obj` is a Blender mesh object, `arm` an armature object. A trailing `=` means the argument has a default. `import`: `from asset import geometry as geo, ...`. Each `*_issues` returns a list of strings; empty passes.

## CLI (`asset/cli.py`)
- `validate <manifest.json> [--contract CLASS] [--override FILE] [--legacy FILE] [--report F]` -> PASS | FAIL: reason: manifest checks; `--legacy FILE` is the game's legacy list (see ## legacy): a listed manifest is reported as `LEGACY: <name>: <reason> (source: ...; not checked: ...)` and checked only for what it can show; `--contract prop|weapon|character|building|environment` adds one issue per breach of `asset/contracts/classes/<class>.json` (triangle budget, texture edge sizes, minimum LODs, rig needed, engine preset in `engines`); `--override FILE` is the game's own JSON, keys replace the defaults (`max_triangles`, `texture_sizes`, `min_lods`, `rig_required`, `engine`, and the `lod.adaptive_chain` targets `lod_max_deviation`, `lod_max_normal_angle`, `lod_thin`), never edit the toolkit files; `contract_issues(path, class, override=None, engine=True)` in `asset.validate` (`engine=False` skips the engines entry); run with `bash scripts/blender.sh asset/cli.py validate ...`
- `engine smoke [--engines unity unreal godot] [--report F]` -> PASS | FAIL: reason: import fixtures into real engines; system Python
- `source <name> [--provider meshy|tripo|polyhaven] [--prompt P] [--yes] [--blender] [--out assets] [--registry assets.md] [--report F]` -> PASS | FAIL: one model through the owner's provider only, then the assets.md row; system Python, network. The provider is `--provider`, else the `ASSET_PROVIDER` variable, else an `asset_provider: <name>` line in `.ai/PROJECT.md` (searched from the current folder up to the repository root); none set: FAIL naming those three places. No default and no fallback: a missing key, a short balance or a provider error is a FAIL naming that provider. Paid steps stop with "needs the owner's yes" until `--yes`. Poly Haven is CC0 only; no match: FAIL with a link to ask the owner. Meshy and Tripo also write `<out>/<name>/provenance.json`. `--free` is a deprecated alias of `--provider polyhaven`. Tripo here is the OpenAPI path: it bills the Tripo OpenAPI account (`TRIPO_API_KEY`), not the Tripo Studio subscription that the Tripo MCP uses.
- `source <name> --record SOURCE --licence L [--blender] [--provider meshy|tripo --task-id ID --prompt P --model M --reference reference.json] [--accepted] [--out assets] [--registry assets.md] [--report F]` -> PASS: only writes the row (a model the owner fetched by hand); with `--provider` (a model made through the Meshy or Tripo MCP) it also writes `<out>/<name>/provenance.json`, cost from the usage ledger line with that task id, else null; `--accepted` (needs `--provider` and `--task-id`) marks that usage ledger line accepted, the count behind EUR per accepted asset
- `reference record <image> --entry E --image-id I --pose tpose|stance|none [--out .] [--report F]` -> PASS | FAIL: writes `<out>/reference.json` `{path, sha256, entry, image_id, pose, date (UTC)}` for a LorEvolve image the agent saved; FAIL for a missing image or a blank entry or image id; the toolkit never fetches from LorEvolve. `source --record --provider meshy|tripo --reference reference.json` puts that block in `provenance.json` (`reference`; the key is absent otherwise)
- `profile <provider> <class> [--parts N] [--override F] [--contract-override F] [--report F]` -> PASS | FAIL: loads `asset/profiles/<provider>/<class>.json` (with the game's `--override` keys), picks the model by its rules (`--parts`), checks it with `generation.profile_issues` against the class contract (with `--contract-override`); the report holds the selected profile
- `correct <model.glb|.gltf|.fbx|.blend> --provider meshy|tripo --class prop|weapon|character|building|environment [--override F] [--out D] [--report F]` -> PASS | FAIL: reason: runs `asset/recipes/<provider>.json` on every mesh (vertices welded first) and writes the corrected `<out>/<model>.glb` unless rejected; FAIL names each refused step or reject rule; the report holds one `recipe.run` report per mesh; `--override FILE` is the game's JSON, keys `steps`/`reject`/`why` replace the recipe's; run through `scripts/blender.sh`
- `palette <albedo> --reference IMAGE|reference.json [--mask M --out FILE] [--max-distance N] [--report F]` -> PASS | FAIL: reason: palette distance of the albedo to the reference; with `--out` writes the corrected texture there (masked gain and hue, the original is never overwritten) and reports before/after; FAILs on baked shading in the result (or the albedo when not correcting), a distance above `--max-distance`, or a bad input; run through `scripts/blender.sh`
- `produce <job.json> [--report F]` -> PASS | WAIT: next step | FAIL: reason: one asset through every stage (see ## produce) for the job's provider; without an `input` it writes `<out>/plan.json` (the adapter's `mcp`/`rest` call and cost) and prints `WAIT: ...` with exit 0; the report defaults to `<out>/report.json`; run through `scripts/blender.sh`
- `provenance [folders=assets] [--registry assets.md] [--legacy FILE] [--report F]` -> PASS | FAIL: every file has a row (its name before the first dot, or a parent folder, else a glob row covering it) with source and licence; skips .meta/.import/.uid and hidden files; FAIL for a Meshy or Tripo row with no `provenance.json` in the asset folder (CC0 rows need none), unless `--legacy FILE` lists it: then one `LEGACY: <name>: <reason> ...` line per row and no FAIL. Glob row: a Name cell holding `` `glob:<pattern>` `` (one or more), e.g. ``| Sound effects (`glob:Assets/Audio/sfx/`) | Kenney | ... |``: the pattern is matched, ignoring case, against the file path relative to the registry's folder with `fnmatch` (`*` also crosses folders; a pattern ending in `/` covers everything under that folder); exact-name rows win, and a row without `glob:` keeps the exact-name match
- `usage [--report F]` -> PASS | FAIL: prints one line per provider (meshy, tripo, google, elevenlabs): allowance, estimated and actual spend "this machine" (the ledger), balance "account" (Google: "no API: check the provider's page"); FAIL when estimated passes the allowance; system Python, network for balances; then per provider with ledger lines: credits per operation, EUR per credit, EUR spent this period (calendar month) and EUR per accepted asset from the owner's `plans.json`, or "no plan price set" with credit figures only
- `usage reconcile [--report F]` -> PASS | FAIL: takes a balance snapshot per provider (`balances.jsonl`), matches each balance drop between snapshots to the ledger lines in that window and FAILs with the credits no line explains (another task, or a call not logged)
- `sprite <model> [--angles 8] [--anims A B] [--frames 8] [--size 128] [--elevation 30] [--out D] [--report F]` -> PASS | FAIL: one sheet per clip, row per angle, column per frame, then sprite-check; run through `scripts/blender.sh`
- `atlas <sheets...> --engine godot|rpgmaker|unity --out D [--angles 8] [--frame WxH] [--res res://] [--report F]` -> PASS | FAIL: packs `sprite` sheets (checked first) into the engine files, see ## atlas; run through `scripts/blender.sh`
- `sprite-check <sheet.png> --frame WxH [--grid CxR] [--report F]` -> PASS | FAIL: frame size, grid, transparency, empty or clipped frames; run through `scripts/blender.sh`
- `animation-check <model.glb|.fbx|.blend> --type humanoid|quadruped [--out D] [--report F]` -> PASS | FAIL: the model's clips against `contracts/animations/<type>.json` (missing required clips, loop seam, root motion, foot slide with the distance); report has per-clip metrics; writes one preview strip PNG per clip to `--out` (default `asset/out/animation-check/<model>_<clip>.png`); run through `scripts/blender.sh`
- `licence <provider> [--route R] [--project D=.] [--report F]` -> PASS | FAIL: licence: ...: may this route be used for the project found from D (see `common/licences.py`).

## asset (package)
- reset_scene(force=) -> scene: factory settings, metric units; refuses in an interactive Blender
- toolkit_commit() -> str: ref of this copy (REF file, git, or "unknown")

## geometry
- box(name,size,location=) / rect(half_x,half_y) -> obj / outline: block, loft section
- loft(name,sections,tip=) -> obj: join (z, [(x,y)..]) sections along +Z
- lathe(name,profile,segments=) -> obj: revolve (radius,z) profile
- mesh_object(name,verts,faces) -> obj: mesh from raw data
- recalc_normals(obj) -> None: faces outward
- bevel(obj,width,segments=,angle=) -> modifier: live bevel on sharp edges
- smooth_by_angle(obj,angle=) -> None: smooth shading, sharp edges kept
- weighted_normals(obj) -> modifier: area-weighted normals
- triangulate(obj,quad_method=,ngon_method=) -> None: keeps corner normals
- clean(obj,merge_distance=) -> None: merge doubles, drop loose parts
- repeat(obj,count,offset) -> [obj]: spaced copies
- mirror_seam(obj,axis=,tolerance=) -> obj: close a half shape across the mirror plane
- mirror_copy(obj,axis=) -> (obj, twin): finished solid and its mirror
- shells(obj) -> int: separate pieces
- apply_modifiers(obj) / apply_transforms(obj) -> None: bake stack / world transform
- pivot_to_origin(obj,point=) -> None: move pivot
- bounds(objects) -> (min, max): world box
- uv_unwrap(obj,angle=,margin=) -> None: smart project
- export_copy(objects,name,collection=,triangles=) -> obj: one joined triangulated export mesh
- batch(objects,name,collection=) -> obj: join copies, modifiers applied

## carve (also re-exports boolean)
- difference(target,cutters,solver=,keep_cutters=,check=,expect_shells=) -> target: cut; result checked
- union(target,others,solver=,keep_others=,check=,expect_shells=) -> target: join as one solid
- intersect(target,other,solver=,keep_other=,check=,expect_shells=) -> target: keep the shared part
- finish_edges(obj,width,segments=,angle=,limit=,check=) -> report: bevel cut edges
- engrave(obj,faces=,width=,depth=,border=) / emboss(...,height=) -> None: sink or raise a recess
- engrave_profile(obj,path,width,depth,plane=,solver=,check=,surface=,floor=) -> report: groove along a 2D path

## uv
- unwrap(obj,angle=,padding=,size=,uniform=) -> None: smart project, even scale, pack (padding in pixels)
- pack(obj,padding=,size=,rotate=,scale=) -> None: repack islands
- texel_density(obj,size=) -> {min,max,mean,spread}: texels per metre
- set_texel_density(obj,texels_per_metre=,size=,padding=) -> None: rescale UVs
- uv_bounds(obj) -> (u0,v0,u1,v1) | None

## materials
- pbr(name,base_color,metallic=,roughness=,inputs=) -> material: one Principled BSDF
- metal / leather / wood(name,base_color=,roughness=,...) -> material: procedural look
- principled(mat) -> node | None
- hex_color(code) -> (r,g,b): '#rrggbb' sRGB to linear
- METALS: dict of measured linear base colours

## bake
- setup(scene=,samples=,seed=) -> None: Cycles CPU, fixed seed
- bake_map(low,kind,out_dir,name=,high=,size=,samples=,cage_extrusion=,max_ray_distance=,cage=) -> Path: one PNG
- bake_maps(low,maps=,high=,out_dir=,name=,size=,samples=) -> {map: Path}: several maps
- pack_metallic_smoothness(metallic,roughness,path) -> Path: Unity layout
- pack_orm(ao,roughness,metallic,path) -> Path: glTF/Unreal layout
- baked_material(name,maps) -> material: driven by baked maps

## render
- studio(engine=,samples=,resolution=,transparent=,seed=) -> camera: CPU Cycles, studio world, lights
- frame(camera,lo,hi,view=,margin=) -> None: fit box lo..hi; VIEWS: front, back, side, top, three_quarter, isometric
- render(path) -> Path: PNG of scene camera
- reference_views(objects,out_dir,name,views=,detail=,detail_view=) -> [Path]: named view renders
- clip_strip(arm,action,path,count=6,view="side"): one PNG of count poses of a clip left to right from one fixed camera, rig drawn as sticks; call studio(resolution=cell size) first -> Path
- comparison_views(obj,out_dir,name,baked_material,views=,detail=,detail_view=) -> pairs: own vs baked material
- detail_views(objects,out_dir,name,regions,views=,material=) -> [Path]: close crops
- difference(first,second) -> (mean,max): channel difference of two image lists

## sprite
- load(model) -> [mesh objects]: empty scene, import .glb/.gltf/.fbx or open .blend
- clips(names=) -> [action]: all actions, or one per name (exact, else substring)
- play(action) -> None: only this action plays, NLA muted
- sheets(model,out_dir,angles=,anims=,count=,size=,elevation=,samples=) -> {clip: Path}: transparent PNG sheets, shared framing
- sheet_issues(path,frame,grid=) -> [issues]

## atlas (`atlas.py`; clip = sheet file name without `.png`, so `sprite` sheets give `<model>_<clip>`; sheets need the same `--angles` and frame size)
- Directions per angle row: 4 angles down,left,up,right; 8 angles down,down_left,left,up_left,up,up_right,right,down_right (row 0 faces the camera, then counter-clockwise from above; the model faces screen-left at row angles/4); other counts a0,a1,...
- godot: `atlas.png` (sheets stacked top to bottom) + `frames.tres` (SpriteFrames, load in Godot 4): one animation per clip and direction named `<clip>_<dir>`, one AtlasTexture per frame, 8 fps, looping; texture path is `--res` + `atlas.png` (default `res://atlas.png`: put both files in the project root, or pass `--res res://folder/`)
- unity: `atlas.png` + `atlas.json`: `sprites` has one `{name: <clip>_<dir>_<frame>, rect: {x,y,w,h}}` per frame; origin is bottom-left (Unity's), `animations` maps `<clip>_<dir>` to its sprite names. No `.meta` files: slice in the Sprite Editor or from the JSON in an editor script (SpriteMetaData.rect, one per entry, alignment Center)
- rpgmaker (MZ): one `$<clip>.png` per sheet (`$` prefix = single character, no tile-size cut), 3 columns x 4 rows of the frame size (3*fw x 4*fh); rows down,left,right,up taken from angle rows 0, N/4, 3N/4, N/2, so it FAILs without 4 or 8 (multiple of 4) angles. Columns are frames 0, max(1,n//4), max(2,n//2) of the n-frame clip (8 frames: 0,2,4): MZ plays columns 0,1,2,1 with column 1 idle, so a loop gives contact, passing, opposite contact. Fewer than 3 frames FAILs. MZ has no engine file; copy the PNGs into `img/characters/`. Passes `sprite-check --grid 3x4`
- atlas(sheets,engine,out,angles=,frame=,res=) -> (issues, report): report has engine, atlas/engine_file or characters, size, frame, animations {name: frame count}
 (stdlib; ledger `${AI_TOOLKITS_STATE:-~/.ai-toolkits}/usage.jsonl`, allowances `$AI_TOOLKITS_ALLOWANCES` or `<state>/allowances.json`, owner-edited, read-only to code) Plans: `<state>/plans.json`, owner-edited, read-only to code: `{"meshy": {"plan": "Pro", "eur_per_month": 20, "credits_per_period": 1000, "expires": "2026-12-31"}}`. Prices: `common/prices.json`, `{provider: {operation: {model: {credits, source, checked, verified}}}}`, read by `Provider.price` (`common/prices.py`).
- PRICES: provider -> cost, unit, source URL, check date (`checked` None = unverified; Tripo prices are benchmark credits, unverified)
- allowances(env=) -> {provider: number}; {} when no file; ValueError when malformed
- log_call(provider,units,estimated,task_id=,repo=,issue=,env=) -> id: append a line, actual null
- settle(id,actual=,task_id=,env=) -> None: fill actual; estimated stays
- entries(env=), totals(env=) -> {provider: {estimated, actual}}, refusal(provider,cost,env=) -> reason | None
- report(balances=,env=) -> (issues, rows), lines(rows) -> [text]
## source (system Python, stdlib; `import source` from asset/, or `from asset import source` in Blender)
- source(name,out,registry,prompt=,env=,yes=,free=,processing=,provider=,start=".") -> (issues, report): the provider comes from providers.resolve; each paid call is logged in the usage ledger (estimated before, actual from the balance difference after); refused, even with yes, when it would pass the allowance
- providers.resolve(flag=None, env=None, start=".") -> (name, where): flag > ASSET_PROVIDER > .ai/PROJECT.md `asset_provider:`; ValueError when none is set or the name is unknown. providers.get(name, env) -> the adapter.
- providers.base.Provider: `name`, `label`, `licence`, `key_variable`, `capabilities` {operation: default model}; `price(op, model=None)` -> {cost, unit}; `balance()`; `plan(job)` -> {provider, operation, model, cost, unit, balance} or ProviderError; `submit(job)` -> {file, task_id, model, ...}; `record(result)` -> {source, licence, model}. A job is {provider, operation, model, settings, reference, prompt, name, out}, plus an optional `class`. Pose gate: `plan` raises ProviderError when `class` has `rig_required` in `contracts/classes/<class>.json`, `reference` (a reference.json dict) has a pose other than `tpose`, and the adapter's `native_pose` is False (Meshy True, Tripo and Poly Haven False); no `class` or no `reference`: no gate. `reference.pose_issues(class_or_job, reference, adapter)` -> [issues]; `reference.record(image, entry, image_id, pose, out)` -> (path, data); `reference.load(path)` -> dict.
- providers.meshy.Meshy (`providers/meshy.py`, request builders in `providers/meshy_ops.py`): operations `text-to-3d`, `image-to-3d`, `multi-image-to-3d`, `auto-split`, `remesh`, `rig`, `animate`. Job for the native ones: {operation, model (image ops: the profile's), settings (the generation profile, `generation.load`), class, reference (reference.json dict; image-to-3d), images (1-4 paths; multi-image-to-3d), input_task_id (auto-split, remesh, rig), rig_task_id + action_ids (animate), out, prompt}. `plan(job)` adds `mcp` {tool, arguments} (meshy_image_to_3d: file_path, ai_model, model_type smart-topology for meshy-t2/t2.5, target_polycount (+should_remesh on a standard model), topology, pose_mode when the profile sets it, should_texture, texture_model, texture_resolution 2k|4k|8k from texture_size, enable_pbr) and `rest` {method, url, body} (`https://api.meshy.ai/openapi/v1/{image-to-3d|multi-image-to-3d|print/split|remesh|rigging|animations}`; local images as data URIs; None for animate with several action_ids). Never planned: auto-split without profile `segmentation` (a string of part names: by_parts, else auto), remesh without `target_polycount`, rig and animate for a class whose contract has no `rig_required`; meshy-n1 with PBR or 4K/8K, smart topology on multi-image. Prices: image-to-3d meshy-t2/t2.5 15, meshy-7.1/latest 30 textured (20 mesh only), remesh 5, auto-split 10, rig 5, animate 3 per action (`common/prices.json`). `plan` is also refused (ProviderError `refused: ...`) when the estimate passes the allowance (`usage.refusal`). Without `MESHY_API_KEY` the native plans still run (the MCP route needs no key): `rest` is None and `balance()` None; `billing` {mcp: the account the Meshy MCP server is signed into, rest: the account behind `MESHY_API_KEY`} says which account each route bills; text-to-3d is REST only and needs the key. `submit` runs the REST request (key needed, `base.http`/`base.fetch`). `record(result)` takes {operation, task_id (or id), model, settings, model_urls | result.*_glb_url | file, out, cost, actual, reference, prompt, entry} and returns {source, licence, model, task_id, operation, settings, file, provenance}: copies a local file or downloads with `base.fetch` into `out`, writes `out/provenance.json` (adds `operation` and `settings`, without local paths, when given) and settles ledger line `entry`. MCP is the primary route: the agent calls the tool in `mcp`, then `record`s its result. Fixtures `asset/tests/fixtures/providers/meshy/` are synthetic, from docs, except `meshyrig_bones.json` (bone names and parents recorded from a real Meshy rig output).
- providers.tripo.Tripo (`providers/tripo.py`, request builders in `providers/tripo_ops.py`): operations `text-to-3d` (OpenAPI REST), `image-to-3d`, `multi-image-to-3d`, `segment`, `smart-low-poly`, `texture`, `remesh`; no native pose mode (a character needs a tpose reference). Two accounts, never mixed, named in `plan` as `billing` {mcp, rest}: the MCP tools bill the Tripo Studio subscription (needs no key; ids are Studio model UUIDs), REST bills the separate Tripo OpenAPI account (`TRIPO_API_KEY`, `https://api.tripo3d.ai/v2/openapi`; ids are OpenAPI task ids). Job for the native ones: {operation, model (image ops: the profile's; a rule may switch it via `generation.select`), settings (the profile), class, reference (image-to-3d, texture), images (2-4 paths: front, left, back, right; multi-image-to-3d), source_model_id (Studio model id; segment, smart-low-poly, texture, remesh), input_task_id (OpenAPI task id; their REST form), part_names (smart-low-poly, from `tripo_get_model_asset`), idempotency_key (default: a hash of the request), out, prompt}. `plan(job)` adds `mcp` {tool, arguments, uploads} (tripo_image_to_model / tripo_multiview_to_model: family hd|smart_mesh and model_version from the model (v3.1-hd: hd v3.1-20260211; smart-mesh-p1: Nexus-v1.0-20260214, triangles only; smart-mesh-p2.0: Nexus-v2.0-20260801), face_limit, quad from topology, texture (false when texture_model is "none", then no pbr, texture_quality or delight), texture_quality standard|detailed|extreme from texture_size, pbr, delight, image_key or front/left/back/right = `<object_key of upload N>`; tripo_segment_model only with profile `segmentation` (simple|balanced|detailed, else balanced); tripo_smart_low_poly_model face_limit 500-20000 (quad 10000), do_bake; tripo_texture_model texture_quality, delight, image_key; tripo_remesh_model face_limit 500-50000; every call an idempotency_key). `uploads` are the MCP upload steps: `tripo_create_image_upload_grant` {content_type, size_bytes}, HTTP PUT to upload_url, then the object_key replaces the placeholder. `rest` {method POST, url `/task`, body {type image_to_model | multiview_to_model | mesh_segmentation | highpoly_to_lowpoly | texture_model, file(s) {type, file_token `<image_token of upload N>`}, ...}, uploads [POST `/upload`]} is None without `TRIPO_API_KEY`, for Smart Mesh and remesh, and for a native operation without input_task_id. Prices (`common/prices.json`, benchmark credits from woo-rts#487, unverified): image-to-3d v3.1-hd 25, smart-mesh-p1 45, smart-mesh-p2.0 110 (also text_to_model for text-to-3d); multi-image-to-3d, segment, smart-low-poly, texture and remesh have no source, so stay unpriced and `plan` refuses them (`no price for tripo ...`). `plan` is also refused when the estimate passes the allowance (`usage.refusal`). `submit` runs the REST request on the OpenAPI account (uploads, POST, polls, `base.fetch`). `record(result)` takes {operation, task_id, model, model_id (Studio), settings, model_url (tripo_get_model_asset) | data.output (REST) | file, out, cost, actual, reference, prompt, entry} and returns {source, licence, model, task_id, operation, settings, file, provenance}: writes `out/provenance.json` (settings without upload keys, plus model_id) and settles ledger line `entry`. Fixtures `asset/tests/fixtures/providers/tripo/` are synthetic, from the MCP tool schemas and the OpenAPI docs.
- generation (profiles, stdlib): `asset/profiles/<provider>/<class>.json` = {provider, class, operation (the adapter operation), model, face_limit (Tripo) or target_polycount (Meshy), topology (triangle|quad), texture_size, texture_model, pbr, delight, segmentation, pose_mode, rules [{when: {min_<fact>: n | <fact>: value}, model, why}], why {field: source URL}}. The agent picks the profile, the owner the provider; games override keys with their own file, never edit these. `load(provider, class, override=None)` -> dict (ValueError); `select(profile, facts=None)` -> the profile with the first matching rule's model (facts e.g. {"parts": 12}); `models(provider, operation)` -> every model a profile names; `profile_issues(profile, class, override=None)` -> [issues] (also `validate.profile_issues`): face limit over `max_triangles` (a quad counts as two), texture size not allowed, a model without a `common/prices.json` price, a field without a URL in `why`. `plan(job)` accepts the default model or any model `models()` names for that operation.
- balances(env) -> {provider: balance or reason}: the providers' own account balances, read-only
- record(registry,name,source,licence,processing=) -> None: write or update a row, keep its Issue
- record_provenance(out,name,provider,task_id=,prompt=,model=,licence=,env=) -> path: write `<out>/<name>/provenance.json` for an MCP-made model; cost from the ledger line with that task id
- provenance.write(folder,provider,model_version,task_id,prompt,licence,estimated=,actual=,unit=,reference=) -> path: write `folder/provenance.json`. Schema: `{provider, model_version, task_id, prompt, estimated_cost, actual_cost (null when unknown), unit, licence, date (UTC), toolkit ("<asset.__version__>+<git commit>"), file, sha256, reference (only when given: the reference.json block)}`; reusable for any provider
- rows(registry) -> [dict]: Name, Source, Processing, Licence, Issue
- provenance_issues(registry,folders,legacy=None,notes=None) -> [issues]: `legacy` is `legacy.load(path)`; LEGACY lines go to `notes`
- covers(row,where) -> bool: the row's `` `glob:` `` patterns match `where` (lower-case path relative to the registry's folder)

## rig
- bone(name,head,tail,parent=,roll=,connect=,deform=,collection=) -> dict: bone as plain value
- chain(names,points,parent=) -> [dict]: connected bones
- mirror(bones,axis=) -> [dict]: add .R twin of every .L bone
- armature(name,bones,collection=) -> arm: build from dicts
- organize(arm,groups) -> None: bone collections {name: [bones]}
- skeleton(arm,decimals=) -> [(name,parent,head,tail,roll,deform)]: stable record
- bind(mesh,arm,weights=,max_influences=) -> None: parent with auto or scripted weights
- weights(mesh) -> [{group: weight}]: per vertex
- examples/rigs.py: humanoid_bones() / quadruped_bones() -> [dict] and humanoid(name=) / quadruped(name=) -> arm, passing their contracts; walk(arm,name=,loop=,length=) -> action: 24-frame walk in place on a humanoid(), the test clip for retargeting

## autorig (`autorig.py`; free humanoid auto-rig: T-pose only, facing -Y, +Z up, left on +X, modifiers applied)
- landmarks(mesh) -> {name: (x,y,z)}: world-space joints from bounds and cross-sections (edge/plane crossings split into runs at gaps over GAP 0.02 x height): crotch = first height where the two leg runs merge, hips HIP_RISE 0.1 of crotch-to-neck above it; ankle = first height where the leg's Y run is under ANKLE 0.6 x foot length, toe = foot's lowest Y; arm height = mean Z of the outer ARM_TIP 0.05 x height, shoulder = first X walking in from the tip where the Z run passes SHOULDER 2 x the median arm thickness; elbow/wrist at ELBOW 0.43 / WRIST 0.83 of shoulder-to-tip, knee halfway hip-to-ankle (proportions of examples/rigs.py); neck base = first height above the arms under NECK 0.6 x torso width, head base where it widens past HEAD 1.3 x the narrowest neck (else HEAD_FALLBACK 0.3), head top = top. Keys: hips, neck, head, head_top, head_front, and Left/Right + hip, knee, ankle, toe, clavicle, shoulder, elbow, wrist, hand_tip. ValueError naming the landmark: no two legs, X extent under T_POSE 0.6 x height (arms down), feet reaching farther behind the ankle than in front (facing +Y), no shoulder or neck
- bones(marks) -> [dict]: the humanoid contract's 24 bones, roll 0, head_end/headfront non-deform, as humanoid_bones()
- place(mesh,name=,collection=) -> arm: rig.armature(name, bones(landmarks(mesh))); passes `rig_contract_issues(arm,'humanoid')`; scene unchanged on ValueError
- preflight(mesh) -> {fused: [issues], open: [issues]}: `fused_surface_issues` on a copy after `repair.split_overshared_edges`, and the open-edge line of `mesh_issues`; mesh unchanged (`autorig_weights.py`, re-exported)
- unweighted(mesh,arm) -> [vertex index]: no weight of at least rig.MIN_WEIGHT on a deform bone
- weigh(mesh,arm,donor=None,max_unweighted=MAX_UNWEIGHTED 0.01,max_influences=4) -> {status "PASS"|"FAIL", method "heat"|"donor"|None, vertices, preflight, heat_unweighted, donor_unweighted, filled, reason}: FAIL before weighting on a fused surface (open edges only reported); bone heat (ARMATURE_AUTO); over max_unweighted (fraction of vertices) unweighted -> weights from donor (a mesh skinned to bones of the same names; DataTransfer, nearest face interpolated, world space), FAIL without one or when still over; leftovers at or under the limit copy the nearest weighted vertex; then rig.bind's limits (max_influences, sum 1) so `skin_issues` passes. A FAIL leaves the mesh as it was; ValueError when it already has an Armature modifier

## anim
- clip(arm,name,keys,loop=,interpolation=) -> action: keyed clip on its own NLA track
- clips(arm) -> [action]: in track order
- solo(arm,action,scene=) -> context manager: play only that action
- pose_at(arm,action,frame) -> {bone: (head,tail)}: world space
- deformed(mesh,arm,action,frames) -> [[positions]]: skinned vertices per frame
- frames(action,step=) -> [int]: sampled frames, last included
- fcurves(action) -> [fcurve]: all F-curves; bone_path(data_path) -> bone | None
- contract_bone_map(source_arm,type,provider=None) -> {source bone: contract bone}: source bones the rig contract names; provider=None: the contract's own names; provider="meshy": each contract bone's `meshy` name (humanoid: verified Meshy auto-rig, `tests/fixtures/providers/meshy/meshyrig_bones.json`), "unmapped" left out; ValueError when the contract has no names for provider (e.g. "tripo")
- retarget(source_arm,target_arm,bone_map,suffix=) -> {clips, unmapped_source, unmapped_target}: every source clip baked onto the target as `<clip>@<target>`; world-space rotation deltas per mapped bone, root translation scaled by rest height; frame range and woo_loop kept; ValueError on bad maps

## lod
- lod_chain(obj,ratios=,collection=) -> [obj]: `<name>_LOD0..n`, decimated
- adaptive_chain(obj,contract,ratios=,collection=) -> (lods, report): like lod_chain, per connected shell (`repair.components`): faces of `thin_faces` are kept, each shell's lowest ratio meeting the class targets is found by bisection (1/128), the rest of the budget (ratio of LOD0's triangles) is spread evenly above those ratios. Targets come from the class contract (`validate.load_contract`): `lod_max_deviation` and `lod_thin` (fractions of LOD0's bounding-box diagonal), `lod_max_normal_angle` (degrees, `normal_deviation`). report: per LOD after LOD0 {name, ratio, triangles, deviation (m), normal_angle, max_deviation (m), max_normal_angle, met, parts: [{faces, thin_faces, lowest_ratio, ratio}]}; met False when a target is missed or triangles pass the budget by over 10%. Deterministic; ValueError on bad ratios or missing contract keys, before anything changes
- thin_faces(obj,thickness) -> [face index]: faces with their own mesh within thickness metres behind them, facing back (the two sides of a leaf or rail)
- deviation(source,lod) -> m: largest surface distance
- normal_deviation(source,lod,percentile=) -> degrees
- screen_heights(count,first=,factor=) -> [float]: Unity LOD Group heights

## export
- fbx(path,objects) / fbx_rig(path,arm,meshes) -> Path: FBX with FBX_SETTINGS / with rig and clips
- gltf(path,objects) -> Path: GLB with GLTF_SETTINGS
- for_engine(engine,path,objects) -> Path: "unity" | "unreal" | "godot" preset
- provenance(generator) -> dict: generator, toolkit version, commit
- stamp(objects,info) -> None: write info as woo_<key> custom properties

## repair (edits obj.data in place; each -> {repair, status "PASS"|"FAIL", faces_before, faces_after, ...}; deleting over max_deleted (MAX_DELETED 0.25) changes nothing and FAILs with reason)
- split_overshared_edges(obj,max_deleted=) -> + interior_faces_deleted, edges_split: delete sealed faces, split other 3+ face edges per sheet
- fill_open_edges(obj,max_len=) -> + open_edges_before, open_edges_after, holes_filled, holes_skipped: fan-cap holes up to max_len m
- fix_shell_winding(obj) -> + shells, shells_fixed, faces_flipped: each shell consistent and outward
- remove_ground_plate(obj,height=,max_deleted=,tolerance=) -> + cut_at, deleted_faces: cut below the plate top (auto) and cap
- flatten_depth(obj,axis=,factor=) -> + axis, factor, depth_before, depth_after: scale the thinnest (or given) axis
- components(obj,method="shells"|"segments",segments=) -> {method, parts: [obj], faces: [int], unassigned}: segments = face-index groups or mesh objects
- fused_surfaces / fused_surface_issues: re-exported from validate

## recipe (`recipe.py`; recipes are data in `asset/recipes/<provider>.json`, any provider difference is a parameter or a reject rule)
- Recipe: `{provider, why, steps: [{run: repair name, params: {..}, only: [classes]}], reject: [{rule, check: "fused_surface_issues"|"mesh_issues", max, when: {class: [..], class_rig_required: bool}}]}`; steps are `asset.repair` functions, run in order; `when` keys all must match; `class_rig_required` comes from the class contract
- load(provider,override=None) -> recipe: the game's override file replaces `steps`, `reject` or `why`; ValueError for an unknown provider or key
- run(obj,provider,klass,override=None) -> {provider, class, steps: [repair reports], rejected, reasons}: edits obj.data in place; a refused repair (status FAIL) stops the run and rejects; then each reject rule that applies runs its check (fused check gets the class contract) and rejects when issues exceed `max`; each reason names the rule
- meshy: split_overshared_edges, fill_open_edges, fix_shell_winding; reject on any `mesh_issues`. tripo: split_overshared_edges, fix_shell_winding, remove_ground_plate (building, environment only); reject `fused_surface_issues` on a class with `rig_required`
- Not here: binding gear to hands (woo-rts `meshy_gear.py`) is game-specific placement, not a shared step; it stays in the game script

## palette (`palette.py`; image IO through bpy images and numpy, so run in Blender; the module top is stdlib only)
- Metric (the woo-rts WRTS-212/217 benchmark, `.ai/evidence/wrts-217/*/EVIDENCE.md`): 6-colour median cut of each image, each albedo colour's RGB distance (0-255) to the nearest reference colour, weighted by its texel share; texels with alpha < 0.5 or every channel < 10 are left out. Benchmarks: Great Tree Hall Tripo P2.0 19.1, HD 15.4, Meshy 17.3; Warden Tripo 32.4, Meshy 20.0
- palette(image,colours=6) -> [(rgb 0-255, share)] largest first; image is a path or a float RGBA (h, w, 4) array, top row first
- palette_distance(albedo,reference) -> float (0 = same palette); ValueError when either has no valid texel
- baked_shading_energy(albedo) -> float: median cell-to-cell luminance change (cells at most 64 x 64, at least 8 texels a side) times the cell count, over the mean luminance; smooth baked light scores high, flat material patches near 0
- baked_shading_issues(albedo,limit=0.5) -> [issues]: one issue when the energy is above limit
- correct(albedo,reference,mask=None,out=None) -> {albedo, reference, out, gain, hue_shift_degrees, masked_texels, before, after, baked_shading: {before, after}}: gain = reference / albedo median luminance (clamped 0.25-4), hue rotation = angle between their mean YIQ chroma (0 when either is near grey), clipped to 0-1; only where mask is white (path, or bool (h, w) array; None: everywhere); alpha and texels outside the mask keep their bytes. Writes `out` (default `<albedo stem>_palette.png` beside it); ValueError when out is the albedo or the reference, or the mask size differs
- read(path) -> float32 (h, w, 4); write(pixels,path) -> path (8-bit PNG)
- Not here: repainting textures, AI retexturing

## produce (`produce.py` runner and job, stdlib at the top; `produce_stages.py` one function per stage, needs bpy)
- Job JSON (paths relative to the job file): `{name, class, reference: reference.json, provider?: meshy|tripo (else ASSET_PROVIDER, else .ai/PROJECT.md; none: FAIL), prompt?, overrides?: {profile, recipe, contract} (the game's override files), input?: a recorded result for `Provider.record` ({file | model_url, task_id, model, settings, ...}, or {result: result.json}), out?: folder (default <job dir>/<name>)}`; any other key: ValueError
- produce(job_path,env=os.environ) -> report `{command, passed, issues, status PASS|WAIT|FAIL, name, class, provider, provider_from, provider_stages, stages: [{name, provider_specific, status PASS|FAIL|SKIP|WAIT, notes, issues, data}], evidence: {plan | source, provenance, export, manifest, metrics, renders}}`, also written to `<out>/report.json`
- STAGES: reference (reference.json valid, image sha256 unchanged, pose gate; loads the class contract), plan (no input: `Provider.plan` to `plan.json`, WAIT; Poly Haven has no generation profile and plans a library fetch `{operation: "library-fetch", search, asset_id, licence: "CC0", cost: 0, fetch}`), record (`Provider.record` into `<out>/source/` with `provenance.json`, then load, weld, join), correct (`recipe.run`), normalize (`geometry.clean`, `pivot_to_origin`; kept for a provider rig), uv_bake (unwrap when no UVs; albedo baked at the largest contract size not above the input's, "input has no texture: bake skipped"), palette (`palette.correct` toward a .png/.jpg reference, only with a baked albedo), lod (`lod.adaptive_chain`), rig (rig_required classes: provider rig checked by contract bone names, else `autorig.place` + `weigh`, LOD1+ with LOD0 as donor), animation (`validate.animation_report`; SKIP without clips), export (contract engine: FBX for unity/unreal, GLB for godot, read back with `fbx_issues`/`gltf_issues` when unrigged, manifest beside it), contract (`validate.contract_issues` on that manifest, so after export), evidence (turntable renders, metrics.json)
- PROVIDER_STAGES = plan, record, correct: the only stages a provider switch changes. A FAIL in reference, plan, record or correct stops the run; later failures are collected and the run goes on
- Evidence layout under `<out>`: `report.json`, `metrics.json` (rounded deterministic numbers only: mesh triangles, vertices, dimensions, bounds, fingerprint; LOD rows; rig; palette; texture size; a re-run on the same input writes the same bytes), `source/` (model + provenance.json), `textures/`, `export/<name>.fbx|.glb` + `<name>.json` manifest (+ albedo), `renders/<name>_front|side|back|three_quarter.png`; `plan.json` on WAIT
- Not here: provider calls (the agent makes the MCP call from plan.json), animation clips (animate or retarget first), engine smoke (`cli.py engine smoke`)

## licence (`licence.py`, stdlib; cli.py hook for `common/licences.py`)
- `source` and `produce` call `licences.check(provider, start)` first (start: the current folder; produce: the job file's folder); `source --record` checks `--provider`, else the `--record` source name, before the row is written.
- `provenance` FAILs on a `provenance.json` whose `licence_check.route` is not allowed for a commercial project; records without `licence_check` pass as before. `provenance.write(..., licence_check=None)` keeps the key only when given.

## legacy (`legacy.py`, stdlib; a game's list of assets made before asset 0.9.0)
- File (the game's, e.g. `Art/toolkit/legacy.json`; never written by the toolkit): `{"assets": {"<key>": {"source": "<where it came from>", "reason": "<why it is legacy>"}}}`, exactly those two non-empty strings per entry. A key without `/` names an asset (an assets.md row Name, a file name before its first dot, a folder name, a manifest `asset_id`); a key with `/` is a path suffix (`Assets/Models/manifest.json`); keys ignore case. Only listed assets are exempt
- load(path) -> {lower key: {name, source, reason}} or ValueError; find(entries,names,path=None) -> entry | None; note(entry,skipped) -> the `LEGACY:` line
- budget_issues(data,contract=None) -> (issues, counted): triangle counts of a schema-less manifest (`mesh.triangles`, or a game index `{name: {triangles}}`) are whole numbers and, with a contract, within `max_triangles`
- `validate --legacy` on a listed manifest: schema 1 without `engines` runs every check but the engines entry (not checked: engines); no `schema` runs `budget_issues` only (not checked: schema, listed files on disk, texture hashes, materials, lods, rig, engines, plus `class contract` without `--contract`); the report has `legacy {name, source, reason, not_checked}`. An unlisted manifest, a schema this toolkit does not know, or any manifest without `--legacy`, gets today's checks. In `provenance` the exemption is per listed asset: a listed file does not excuse other files of the same row. The manifest is never rewritten

- build(asset_id,mesh,materials,textures=,renders=,provenance=,checks=,passed=,rig=,lods=,budget=,engines=) -> dict
- texture_entry(path,kind,relative_to=) / engine_entry(files,kinds=) / lod_entry(lods,heights=) / rig_entry(arm) -> dict
- write(path,data) -> Path / read(path) -> dict / digest(path) -> sha256 hex
- index(folder,entries,name=) -> Path / index_entry(data) -> dict: folder index of assets

## validate (all `-> [issues]` unless noted)
- asset_report(obj,bounds=,tolerance=,materials=,max_triangles=,closed=,shells=,interior_faces=,self_intersection=,max_ngon=) -> {check: [issues]}; passed(report) -> bool
- fused_surface_issues(obj,contract=) / fused_surfaces(obj,contract=) -> [{shell, handles, allowed, axis, at, bridging_faces, faces}]: handles beyond contract["handles"] (default 0), narrowest bridge
- mesh_issues(obj,closed=) / transform_issues(obj) / bounds_issues(obj,lo,hi,tolerance=) / shell_issues(obj,expected=)
- interior_face_issues(obj) / ngon_issues(obj,max_sides=) / triangle_quality_issues(obj,min_angle=) / self_intersection_issues(obj,limit=,cells=)
- budget_issues(obj,max_triangles) / material_issues(obj,required=) / pbr_issues(mat)
- fingerprint(obj,decimals=) -> sha256 hex / stats(obj) -> dict / triangle_count(obj) -> int / shell_count(obj) -> int
- uv_issues(obj,unit_square=) / uv_island_issues(obj,size=,padding=,max_islands=,unit_square=) / density_issues(obj,target,...) / feature_size_issues(obj,size,...) / island_count(obj) -> int
- texture_issues(path,size=,color_space=,allow_flat=) / normal_map_issues(path,reference=,size=,obj=)
- fbx_issues(path,obj,tolerance=) / gltf_issues(path,obj,tolerance=)
- unreal_issues(obj) / godot_issues(obj,allow=): engine naming rules
- manifest_issues(path) / urp_issues(data) / urp_unconsumed(data) -> [(map, why)]
- bone_issues(arm,...) / skin_issues(mesh,arm,...) / clip_issues(arm,action,...) / fbx_rig_issues(path,arm,meshes,...) / rig_report(arm,meshes,...) -> {check: [issues]}
- rig_contract_issues(arm,type): one issue per required bone of `contracts/rigs/<type>.json` (`humanoid`, `quadruped`) that is missing, has another parent or a rest roll off the fixed value; extra bones pass
- rig_contract(type) -> dict: the contract; ValueError for an unknown type. Schema: `{type, description, names: {source: how its names map}, roll_tolerance (rad), why_unmapped?, bones: [{name, parent, roll (number fixes it, null frees it), unity (HumanBodyBones name or "unmapped"), godot (SkeletonProfileHumanoid name or "unmapped"), meshy? (Meshy auto-rig name or "unmapped"; humanoid only), why_unmapped?}]}`
- animation_contract(type) -> dict: `contracts/animations/<type>.json`: `{fps, root, feet, thresholds: {loop_seam_m, loop_seam_deg, foot_slide_m, foot_contact_height_m, in_place_travel_m, root_motion_min_m, root_motion_off_axis_m}, required: [clip], clips: {name: {loop, root_motion: in_place|root_motion, axis}}, default_clip}`; every limit lives there, none in code. ValueError for an unknown type
- animation_report(arm,type) -> {type, fps, thresholds, clips: {name: {frames, loop, root_motion, seam_m, seam_deg, root_travel_m, foot_slide_m}}, issues}: each issue names its clip. Loop seam = largest bone head distance and bone rotation difference between first and last frame. In place: root moves less than in_place_travel_m horizontally; root motion: travels at least root_motion_min_m along the axis ("-Y"), drifts under root_motion_off_axis_m. Foot slide: a foot (tail of a `feet` bone) within foot_contact_height_m of its own lowest point in the clip is planted; in place clips expect it at constant speed (treadmill), root motion clips expect it still; slide = largest distance from that. Loop flags are the contract's: glTF stores none, so an imported clip's `woo_loop` is gone
- lod_issues(lods,max_deviation,max_normal_angle=,tolerance=)
- draw_calls(objects) -> int / texture_memory(textures) -> bytes / budget(objects,textures=) -> dict / budget_report(objects,textures=,max_triangles=,max_draw_calls=,max_texture_mib=) -> {check: [issues]}
