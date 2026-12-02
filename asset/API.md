# Asset toolkit API

One line per public name: `module.function(args) -> return: purpose`. Agents read this, not source. Runs in Blender (`bpy`) except system-Python CLI commands (`engine smoke`, `source`, `provenance`, `reference`, `profile`, `usage`, `licence`). Units: metres, +Z up, front -Y. `obj` = mesh object, `arm` = armature object, trailing `=` = default arg, `from asset import geometry as geo, ...`. Every `*_issues` returns `[str]` (empty passes).

## CLI (`asset/cli.py`)
Prints `PASS`, `WAIT: <reason>` (exit 0), or `FAIL: <reason>` (exit 1); exit 2 on usage error; JSON report at `asset/out/<cmd>/report.json` or `--report F`.
- `validate <manifest.json> [--contract CLASS] [--override FILE] [--legacy FILE] [--report F]` -> PASS | FAIL: manifest checks (via `scripts/blender.sh`). `--contract prop|weapon|character|building|environment` checks `asset/contracts/classes/<class>.json` (`max_triangles`, `texture_sizes`, `min_lods`, `rig_required`, `engine`, adaptive LOD targets); `--override FILE` replaces contract keys (never edit toolkit files); `--legacy FILE` exempts listed pre-0.9.0 assets with `LEGACY: <name>: <reason> (source: ...; not checked: ...)` (see `## legacy`). `validate.contract_issues(path, class, override=None, engine=True)` (`engine=False` skips `engines`).
- `engine smoke [--engines unity unreal godot] [--report F]` -> PASS | FAIL: headless fixture import check in real engines (system Python).
- `source <name> [--provider meshy|tripo|polyhaven] [--free] [--prompt P] [--yes] [--blender] [--out assets] [--registry assets.md] [--report F]` -> PASS | FAIL: fetch/generate one model via owner's provider (`--provider` > `ASSET_PROVIDER` > `.ai/PROJECT.md` `asset_provider:`; no default/fallback), write `assets.md` row + `<out>/<name>/provenance.json` (Meshy/Tripo). System Python + network. Paid steps stop until `--yes`. `--free` = deprecated alias for `--provider polyhaven` (CC0; misses return search link). Tripo uses OpenAPI (`TRIPO_API_KEY`), not Tripo Studio MCP.
- `source <name> --record SOURCE --licence L [--blender] [--provider meshy|tripo --task-id ID --prompt P --model M --reference reference.json] [--accepted] [--out assets] [--registry assets.md] [--report F]` -> PASS | FAIL: record a hand-fetched or MCP-made model in `assets.md`; with `--provider` also writes `<out>/<name>/provenance.json` (cost from ledger line for `task-id`, else null); `--accepted` marks that ledger line accepted.
- `reference record <image> --entry E --image-id I --pose tpose|stance|none [--out .] [--report F]` -> PASS | FAIL: writes `<out>/reference.json` `{path, sha256, entry, image_id, pose, date}` for a saved LorEvolve image (never fetches from LorEvolve); pass to `source --record --reference` to embed in `provenance.json` (system Python).
- `profile <provider> <class> [--parts N] [--override F] [--contract-override F] [--report F]` -> PASS | FAIL: loads `asset/profiles/<provider>/<class>.json` (+ `--override`), applies rules (`--parts`), validates via `generation.profile_issues` against class contract (+ `--contract-override`) (system Python).
- `correct <model.glb|.gltf|.fbx|.blend> --provider meshy|tripo --class prop|weapon|character|building|environment [--override F] [--out D] [--report F]` -> PASS | FAIL: welds vertices, runs `asset/recipes/<provider>.json` (+ `--override` replacing `steps`/`reject`/`why`), writes `<out>/<model>.glb` unless rejected (via `scripts/blender.sh`).
- `palette <albedo> --reference IMAGE|reference.json [--mask M --out FILE] [--max-distance N] [--report F]` -> PASS | FAIL: measures albedo palette distance & baked-shading energy; with `--out` writes masked gain/hue-corrected texture (never overwrites original) (via `scripts/blender.sh`).
- `produce <job.json> [--report F]` -> PASS | WAIT | FAIL: runs full asset pipeline (`## produce`) via `scripts/blender.sh`; without `input` writes `<out>/plan.json` and exits 0 (`WAIT: ...`); report defaults to `<out>/report.json`.
- `provenance [folders=assets] [--registry assets.md] [--legacy FILE] [--report F]` -> PASS | FAIL: checks every asset file (skipping `.meta`/`.import`/`.uid`/hidden) has an `assets.md` row (exact name before first dot, parent folder, or `` `glob:<pattern>` `` in Name cell: case-insensitive `fnmatch` relative to registry dir, `*` crosses folders, trailing `/` matches subtree; exact wins) with source & licence, plus `provenance.json` for Meshy/Tripo rows unless in `--legacy FILE` (system Python).
- `usage [--report F]` -> PASS | FAIL: per-provider (`meshy`, `tripo`, `google`, `elevenlabs`) allowance, local ledger estimated/actual spend, account balance (`google`: `"no API: check the provider's page"`), plus monthly EUR & EUR/accepted asset from `plans.json` (system Python + network). FAILs if estimated > allowance.
- `usage reconcile [--report F]` -> PASS | FAIL: snapshots balances (`balances.jsonl`), matches drops to ledger lines, FAILs on unexplained credit drops (system Python + network).
- `sprite <model> [--angles 8] [--anims A B] [--frames 8] [--size 128] [--elevation 30] [--out D] [--report F]` -> PASS | FAIL: renders one transparent PNG sheet per clip (rows = angles, cols = frames), then runs `sprite-check` (via `scripts/blender.sh`).
- `atlas <sheets...> --engine godot|rpgmaker|unity --out D [--angles 8] [--frame WxH] [--res res://] [--report F]` -> PASS | FAIL: validates and packs `sprite` sheets into engine files (`## atlas`, via `scripts/blender.sh`).
- `sprite-check <sheet.png> --frame WxH [--grid CxR] [--report F]` -> PASS | FAIL: checks frame size, grid, transparency, empty/clipped frames (via `scripts/blender.sh`).
- `animation-check <model.glb|.fbx|.blend> --type humanoid|quadruped [--out D] [--report F]` -> PASS | FAIL: checks clips against `contracts/animations/<type>.json` (required clips, loop seam, root motion, foot slide) and writes preview strip PNGs to `--out` (default `asset/out/animation-check/<model>_<clip>.png`, via `scripts/blender.sh`).
- `licence <provider> [--route R] [--project D=.] [--report F]` -> PASS | FAIL: checks commercial licence verdict for the project found from `D` (`common/licences.py`, system Python).

