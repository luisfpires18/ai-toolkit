"""Technical checks for export meshes and the FBX files made from them.

Each *_issues function returns a list of problems; an empty list passes. Checks read the evaluated mesh (modifiers
applied). Passing says nothing about how an asset looks: visual approval is a separate, human step (README.md).

The checks live in submodules by subject; every name is re-exported here, so `validate.<name>` keeps working.
"""
from .mesh import (
    _depsgraph, _mesh, _local_bounds, mesh_issues, transform_issues, bounds_issues, pbr_issues, material_issues,
    shell_count, shell_issues, interior_face_issues, ngon_issues, triangle_count, budget_issues, fingerprint, stats,
    triangle_quality_issues,
)
from .uvs import (
    uv_issues, _uv_triangles, _cross, _degenerate, _overlapping, _overlapping_faces, uv_island_issues, island_count,
    density_issues, feature_size_issues,
)
from .textures import (
    _read_image, texture_issues, MAX_OFF_LENGTH, MAX_EDGE_SHARE, EDGE_ANGLE, MIN_MEDIAN_Z, _uv_coverage,
    normal_map_issues, _green_gradient, _orientation_issues,
)
from .manifests import (
    manifest_issues, _budget_entry_issues, _number, _lod_entry_issues, _rig_entry_issues, urp_issues, urp_unconsumed,
    _engine_entry_issues,
)
from .contracts import load_contract, contract_issues
from ..generation import profile_issues
from .intersection import (
    DEFAULT_INTERSECTION_LIMIT, self_intersection_issues, _triangles_cross, _anticlockwise, _shared_area, _flatten,
    _inside,
)
from .rigs import (
    bone_issues, skin_issues, _pose_distance, clip_issues, _base, fbx_rig_issues, rig_report, RIG_CONTRACTS, rig_contract,
    rig_contract_issues,
)
from .fbx import FBX_AXES, _to_blender, _pair_up, _normal_issues, fbx_issues
from .reports import (
    asset_report, passed, lod_issues, draw_calls, COMPRESSED_BPP, MIPS, texture_memory, budget, budget_report,
)
from .gltf import _read_glb, _accessor, _triangles_per_material, gltf_issues, _gltf_issues
from .engines import UNREAL_BAD_CHARACTERS, GODOT_HINTS, unreal_issues, godot_issues
from .animation import ANIMATION_CONTRACTS, animation_contract, animation_report
from .fused import PLANES, fused_surfaces, fused_surface_issues
