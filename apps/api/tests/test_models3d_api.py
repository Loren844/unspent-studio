import io
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from studio_api.app import create_app
from studio_core.compute.fake import FakeProvider
from studio_core.schema import VoiceEngineId
from studio_pipeline.settings import ProviderId, Settings
from studio_pipeline.studio import Studio
from studio_testing import ToneVoice, hears_nothing


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    studio = Studio(
        Settings(home=tmp_path, state=tmp_path / "state", provider=ProviderId.SIMULATED),
        FakeProvider(),
        {VoiceEngineId.KOKORO: ToneVoice()},
        transcriber=hears_nothing,
        poll_seconds=0.01,
    )
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<h1>Studio</h1>")
    with TestClient(create_app(studio, web), base_url="http://localhost") as client:
        yield client
    studio.close()


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format="PNG")
    return buf.getvalue()


def _wait_mesh_job(client: TestClient, model_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        job: dict[str, Any] = client.get(f"/api/models3d/{model_id}/jobs").json()[0]
        if job["state"] != "running":
            assert job["state"] == "done", job
            return job
        time.sleep(0.05)
    raise AssertionError("3D render job did not finish")


def test_catalogue_lists_3d_models_and_print_presets(client: TestClient) -> None:
    cat = client.get("/api/catalogue").json()
    ids = {item["id"] for item in cat["mesh_models"]}
    assert {
        "pixal3d",
        "pixal3d-multiview",
        "trellis2",
        "pixal3d-print",
        "pixal3d-multiview-print",
        "trellis2-print",
        "pixal3d-sculpt",
        "pixal3d-multiview-sculpt",
    } == ids
    assert {item["id"] for item in cat["print_scales"]} >= {"28mm", "32mm", "50mm", "75mm"}
    assert {item["id"] for item in cat["print_bases"]} >= {"none", "25mm", "50mm", "75mm"}


def _assert_print_downloads(client: TestClient, model_id: str, exp: dict[str, Any]) -> None:
    stl_res = client.get(f"/api/models3d/{model_id}/files/{exp['stl_path']}")
    assert stl_res.status_code == 200
    assert stl_res.headers["content-type"] == "model/stl"
    assert len(stl_res.content) > 100

    mf_res = client.get(f"/api/models3d/{model_id}/files/{exp['threemf_path']}")
    assert mf_res.status_code == 200
    assert mf_res.headers["content-type"] == "model/3mf"

    glb_res = client.get(f"/api/models3d/{model_id}/files/{exp['preview_glb_path']}")
    assert glb_res.status_code == 200
    assert glb_res.headers["content-type"] == "model/gltf-binary"


def test_3d_miniature_end_to_end_resin_and_fdm_over_http(client: TestClient) -> None:
    created = client.post("/api/models3d", json={"title": "D&D Elf Ranger", "mode": "print-resin"})
    assert created.status_code == 201
    model_id = created.json()["model"]["id"]
    assert model_id == "d-d-elf-ranger"

    bad = client.put(
        f"/api/models3d/{model_id}/views/front",
        files={"file": ("bad.txt", b"not an image", "text/plain")},
    )
    assert bad.status_code == 400

    for slot, color in (("front", (200, 120, 80)), ("left", (80, 120, 200))):
        res = client.put(
            f"/api/models3d/{model_id}/views/{slot}",
            files={"file": (f"{slot}.png", _png_bytes(color), "image/png")},
        )
        assert res.status_code == 200
    assert res.json()["resolved_model"] == "pixal3d-multiview-print"

    quote = client.post(f"/api/models3d/{model_id}/quote", json={"gpu": "L4"}).json()
    assert quote["model"] == "pixal3d-multiview-print" and quote["view_count"] == 2
    assert (
        client.post(
            f"/api/models3d/{model_id}/render",
            json={"quote_id": "stale", "gpu": "L4", "max_units": quote["suggested_max_units"]},
        ).status_code
        == 403
    )

    started = client.post(
        f"/api/models3d/{model_id}/render",
        json={
            "quote_id": quote["id"],
            "gpu": quote["gpu"],
            "max_units": quote["suggested_max_units"],
        },
    )
    assert started.status_code == 202
    job = _wait_mesh_job(client, model_id)
    assert job["session"]["stopped"] is True and job["session"]["simulated"] is True

    after = client.get(f"/api/models3d/{model_id}").json()
    exp = after["model"]["print_export"]
    assert exp["state"] == "done" and exp["report"]["printer"] == "resin"
    assert exp["report"]["watertight"] is True
    _assert_print_downloads(client, model_id, exp)

    edited = client.patch(
        f"/api/models3d/{model_id}",
        json={
            "etag": after["etag"],
            "settings": {
                "mode": "print-fdm",
                "print_config": {
                    "scale_preset": "50mm",
                    "height_mm": 50.0,
                    "base_preset": "50mm",
                    "base_height_mm": 3.5,
                    "nozzle_mm": 0.4,
                    "remove_floating_islands": True,
                    "flatten_bottom": True,
                },
            },
        },
    )
    assert edited.status_code == 200
    fdm_report = client.post(f"/api/models3d/{model_id}/print-prep").json()["model"][
        "print_export"
    ]["report"]
    assert fdm_report["printer"] == "fdm" and fdm_report["thin_feature_risk"] == "low"
    assert fdm_report["dimensions_mm"][0] == pytest.approx(50.0, abs=0.2)

    assert len(client.get("/api/models3d").json()) == 1
    assert client.delete(f"/api/models3d/{model_id}").status_code == 204
    assert client.get("/api/models3d").json() == []