## asset (package)
- `reset_scene(force=)` -> scene: factory settings, metric units; refuses in interactive Blender.
- `toolkit_commit()` -> str: ref of this copy (`REF` file, git HEAD, or `"unknown"`).

## geometry
- `box(name,size,location=)` / `rect(half_x,half_y)` -> obj / outline: block, loft section.
- `loft(name,sections,tip=)` -> obj: join `(z, [(x,y)..])` sections along +Z.
- `lathe(name,profile,segments=)` -> obj: revolve `(radius,z)` profile.
- `mesh_object(name,verts,faces)` -> obj: mesh from raw data.
- `recalc_normals(obj)` -> None: faces outward.
- `bevel(obj,width,segments=,angle=)` -> modifier: live bevel on sharp edges.
- `smooth_by_angle(obj,angle=)` -> None: smooth shading keeping sharp edges.
- `weighted_normals(obj)` -> modifier: area-weighted normals.
- `triangulate(obj,quad_method=,ngon_method=)` -> None: keeps corner normals.
- `clean(obj,merge_distance=)` -> None: merge doubles, drop loose parts.
- `repeat(obj,count,offset)` -> `[obj]`: spaced copies.
- `mirror_seam(obj,axis=,tolerance=)` -> obj: close half-shape across mirror plane.
- `mirror_copy(obj,axis=)` -> `(obj, twin)`: finished solid and its mirror.
- `shells(obj)` -> int: separate connected pieces.
- `apply_modifiers(obj)` / `apply_transforms(obj)` -> None: bake stack / world transform.
- `pivot_to_origin(obj,point=)` -> None: move pivot.
- `bounds(objects)` -> `(min, max)`: world box.
- `uv_unwrap(obj,angle=,margin=)` -> None: smart project.
- `export_copy(objects,name,collection=,triangles=)` -> obj: joined triangulated export mesh.
- `batch(objects,name,collection=)` -> obj: join copies, modifiers applied.

