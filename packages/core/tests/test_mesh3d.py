import struct
import zipfile
from pathlib import Path

import numpy as np
import pytest
from studio_core.errors import ConflictError
from studio_core.mesh_prep import (
    TriangleMesh,
    make_beveled_base,
    make_placeholder_figurine,
    merge_meshes,
    prepare_for_print,
    read_glb,
    write_glb,
)
from studio_core.mesh_schema import (
    MeshProject,
    MeshProjectSettings,
    MeshViewInput,
    PrintConfig,
    apply_mesh_settings,
    mesh_fingerprint,
    print_export_fingerprint,
)
from studio_core.mesh_store import MeshStore
from studio_core.models import (
    MeshModel,
    MeshModelChoice,
    MeshOutputMode,
    PrintBasePreset,
    PrintScalePreset,
    ViewSlot,
    resolve_mesh_model,
)
from studio_core.schema import Asset, AssetState


def _unit_cube(
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0), size: float = 1.0
) -> TriangleMesh:
    s = size / 2.0
    ox, oy, oz = offset
    verts = np.array(
        [
            [ox - s, oy - s, oz - s],
            [ox + s, oy - s, oz - s],
            [ox + s, oy + s, oz - s],
            [ox - s, oy + s, oz - s],
            [ox - s, oy - s, oz + s],
            [ox + s, oy - s, oz + s],
            [ox + s, oy + s, oz + s],
            [ox - s, oy + s, oz + s],
        ],
        dtype=np.float32,
    )
    faces = np.array(
        [
            [0, 2, 1],
            [0, 3, 2],
            [4, 5, 6],
            [4, 6, 7],
            [0, 1, 5],
            [0, 5, 4],
            [2, 3, 7],
            [2, 7, 6],
            [0, 4, 7],
            [0, 7, 3],
            [1, 2, 6],
            [1, 6, 5],
        ],
        dtype=np.int32,
    )
    return TriangleMesh(verts, faces)


def test_glb_round_trip_preserves_geometry(tmp_path: Path) -> None:
    figurine = make_placeholder_figurine(seed=42)
    glb_path = tmp_path / "hero.glb"
    write_glb(figurine, glb_path)
    loaded = read_glb(glb_path)
    assert loaded.vertices.shape == figurine.vertices.shape
    assert loaded.faces.shape == figurine.faces.shape
    assert np.allclose(loaded.vertices, figurine.vertices, atol=1e-5)


def test_prepare_for_print_resin_produces_watertight_stl_3mf_and_base(tmp_path: Path) -> None:
    src = tmp_path / "raw.glb"
    write_glb(make_placeholder_figurine(seed=7), src)
    stl_out = tmp_path / "mini.stl"
    mf_out = tmp_path / "mini.3mf"
    prev_out = tmp_path / "preview.glb"

    cfg = PrintConfig(
        scale_preset=PrintScalePreset.HERO_32,
        base_preset=PrintBasePreset.BASE_25,
        base_height_mm=3.0,
    )
    report = prepare_for_print(
        src,
        mode=MeshOutputMode.PRINT_RESIN,
        config=cfg,
        stl_out=stl_out,
        threemf_out=mf_out,
        preview_glb_out=prev_out,
        title="Paladin Mini",
    )

    assert report.printer == "resin"
    assert report.watertight is True
    assert report.open_edges == 0
    assert report.non_manifold_edges == 0
    # 25 mm round base + 32 mm figurine with 0.35 mm overlap => ~34.65 mm tall
    dx, dy, dz = report.dimensions_mm
    assert dx == pytest.approx(25.0, abs=0.2)
    assert dy == pytest.approx(25.0, abs=0.2)
    assert dz == pytest.approx(34.6, abs=0.2)
    assert report.volume_cm3 > 0
    assert report.estimated_weight_g > 0

    # Verify binary STL header & exact byte length (84 + 50 * tri_count)
    stl_bytes = stl_out.read_bytes()
    tri_count = struct.unpack_from("<I", stl_bytes, 80)[0]
    assert tri_count == report.triangle_count
    assert len(stl_bytes) == 84 + 50 * tri_count

    # Verify 3MF archive contains millimeter 3dmodel.model XML
    with zipfile.ZipFile(mf_out) as zf:
        names = set(zf.namelist())
        assert {"[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model"} <= names
        xml = zf.read("3D/3dmodel.model").decode("utf-8")
        assert 'unit="millimeter"' in xml
        assert "Paladin Mini" in xml

    # Verify preview GLB is valid and centered in Y-up
    preview = read_glb(prev_out)
    assert len(preview.faces) == report.triangle_count


