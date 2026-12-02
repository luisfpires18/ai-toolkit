# Animation sources & licences

Checked: `2026-11-30` (Meshy skeleton verified `2026-12-01`). Record of readable official terms, not legal advice.
**Rule:** sources marked **unclear** or **no** are not used until the owner decides.

| Source | Commercial use | Redistribution / terms | Cost | Skeleton | Root motion |
|---|---|---|---|---|---|
| Meshy rig + animation library | **Yes** on paid plan; free plan is CC BY 4.0 (attribution). Owner plan tier: unverified | Paid: user owns outputs (if inputs non-infringing). Free: CC BY 4.0. Secondary summary notes anti-AI-training clause (unverified in full ToS) | Rig 5 cr; 3 cr/clip (listing free) | Default 24-bone `meshyrig` **verified** (`asset/tests/fixtures/providers/meshy/meshyrig_bones.json`): matches `contracts/rigs/humanoid.json` (`anim.contract_bone_map(..., "meshy")`). Finger names unverified | Library has `_inplace` keys; travelling clips unverified |
| Tripo rig, retarget, motion presets | **Unclear** (conflicting free-tier claims; paid allows commercial, unverified in ToS) | Free may be public CC BY 4.0 or Tripo-retained; paid unverified | Rig 25 cr; retarget 10 cr/clip (listing free) | Unverified (presets span biped, quadruped, etc.) | Unverified |
| Mixamo (Adobe login required) | **Unclear** (official FAQ returned 403; forum summary says royalty-free for games) | Raw FBX redistribution / resale barred (forum summary, not official ToS) | Free (unverified) | `mixamorig:` prefix (~65 bones with fingers, unverified) | Web UI has "In Place" option (unverified) |
| Toolkit procedural (`asset/anim.py`) | **Yes** (repo code) | Repo licence only | 0 | Arbitrary (`rig.armature()`); `.L`/`.R` twins, 1 root, no spaces or `\|` | Keyable on root bone; no engine root-motion export flag |
| Owner-made clips | **Yes** (if owner holds rights) | Owner's choice | Owner's time | Must match target rig | Depends on clip |

## Evidence
- **Meshy:**
  - Commercial FAQ: <https://help.meshy.ai/en/articles/9992001-can-i-use-my-generated-assets-for-commercial-projects> ("you own the assets created through our platform"; free: "CC BY 4.0 license").
  - ToS (unread): <https://www.meshy.ai/cs/terms-of-use>. Rig/anim docs: <https://docs.meshy.ai/en/api/rigging-and-animation> (24-bone `meshyrig` in cm). Pricing: <https://docs.meshy.ai/en/api/pricing>.
  - `meshy_list_animations` (`WalkAndRun`): 176 biped clips with `_inplace` variants.
  - Verified `meshyrig` body bones (24): `Hips`, `Spine02`, `Spine01`, `Spine`, `neck`, `Head`, `head_end`, `headfront`, `Left/Right` `Shoulder`, `Arm`, `ForeArm`, `Hand`, `UpLeg`, `Leg`, `Foot`, `ToeBase`.
- **Tripo:** <https://www.tripo3d.ai/terms> & help page returned 403 (free-tier commercial conflict unresolved); pricing read at <https://www.tripo3d.ai/en/pricing>; `tripo_list_motion_presets` returns `preset:<rig>:<clip>`; docs <https://developers.tripo3d.ai/> omit skeleton spec.
- **Mixamo:** <https://helpx.adobe.com/en/creative-cloud/faq/mixamo-faq.html> returned 403; secondary Adobe community post <https://community.adobe.com/t5/mixamo-discussions/mixamo-faq-licensing-royalties-ownership-eula-and-tos/td-p/13234775>.
- **Toolkit:** `asset/anim.py` (`clip`, `retarget`, `contract_bone_map`) and `asset/contracts/rigs/` (`humanoid`, `quadruped`).

## Usage summary
- **Safe now:** toolkit procedural clips and owner-made clips; Meshy once owner confirms paid plan (or accepts CC BY 4.0).
- **Blocked pending owner review:** Tripo and Mixamo.
- **Open items:** Meshy plan tier & finger bones; Tripo bone list & free-plan terms; Mixamo terms & bone count; root-motion conventions.