## carve (re-exports `boolean`)
- `difference(target,cutters,solver=,keep_cutters=,check=,expect_shells=)` -> target: cut; result checked.
- `union(target,others,solver=,keep_others=,check=,expect_shells=)` -> target: join as one solid.
- `intersect(target,other,solver=,keep_other=,check=,expect_shells=)` -> target: keep shared volume.
- `finish_edges(obj,width,segments=,angle=,limit=,check=)` -> report: bevel cut edges.
- `engrave(obj,faces=,width=,depth=,border=)` / `emboss(...,height=)` -> None: sink/raise recess along face normals.
- `engrave_profile(obj,path,width,depth,plane=,solver=,check=,surface=,floor=)` -> report: groove along 2D path (`floor` slopes walls for normal maps).

## uv
- `unwrap(obj,angle=,padding=,size=,uniform=)` -> None: smart project, uniform scale, pack (`padding` in px at `size`).
- `pack(obj,padding=,size=,rotate=,scale=)` -> None: repack islands.
- `texel_density(obj,size=)` -> `{min,max,mean,spread}`: texels/m.
- `set_texel_density(obj,texels_per_metre=,size=,padding=)` -> None: rescale UVs (never shrinks below fit).
- `uv_bounds(obj)` -> `(u0,v0,u1,v1) | None`.

## materials
- `pbr(name,base_color,metallic=,roughness=,inputs=)` -> material: one Principled BSDF.
- `metal` / `leather` / `wood(name,base_color=,roughness=,...)` -> material: procedural materials.
- `principled(mat)` -> node | None.
- `hex_color(code)` -> `(r,g,b)`: `'#rrggbb'` sRGB to linear.
- `METALS`: dict of measured linear base colours.

## bake
- `setup(scene=,samples=,seed=)` -> None: CPU Cycles, fixed seed.
- `bake_map(low,kind,out_dir,name=,high=,size=,samples=,cage_extrusion=,max_ray_distance=,cage=)` -> Path: one PNG.
- `bake_maps(low,maps=,high=,out_dir=,name=,size=,samples=)` -> `{map: Path}`.
- `pack_metallic_smoothness(metallic,roughness,path)` -> Path: Unity `_MetallicGlossMap`.
- `pack_orm(ao,roughness,metallic,path)` -> Path: glTF/Unreal ORM.
- `baked_material(name,maps)` -> material: driven by baked maps.

## render
- `studio(engine=,samples=,resolution=,transparent=,seed=)` -> camera: CPU Cycles, studio world, 3-light rig.
- `frame(camera,lo,hi,view=,margin=)` -> None: fit `lo..hi`; `VIEWS`: `front`, `back`, `side`, `top`, `three_quarter`, `isometric`.
- `render(path)` -> Path: PNG of scene camera.
- `reference_views(objects,out_dir,name,views=,detail=,detail_view=)` -> `[Path]`.
- `clip_strip(arm,action,path,count=6,view="side")` -> Path: horizontal pose strip of rig as sticks (call `studio(resolution=cell)` first).
- `comparison_views(obj,out_dir,name,baked_material,views=,detail=,detail_view=)` -> pairs: own vs baked material.
- `detail_views(objects,out_dir,name,regions,views=,material=)` -> `[Path]`: close crops.
- `difference(first,second)` -> `(mean,max)`: channel difference of two image lists.

## sprite
- `load(model)` -> `[mesh objects]`: empty scene, import `.glb`/`.gltf`/`.fbx` or open `.blend`.
- `clips(names=)` -> `[action]`: all actions or match by exact/substring name.
- `play(action)` -> None: solo action, mute NLA.
- `sheets(model,out_dir,angles=,anims=,count=,size=,elevation=,samples=)` -> `{clip: Path}`: transparent PNG sheets, shared framing.
- `sheet_issues(path,frame,grid=)` -> `[issues]`.