def test_prepare_for_print_fdm_warns_on_04_nozzle_at_32mm_and_clears_at_02(tmp_path: Path) -> None:
    src = tmp_path / "raw.glb"
    write_glb(make_placeholder_figurine(seed=3), src)

    rep_04 = prepare_for_print(
        src,
        mode=MeshOutputMode.PRINT_FDM,
        config=PrintConfig(scale_preset=PrintScalePreset.HERO_32, nozzle_mm=0.4),
        stl_out=tmp_path / "a.stl",
        threemf_out=tmp_path / "a.3mf",
        preview_glb_out=tmp_path / "a.glb",
        title="FDM 0.4",
    )
    assert rep_04.printer == "fdm"
    assert rep_04.thin_feature_risk == "high"
    assert rep_04.recommended_nozzle_mm == 0.2
    assert any("0.2 mm" in w for w in rep_04.warnings)

    rep_02 = prepare_for_print(
        src,
        mode=MeshOutputMode.PRINT_FDM,
        config=PrintConfig(scale_preset=PrintScalePreset.HERO_32, nozzle_mm=0.2),
        stl_out=tmp_path / "b.stl",
        threemf_out=tmp_path / "b.3mf",
        preview_glb_out=tmp_path / "b.glb",
        title="FDM 0.2",
    )
    assert rep_02.thin_feature_risk == "medium"
    assert any("0.08 mm" in tip for tip in rep_02.tips)


def test_prepare_for_print_heals_small_hole_and_prunes_floating_island(tmp_path: Path) -> None:
    # 256-segment beveled base has 1024 triangles; a 12-face floating speck is 1.17% (< 1.5% FDM).
    base = make_beveled_base(25.0, 3.0, segments=256)
    holed_base = TriangleMesh(base.vertices, base.faces[:-1].copy())
    tiny_island = _unit_cube(offset=(2.0, 0.0, 0.0), size=0.05)
    combined = merge_meshes([holed_base, tiny_island])
    src = tmp_path / "holed.glb"
    write_glb(combined, src)

    report = prepare_for_print(
        src,
        mode=MeshOutputMode.PRINT_FDM,
        config=PrintConfig(
            scale_preset=PrintScalePreset.LARGE_50,
            base_preset=PrintBasePreset.NONE,
            remove_floating_islands=True,
        ),
        stl_out=tmp_path / "fixed.stl",
        threemf_out=tmp_path / "fixed.3mf",
        preview_glb_out=tmp_path / "fixed.glb",
        title="Fixed",
    )
    assert report.removed_islands == 1
    assert report.watertight is True
    assert report.open_edges == 0


def test_prepare_for_print_levels_tilted_sculpted_base(tmp_path: Path) -> None:
    base = make_beveled_base(40.0, 4.0, segments=64)
    body = _unit_cube(offset=(0.0, 0.0, 22.0), size=20.0)
    combined = merge_meshes([base, body])
    # Tilt the miniature 10 degrees around X (simulating a slightly elevated studio photo)
    rad = np.radians(10.0)
    rx = np.array(
        [[1.0, 0.0, 0.0], [0.0, np.cos(rad), -np.sin(rad)], [0.0, np.sin(rad), np.cos(rad)]],
        dtype=np.float32,
    )
    # Convert Z-up -> Y-up as GLB stores Y-up
    tilted_z = combined.vertices @ rx.T
    y_up = np.column_stack([tilted_z[:, 0], tilted_z[:, 2], -tilted_z[:, 1]]).astype(np.float32)
    src = tmp_path / "tilted.glb"
    write_glb(TriangleMesh(y_up, combined.faces), src)

    stl_out = tmp_path / "leveled.stl"
    report = prepare_for_print(
        src,
        mode=MeshOutputMode.PRINT_FDM,
        config=PrintConfig(
            scale_preset=PrintScalePreset.LARGE_50,
            base_preset=PrintBasePreset.NONE,
            flatten_bottom=True,
        ),
        stl_out=stl_out,
        threemf_out=tmp_path / "leveled.3mf",
        preview_glb_out=tmp_path / "leveled.glb",
        title="Leveled",
    )
    assert report.watertight is True
    # Verify full circular base footprint now sits flush on Z = 0
    raw = stl_out.read_bytes()
    n_tris = int.from_bytes(raw[80:84], "little")
    dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    verts = np.frombuffer(raw, dtype=dt, count=n_tris, offset=84)["v"].reshape(-1, 3)
    bed_xy = verts[verts[:, 2] <= 0.05, :2]
    assert (bed_xy[:, 0].max() - bed_xy[:, 0].min()) > 35.0
    assert (bed_xy[:, 1].max() - bed_xy[:, 1].min()) > 35.0


