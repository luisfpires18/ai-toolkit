# Animation sources and their licences

Checked: 2026-11-30. Issue #7 (AIT-004). Investigation only: no paid call was made. Reads used: the free Meshy `meshy_list_animations` and Tripo `tripo_list_motion_presets` listings, provider pages, and `asset/anim.py` and `asset/rig.py`.

**Rule: a source marked "unclear" or "no" is not used until the owner decides.** Anything not found on an official page is marked "unverified". This is a record of what was readable, not legal advice.

| Source | Commercial game use | Redistribution limits | Cost per clip | Skeleton | Root motion |
|---|---|---|---|---|---|
| Meshy rig + animation library | **Yes on a paid plan; the free plan is CC BY 4.0 (yes with attribution).** Plan the owner holds: unverified | Paid: owner of the assets, if inputs do not infringe. Free: credit Meshy. Terms bar using outputs to train competing AI models (secondary summary, unverified in the terms text) | Rig 5 credits once per character; 3 credits per library action (Meshy MCP price table, which cites docs pricing as of 2026-10-12). Listing is free | Default `meshyrig`, 24 bones; finger bones use Mixamo-style names (`LeftHandThumb1`). Other templates exist (Mixamo, UE5 Mannequin, Unity Humanoid). Body bone list **verified** (2026-12-01, AIT-027): the 24 humanoid contract bones with the same names and parents (see Evidence) | Docs silent. Library keys include `_inplace` variants, so in-place clips exist; which clips travel: unverified |
| Tripo rig, retarget, motion presets | **Unclear.** Sources conflict: free plan CC BY 4.0 vs "Tripo retains all rights" for free users; paid plans allow commercial use | Free outputs may be public (CC BY 4.0, attribution to Tripo). Paid: unverified | Auto rig 25 credits; retarget 10 credits per animation (tripo3d.ai pricing section). Preset listing is free | Not documented on the pages read. Bone count and names: unverified. Preset topologies seen: biped, quadruped, hexapod, octopod, avian, aquatic, serpentine | Unverified |
| Mixamo (Adobe, needs the owner's Adobe login) | **Unclear.** The Adobe FAQ reportedly allows games royalty free, but the official page returned 403; only a search summary and an Adobe forum post were readable | Raw FBX files may not be redistributed, nor sold as the main product (forum post, not official terms) | Free (FAQ summary, unverified) | `mixamorig:` prefix, e.g. `mixamorig:Hips`. Bone count: unverified (about 65 with fingers, not confirmed) | An "In Place" option exists in the web UI; unverified here |
| Toolkit procedural clips (`asset/anim.py`) | **Yes.** Code written in this repo; no third-party licence | None beyond the repo licence | 0 credits | None fixed. `rig.armature()` builds whatever bones the build script lists. Convention: `.L` / `.R` suffix twins (`rig.mirror`), one root, no spaces or `\|` in names | Not supported. `PLAN-v0.4.md` lists root motion as out of scope; a clip can key a root bone's location, but nothing exports it as root motion |
| Owner-made clips | **Yes** if the owner made them and holds the rights (including any tool used). Third-party content inside them: unverified | Owner's choice | Owner's time | Whatever rig they were made on; must match the target rig | Depends on the clip; none verified |

## Evidence

Quotes are under 15 words each.

### Meshy
- Terms and help: <https://help.meshy.ai/en/articles/9992001-can-i-use-my-generated-assets-for-commercial-projects>. Quote: "you own the assets created through our platform". Free plan: "we grant you a CC BY 4.0 license instead".
- Terms of Service: <https://www.meshy.ai/cs/terms-of-use> (found by search; `https://www.meshy.ai/terms` returned 404). Its text was not read, so the AI-training restriction is a secondary summary.
- Rig and animation docs: <https://docs.meshy.ai/en/api/rigging-and-animation>. Quote: "the default 24-bone `meshyrig` files in centimeters". The page gives no licence and no root motion statement.
- Library listing (`meshy_list_animations`, free, 2026-11-30): the WalkAndRun category returned 176 clips, all `rig_type: biped`, with `_inplace` keys such as `run_fast_5_inplace`. Other categories were not listed.
- Costs: the Meshy MCP price table, which says it matches <https://docs.meshy.ai/en/api/pricing> as of 2026-10-12. Not re-read on the pricing page.
- Skeleton (verified 2026-12-01, issue #46, AIT-027, no paid call): read in Blender 5.2 from an existing Meshy-rigged FBX in luisfpires18/woo-rts, `Assets/Art/Meshy/ArkaziaBastionMeshy/ArkaziaBastionMeshy.fbx` at commit `8634d7c8` (the `meshy_rig` output; its import script keeps Meshy's bone names). 24 bones: Hips; Spine02, Spine01, Spine; neck, Head, head_end, headfront; Left/Right Shoulder, Arm, ForeArm, Hand; Left/Right UpLeg, Leg, Foot, ToeBase. Same names and parents as `contracts/rigs/humanoid.json`, which is the woo-rts standard skeleton (`RigStandard.cs` says it is Meshy's hierarchy). `Assets/Art/Meshy/Marcus/Marcus.fbx` agrees (plus a project-added `Weapon` bone). Recorded as names and parents only in `asset/tests/fixtures/providers/meshy/meshyrig_bones.json`; the provider file is not copied. No fingers in either file, so the Mixamo-style finger names stay unverified.

### Tripo
- Terms: <https://www.tripo3d.ai/terms> returned 403 to the fetch tool. Search results quote Section 5.2.1 as saying Tripo retains rights to Free User outputs. Unverified from the page itself.
- Help: <https://www.tripo3d.ai/help/privacy-policy/can-i-use-models-commercially> returned 403. Tripo blog pages say the Free tier is CC BY 4.0, while a Tripo game-development page says free models do not support commercial use. Both are marketing pages, not terms, so the conflict stays open.
- Pricing: <https://www.tripo3d.ai/en/pricing> (read via the landing page): auto rig 25 credits, retarget 10 credits per animation, 100+ preset motions.
- Presets (`tripo_list_motion_presets`, free, first 50 of more pages): ids look like `preset:biped:idle`, `preset:biped:jump`, `preset:quadruped:walk`. Retarget checks rig compatibility.
- Developer docs <https://developers.tripo3d.ai/> have no skeleton spec on the page read.

### Mixamo
- FAQ: <https://helpx.adobe.com/en/creative-cloud/faq/mixamo-faq.html> returned 403 (the `ca` copy too). Not read directly.
- Secondary: Adobe community thread <https://community.adobe.com/t5/mixamo-discussions/mixamo-faq-licensing-royalties-ownership-eula-and-tos/td-p/13234775>. A staff post is summarised as: only raw file distribution is barred. The post also calls Mixamo a technology preview, so it may be dated.

### Toolkit
- `asset/anim.py`: `clip()` keys any named pose bone and puts the clip on an NLA track; no skeleton is assumed.
- `asset/rig.py`: `bone()`, `chain()`, `mirror()` (`.L` to `.R`), `armature()`; bone names must be unique.
- `asset/PLAN-v0.4.md`: humanoid avatars, retargeting and root motion are out of scope; `bone_issues` wants exactly one root and no spaces, non-ASCII or `|` in names.

## What the rig contracts task should take from this

- Safe to build on now: toolkit procedural clips and owner-made clips.
- Meshy only if the owner confirms a paid plan (or accepts CC BY attribution). The `meshyrig` body bone names are verified from an existing rig output (no new spend): `anim.contract_bone_map(arm, "humanoid", "meshy")` maps a Meshy skeleton for `anim.retarget`.
- Tripo and Mixamo: not used until the owner reads the terms in a browser and decides.
- Open items: Meshy plan tier; Meshy finger bones; Tripo full bone list; Mixamo bone count; root motion for all three; the Tripo free-plan conflict.