## atlas (`atlas.py`)
Clip = sheet stem (`<model>_<clip>`); sheets must share `--angles` and frame size.
- Directions per row (row 0 faces camera, CCW from above; screen-left at `angles/4`): 4 = `down,left,up,right`; 8 = `down,down_left,left,up_left,up,up_right,right,down_right`; others `a0,a1,...`.
- `godot`: stacked `atlas.png` + `frames.tres` (`SpriteFrames`, `<clip>_<dir>`, 8 fps looping, `--res` + `atlas.png`, default `res://`).
- `unity`: `atlas.png` + `atlas.json` (`sprites`: `{name: <clip>_<dir>_<frame>, rect: {x,y,w,h}}` bottom-left origin; `animations`: `{<clip>_<dir>: [names]}`; no `.meta`).
- `rpgmaker` (MZ): `$<clip>.png` per sheet (`3*fw x 4*fh`; rows `down,left,right,up` from rows `0, N/4, 3N/4, N/2`, requires multiple of 4 angles; cols `0, max(1,n//4), max(2,n//2)`, requires >=3 frames; passes `sprite-check --grid 3x4`; copy to `img/characters/`).
- `atlas(sheets,engine,out,angles=,frame=,res=)` -> `(issues, report)`: report has `engine`, `atlas`/`engine_file` or `characters`, `size`, `frame`, `animations {name: count}`.

## usage (`common/usage.py`, stdlib)
State dir `${AI_TOOLKITS_STATE:-~/.ai-toolkits}`: `usage.jsonl`, `balances.jsonl`, owner-edited read-only `allowances.json` (`$AI_TOOLKITS_ALLOWANCES` overrides), `plans.json` (`{"meshy": {"plan": "Pro", "eur_per_month": 20, "credits_per_period": 1000, "expires": "YYYY-MM-DD"}}`). Prices in `common/prices.json` (`{provider: {operation: {model: {credits, source, checked, verified}}}}`, read via `common/prices.py`).
- `PRICES`: provider -> cost, unit, source URL, check date (`checked=None` = unverified).
- `allowances(env=)` -> `{provider: number}` (`{}` if missing; ValueError if malformed).
- `log_call(provider,units,estimated,task_id=,repo=,issue=,env=)` -> id: append line (`actual=None`).
- `settle(id,actual=,task_id=,env=)` -> None: fill `actual`; keeps `estimated`.
- `entries(env=)` / `totals(env=)` -> `{provider: {estimated, actual}}` / `refusal(provider,cost,env=)` -> `reason | None`.
- `report(balances=,env=)` -> `(issues, rows)` / `lines(rows)` -> `[text]`.