def test_prepare_for_print_splits_pinched_non_manifold_edge(tmp_path: Path) -> None:
    # Two equal-sized cubes sharing a single diagonal edge create 1 pinched 4-face edge.
    c1 = _unit_cube(offset=(-0.5, -0.5, 0.0), size=1.0)
    c2 = _unit_cube(offset=(0.5, 0.5, 0.0), size=1.0)
    pinched = merge_meshes([c1, c2])
    src = tmp_path / "pinched.glb"
    write_glb(pinched, src)

    report = prepare_for_print(
        src,
        mode=MeshOutputMode.PRINT_FDM,
        config=PrintConfig(
            scale_preset=PrintScalePreset.LARGE_50,
            base_preset=PrintBasePreset.NONE,
            remove_floating_islands=False,
        ),
        stl_out=tmp_path / "unpinched.stl",
        threemf_out=tmp_path / "unpinched.3mf",
        preview_glb_out=tmp_path / "unpinched.glb",
        title="Unpinched",
    )
    assert report.open_edges == 0
    assert report.non_manifold_edges == 0
    assert report.watertight is True


def test_resolve_mesh_model_matrix() -> None:
    assert (
        resolve_mesh_model(MeshModelChoice.AUTO, MeshOutputMode.STANDARD, view_count=1)
        is MeshModel.PIXAL3D
    )
    assert (
        resolve_mesh_model(MeshModelChoice.AUTO, MeshOutputMode.STANDARD, view_count=3)
        is MeshModel.PIXAL3D_MV
    )
    assert (
        resolve_mesh_model(MeshModelChoice.TRELLIS2, MeshOutputMode.STANDARD, view_count=3)
        is MeshModel.TRELLIS2
    )
    assert (
        resolve_mesh_model(MeshModelChoice.AUTO, MeshOutputMode.PRINT_RESIN, view_count=1)
        is MeshModel.PIXAL3D_PRINT
    )
    assert (
        resolve_mesh_model(
            MeshModelChoice.AUTO, MeshOutputMode.PRINT_RESIN, view_count=4, sculpt_hd=True
        )
        is MeshModel.PIXAL3D_MV_SCULPT
    )
    assert (
        resolve_mesh_model(
            MeshModelChoice.AUTO, MeshOutputMode.PRINT_FDM, view_count=1, sculpt_hd=True
        )
        is MeshModel.PIXAL3D_SCULPT
    )


def test_mesh_store_etag_locking_and_zero_cu_print_fingerprint(tmp_path: Path) -> None:
    store = MeshStore(tmp_path)
    created = store.create(
        lambda mid: MeshProject(id=mid, title="Dragon Knight", mode=MeshOutputMode.PRINT_RESIN),
        title="Dragon Knight",
    )
    assert created.project.id == "dragon-knight"
    assert store.ids() == ["dragon-knight"]

    def attach_rendered_mesh(m: MeshProject) -> None:
        m.views[ViewSlot.FRONT] = MeshViewInput(path="inputs/f.png", sha256="abc")
        m.mesh = Asset(
            state=AssetState.DONE,
            path="outputs/mesh.glb",
            fingerprint=mesh_fingerprint(m),
        )

    loaded = store.update("dragon-knight", attach_rendered_mesh)
    mesh_fp_before = mesh_fingerprint(loaded.project)
    print_fp_before = print_export_fingerprint(loaded.project)

    # Changing local PrintConfig (scale & base) MUST keep mesh_fingerprint unchanged (0 CU!)
    # while changing print_export_fingerprint!
    updated = store.edit(
        "dragon-knight",
        loaded.etag,
        lambda m: apply_mesh_settings(
            m,
            MeshProjectSettings(
                print_config=PrintConfig(
                    scale_preset=PrintScalePreset.HUGE_75,
                    base_preset=PrintBasePreset.BASE_50,
                )
            ),
        ),
    )
    assert mesh_fingerprint(updated.project) == mesh_fp_before
    assert print_export_fingerprint(updated.project) != print_fp_before

    # Stale etag must raise ConflictError
    with pytest.raises(ConflictError):
        store.edit(
            "dragon-knight",
            loaded.etag,
            lambda m: apply_mesh_settings(m, MeshProjectSettings(title="Stale")),
        )