## source (system Python, stdlib; `import source` from `asset/` or `from asset import source` in Blender)
- `source(name,out,registry,prompt=,env=,yes=,free=,processing=,provider=,start=".")` -> `(issues, report)`: resolves provider via `providers.resolve`, logs/settles paid calls, refuses if over allowance even with `yes`.
- `providers.resolve(flag=None, env=None, start=".")` -> `(name, where)`: `flag` > `ASSET_PROVIDER` > `.ai/PROJECT.md` `asset_provider:` (ValueError if unset/unknown). `providers.get(name, env)` -> adapter.
- `providers.base.Provider`: `name`, `label`, `licence`, `key_variable`, `capabilities {op: default_model}`; `price(op, model=None)` -> `{cost, unit}`; `balance()`; `plan(job)` -> `{provider, operation, model, cost, unit, balance}` or `ProviderError`; `submit(job)` -> `{file, task_id, model, ...}`; `record(result)` -> `{source, licence, model}`. Pose gate: `plan` raises `ProviderError` if class has `rig_required`, `reference.pose != "tpose"`, and `native_pose` is False (`Meshy` True; `Tripo`/`PolyHaven` False).
- `reference.record(image, entry, image_id, pose, out)` -> `(path, data)`; `reference.load(path)` -> dict; `reference.pose_issues(class_or_job, reference, adapter)` -> `[issues]`.
- `providers.meshy.Meshy` (`providers/meshy.py`, `meshy_ops.py`): ops `text-to-3d`, `image-to-3d`, `multi-image-to-3d`, `auto-split`, `remesh`, `rig`, `animate`. `plan(job)` emits `mcp {tool, arguments}` (primary route, no `MESHY_API_KEY` needed), `rest {method, url, body}` (`https://api.meshy.ai/openapi/v1/...`, `None` without key or multi-action animate), and `billing {mcp, rest}`. Rejects: `auto-split` without profile `segmentation`, `remesh` without `target_polycount`, `rig`/`animate` when not `rig_required`, `meshy-n1` with PBR/4K/8K, smart topology on multi-image, or over allowance. Prices (`common/prices.json`): `image-to-3d` `meshy-t2`/`t2.5` 15, `meshy-7.1`/`latest` 30 (20 untextured), `remesh` 5, `auto-split` 10, `rig` 5, `animate` 3/action. `submit` runs REST (`MESHY_API_KEY` required). `record(result)` fetches/copies into `out`, writes `out/provenance.json`, settles ledger `entry`.
- `providers.tripo.Tripo` (`providers/tripo.py`, `tripo_ops.py`): ops `text-to-3d` (REST), `image-to-3d`, `multi-image-to-3d`, `segment`, `smart-low-poly`, `texture`, `remesh`; `native_pose=False` (rigged classes need `tpose` reference). Separate accounts in `billing {mcp, rest}`: MCP bills Tripo Studio subscription (no key, Studio UUIDs); REST bills Tripo OpenAPI (`TRIPO_API_KEY`, task IDs). `plan(job)` emits `mcp {tool, arguments, uploads}` (upload grant -> HTTP PUT -> `object_key`), `rest {method, url, body, uploads}` (`None` without key, Smart Mesh, remesh, or missing `input_task_id`). Priced (`common/prices.json`, unverified): `image-to-3d` `v3.1-hd` 25, `smart-mesh-p1` 45, `smart-mesh-p2.0` 110 (+ `text-to-3d`); unpriced ops are refused by `plan`. `submit` runs OpenAPI REST; `record(result)` writes `out/provenance.json` (+ `model_id`) and settles ledger `entry`.
- `generation` (profiles, stdlib): `asset/profiles/<provider>/<class>.json` (`{provider, class, operation, model, face_limit|target_polycount, topology, texture_size, texture_model, pbr, delight, segmentation, pose_mode, rules [{when, model, why}], why {field: url}}`). Games override via own file, never edit toolkit. `load(provider, class, override=None)` -> dict; `select(profile, facts=None)` -> profile with first matching rule; `models(provider, operation)` -> `[str]`; `profile_issues(profile, class, override=None)` -> `[issues]` (also `validate.profile_issues`).
- `balances(env)` -> `{provider: balance | reason}` (read-only).
- `record(registry,name,source,licence,processing=)` -> None: write/update `assets.md` row, preserving Issue.
- `record_provenance(out,name,provider,task_id=,prompt=,model=,licence=,env=)` -> Path: writes `<out>/<name>/provenance.json` for MCP model.
- `provenance.write(folder,provider,model_version,task_id,prompt,licence,estimated=,actual=,unit=,reference=,licence_check=)` -> Path: writes `folder/provenance.json` `{provider, model_version, task_id, prompt, estimated_cost, actual_cost, unit, licence, date, toolkit, file, sha256, reference?, licence_check?}`.
- `rows(registry)` -> `[dict]` (`Name, Source, Processing, Licence, Issue`); `provenance_issues(registry,folders,legacy=None,notes=None)` -> `[issues]`; `covers(row,where)` -> bool (`glob:` matching).

## rig
- `bone(name,head,tail,parent=,roll=,connect=,deform=,collection=)` -> dict.
- `chain(names,points,parent=)` -> `[dict]`: connected bones.
- `mirror(bones,axis=)` -> `[dict]`: add `.R` twin for every `.L` bone.
- `armature(name,bones,collection=)` -> arm; `organize(arm,groups)` -> None: bone collections `{name: [bones]}`.
- `skeleton(arm,decimals=)` -> `[(name,parent,head,tail,roll,deform)]`.
- `bind(mesh,arm,weights=,max_influences=)` -> None: parent with auto or scripted weights (normalized, capped).
- `weights(mesh)` -> `[{group: weight}]`: per vertex.
- `examples/rigs.py`: `humanoid_bones()` / `quadruped_bones()` -> `[dict]`; `humanoid(name=)` / `quadruped(name=)` -> arm; `walk(arm,name=,loop=,length=)` -> action (24-frame walk).

## autorig (`autorig.py`; free humanoid auto-rig: T-pose, facing -Y, +Z up, left +X, modifiers applied)
- `landmarks(mesh)` -> `{name: (x,y,z)}`: joints from bounds/cross-sections (`hips`, `neck`, `head`, `head_top`, `head_front`, `Left`/`Right` + `hip`, `knee`, `ankle`, `toe`, `clavicle`, `shoulder`, `elbow`, `wrist`, `hand_tip`). ValueError naming landmark if non-T-pose, facing +Y, no two legs, or missing shoulder/neck.
- `bones(marks)` -> `[dict]`: 24 humanoid contract bones (roll 0; `head_end`/`headfront` non-deform).
- `place(mesh,name=,collection=)` -> arm: builds contract-passing armature; scene unchanged on ValueError.
- `preflight(mesh)` -> `{fused: [issues], open: [issues]}`: checks `fused_surface_issues` on a copy after `repair.split_overshared_edges` + open-edge check (`autorig_weights.py`, re-exported).
- `unweighted(mesh,arm)` -> `[vertex index]`: vertices with no deform weight >= `rig.MIN_WEIGHT`.
- `weigh(mesh,arm,donor=None,max_unweighted=0.01,max_influences=4)` -> `{status, method "heat"|"donor"|None, vertices, preflight, heat_unweighted, donor_unweighted, filled, reason}`: FAILs on fused surfaces; tries bone heat -> falls back to `donor` DataTransfer if unweighted > `max_unweighted` -> fills small leftovers from nearest weighted vertex -> caps/normalizes via `rig.bind`. Scene unchanged on FAIL; ValueError if Armature modifier already exists.

## anim
- `clip(arm,name,keys,loop=,interpolation=)` -> action: keyed clip on own NLA track.
- `clips(arm)` -> `[action]` (track order); `solo(arm,action,scene=)` -> context manager.
- `pose_at(arm,action,frame)` -> `{bone: (head,tail)}` (world space); `deformed(mesh,arm,action,frames)` -> `[[positions]]`.
- `frames(action,step=)` -> `[int]` (last included); `fcurves(action)` -> `[fcurve]`; `bone_path(data_path)` -> `bone | None`.
- `contract_bone_map(source_arm,type,provider=None)` -> `{source: contract}`: maps contract names or `provider="meshy"` (verified Meshy bones; skips `"unmapped"`; ValueError if provider unmapped).
- `retarget(source_arm,target_arm,bone_map,suffix=)` -> `{clips, unmapped_source, unmapped_target}`: bakes `<clip>@<target>` with world rotation deltas and height-scaled root translation; keeps range & `woo_loop`.

## lod
- `lod_chain(obj,ratios=,collection=)` -> `[obj]`: `<name>_LOD0..n`, collapse-decimated.
- `adaptive_chain(obj,contract,ratios=,collection=)` -> `(lods, report)`: per-shell (`repair.components`) bisection keeping `thin_faces` and meeting contract `lod_max_deviation`, `lod_thin`, `lod_max_normal_angle` targets, spreading remaining budget across shells. Report per LOD1+: `{name, ratio, triangles, deviation, normal_angle, max_deviation, max_normal_angle, met, parts}`. Deterministic; ValueError on bad inputs before mutating.
- `thin_faces(obj,thickness)` -> `[face index]`: back-facing opposite surface within `thickness` m.
- `deviation(source,lod)` -> m; `normal_deviation(source,lod,percentile=)` -> deg; `screen_heights(count,first=,factor=)` -> `[float]`.

## export
- `fbx(path,objects)` / `fbx_rig(path,arm,meshes)` -> Path (`FBX_SETTINGS` / `FBX_RIG_SETTINGS`).
- `gltf(path,objects)` -> Path (`GLTF_SETTINGS`, slides clips to time 0).
- `for_engine(engine,path,objects)` -> Path: `"unity"` | `"unreal"` | `"godot"`.
- `provenance(generator)` -> dict (`generator`, toolkit version, commit); `stamp(objects,info)` -> None (`woo_<key>` custom properties).

## repair
Edits `obj.data` in place; each returns `{repair, status "PASS"|"FAIL", faces_before, faces_after, ...}`. Deleting > `max_deleted` (`MAX_DELETED=0.25`) reverts and returns FAIL.
- `split_overshared_edges(obj,max_deleted=)` -> `+ interior_faces_deleted, edges_split`.
- `fill_open_edges(obj,max_len=)` -> `+ open_edges_before, open_edges_after, holes_filled, holes_skipped`.
- `fix_shell_winding(obj)` -> `+ shells, shells_fixed, faces_flipped`.
- `remove_ground_plate(obj,height=,max_deleted=,tolerance=)` -> `+ cut_at, deleted_faces`.
- `flatten_depth(obj,axis=,factor=)` -> `+ axis, factor, depth_before, depth_after`.
- `components(obj,method="shells"|"segments",segments=)` -> `{method, parts: [obj], faces: [int], unassigned}`.
- `fused_surfaces` / `fused_surface_issues`: re-exported from `validate`.

## recipe (`recipe.py`; data in `asset/recipes/<provider>.json`)
- Schema: `{provider, why, steps: [{run, params, only: [classes]}], reject: [{rule, check: "fused_surface_issues"|"mesh_issues", max, when: {class, class_rig_required}}]}`.
- `load(provider,override=None)` -> recipe (override replaces `steps`/`reject`/`why`; ValueError on unknown provider/key).
- `run(obj,provider,klass,override=None)` -> `{provider, class, steps, rejected, reasons}`: edits in place; stops & rejects on any refused repair or reject-rule breach.
- Built-in: `meshy` (`split_overshared_edges`, `fill_open_edges`, `fix_shell_winding`; reject any `mesh_issues`); `tripo` (`split_overshared_edges`, `fix_shell_winding`, `remove_ground_plate` on building/environment; reject `fused_surface_issues` when `rig_required`).

## palette (`palette.py`; bpy + numpy, stdlib top)
Metric: 6-colour median cut; texel-share-weighted RGB distance (0-255) to nearest reference colour (ignores alpha < 0.5 or all channels < 10). Does not repaint or AI-retexture.
- `palette(image,colours=6)` -> `[(rgb, share)]` (path or float RGBA `(h,w,4)`).
- `palette_distance(albedo,reference)` -> float (0 = identical; ValueError if no valid texels).
- `baked_shading_energy(albedo)` -> float; `baked_shading_issues(albedo,limit=0.5)` -> `[issues]`.
- `correct(albedo,reference,mask=None,out=None)` -> `{albedo, reference, out, gain, hue_shift_degrees, masked_texels, before, after, baked_shading: {before, after}}`: median luminance gain (clamped 0.25-4) + YIQ hue rotation inside white mask (None = full image); writes `out` (default `<stem>_palette.png`, refuses overwriting albedo/reference).
- `read(path)` -> float32 `(h,w,4)`; `write(pixels,path)` -> Path (8-bit PNG).

## produce (`produce.py` stdlib top; `produce_stages.py` bpy)
- Job JSON (paths relative to job file): `{name, class, reference: reference.json, provider?: meshy|tripo|polyhaven, prompt?, overrides?: {profile, recipe, contract}, input?: Provider.record dict or {result: path}, out?: dir (default <job dir>/<name>)}` (unknown keys -> ValueError).
- `produce(job_path,env=os.environ)` -> `{command, passed, issues, status PASS|WAIT|FAIL, name, class, provider, provider_from, provider_stages, stages: [{name, provider_specific, status, notes, issues, data}], evidence: {plan|source, provenance, export, manifest, metrics, renders}}` (written to `<out>/report.json`).
- `STAGES`: `reference` -> `plan` (no `input`: writes `plan.json`, WAIT; Poly Haven plans free CC0 `library-fetch`) -> `record` (provenance + load/weld/join) -> `correct` -> `normalize` -> `uv_bake` -> `palette` -> `lod` (`adaptive_chain`) -> `rig` (contract check or `autorig` + LOD donor) -> `animation` (`animation_report`, SKIP if no clips) -> `export` (contract engine FBX/GLB + read-back + manifest) -> `contract` -> `evidence` (renders + deterministic `metrics.json`).
- `PROVIDER_STAGES` = `plan`, `record`, `correct`. FAIL in `reference`/`plan`/`record`/`correct` stops early; later FAILs collect through the end. Does not call provider MCPs, generate clips, or run `engine smoke`.
- Evidence under `<out>`: `report.json`, `metrics.json` (deterministic), `source/` (model + `provenance.json`), `textures/`, `export/<name>.fbx|.glb` + `<name>.json`, `renders/<name>_front|side|back|three_quarter.png` (`plan.json` on WAIT).

## licence (`licence.py`, stdlib; `common/licences.py` hook)
- `source`, `source --record`, and `produce` check `licences.check` before calls/writes; `provenance` FAILs records whose `licence_check.route` is disallowed in a commercial project (older records without `licence_check` pass).

## legacy (`legacy.py`, stdlib; pre-0.9.0 asset exemptions)
- Game-owned `legacy.json` (never written by toolkit): `{"assets": {"<key>": {"source": "...", "reason": "..."}}}` (case-insensitive; key without `/` matches row Name/stem/folder/`asset_id`, key with `/` matches path suffix).
- `load(path)` -> dict | ValueError; `find(entries,names,path=None)` -> entry | None; `note(entry,skipped)` -> `LEGACY:` line.
- `budget_issues(data,contract=None)` -> `(issues, counted)`: triangle counts on schema-less manifests.
- `validate --legacy` skips only `engines` on schema-1 manifests lacking `engines`, and runs `budget_issues` only on schema-less manifests (report adds `legacy {name, source, reason, not_checked}`; never rewrites manifest).

## manifest (`manifest.py`)
- `build(asset_id,mesh,materials,textures=,renders=,provenance=,checks=,passed=,rig=,lods=,budget=,engines=)` -> dict.
- `texture_entry(path,kind,relative_to=)` / `engine_entry(files,kinds=)` / `lod_entry(lods,heights=)` / `rig_entry(arm)` -> dict.
- `write(path,data)` -> Path / `read(path)` -> dict / `digest(path)` -> sha256 hex.
- `index(folder,entries,name=)` -> Path / `index_entry(data)` -> dict: folder index.

## validate (all `-> [issues]` unless noted)
- `asset_report(obj,bounds=,tolerance=,materials=,max_triangles=,closed=,shells=,interior_faces=,self_intersection=,max_ngon=)` -> `{check: [issues]}`; `passed(report)` -> bool.
- `fused_surface_issues(obj,contract=)` / `fused_surfaces(obj,contract=)` -> `[{shell, handles, allowed, axis, at, bridging_faces, faces}]`.
- `mesh_issues(obj,closed=)` / `transform_issues(obj)` / `bounds_issues(obj,lo,hi,tolerance=)` / `shell_issues(obj,expected=)`.
- `interior_face_issues(obj)` / `ngon_issues(obj,max_sides=)` / `triangle_quality_issues(obj,min_angle=)` / `self_intersection_issues(obj,limit=,cells=)`.
- `budget_issues(obj,max_triangles)` / `material_issues(obj,required=)` / `pbr_issues(mat)`.
- `fingerprint(obj,decimals=)` -> sha256 hex / `stats(obj)` -> dict / `triangle_count(obj)` -> int / `shell_count(obj)` -> int.
- `uv_issues(obj,unit_square=)` / `uv_island_issues(obj,size=,padding=,max_islands=,unit_square=)` / `density_issues(obj,target,...)` / `feature_size_issues(obj,size,...)` / `island_count(obj)` -> int.
- `texture_issues(path,size=,color_space=,allow_flat=)` / `normal_map_issues(path,reference=,size=,obj=)`.
- `fbx_issues(path,obj,tolerance=)` / `gltf_issues(path,obj,tolerance=)` / `unreal_issues(obj)` / `godot_issues(obj,allow=)`.
- `manifest_issues(path)` / `urp_issues(data)` / `urp_unconsumed(data)` -> `[(map, why)]`.
- `bone_issues(arm,...)` / `skin_issues(mesh,arm,...)` / `clip_issues(arm,action,...)` / `fbx_rig_issues(path,arm,meshes,...)` / `rig_report(arm,meshes,...)` -> `{check: [issues]}`.
- `rig_contract(type)` -> dict (`contracts/rigs/<type>.json`: `humanoid`, `quadruped`; bone mappings for Unity, Godot, Meshy); `rig_contract_issues(arm,type)` (missing bone, wrong parent, bad roll; extras allowed).
- `animation_contract(type)` -> dict (`contracts/animations/<type>.json`: `fps`, `root`, `feet`, `thresholds`, `required`, `clips`, `default_clip`); `animation_report(arm,type)` -> `{type, fps, thresholds, clips: {name: {frames, loop, root_motion, seam_m, seam_deg, root_travel_m, foot_slide_m}}, issues}` (loop seam, root travel/off-axis drift, planted foot slide; loop flags come from contract since glTF drops `woo_loop`).
- `lod_issues(lods,max_deviation,max_normal_angle=,tolerance=)`.
- `draw_calls(objects)` -> int / `texture_memory(textures)` -> bytes / `budget(objects,textures=)` -> dict / `budget_report(objects,textures=,max_triangles=,max_draw_calls=,max_texture_mib=)` -> `{check: [issues]}`.
