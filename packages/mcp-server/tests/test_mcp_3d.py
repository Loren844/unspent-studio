import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import pytest
from mcp import Client
from mcp.client import ClientRequestContext
from mcp_types import ElicitRequestFormParams, ElicitRequestParams, ElicitResult, TextContent
from PIL import Image
from studio_core.compute.fake import FakeProvider
from studio_core.schema import VoiceEngineId
from studio_mcp import confirm
from studio_mcp.server import create_server
from studio_pipeline.settings import ProviderId, Settings
from studio_pipeline.studio import Studio
from studio_testing import ToneVoice, hears_nothing


@pytest.fixture
def studio(tmp_path: Path) -> Iterator[Studio]:
    studio = Studio(
        Settings(home=tmp_path, state=tmp_path / "state", provider=ProviderId.SIMULATED),
        FakeProvider(),
        {VoiceEngineId.KOKORO: ToneVoice()},
        transcriber=hears_nothing,
        poll_seconds=0.01,
    )
    yield studio
    studio.close()


@pytest.fixture(autouse=True)
def fast_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(confirm, "READING_SECONDS", 0)


class Person:
    def __init__(
        self, *, agrees: bool = True, action: Literal["accept", "decline", "cancel"] = "accept"
    ) -> None:
        self.agrees = agrees
        self.action = action
        self.questions: list[str] = []

    async def __call__(
        self, context: ClientRequestContext, params: ElicitRequestParams
    ) -> ElicitResult:
        assert isinstance(params, ElicitRequestFormParams)
        self.questions.append(params.message)
        content = {"confirm": self.agrees} if self.action == "accept" else None
        return ElicitResult(action=self.action, content=content)


@asynccontextmanager
async def session(studio: Studio, person: Person) -> AsyncIterator[Client]:
    server = create_server(studio)
    async with Client(server, elicitation_callback=person) as client:
        yield client


def test_mcp_3d_tools_require_confirmation_and_export_resin_and_fdm(
    studio: Studio, tmp_path: Path
) -> None:
    photo = tmp_path / "paladin.png"
    Image.new("RGB", (64, 64), (110, 140, 170)).save(photo)

    async def run_flow() -> None:
        decliner = Person(agrees=False)
        async with session(studio, decliner) as client:
            res = await client.call_tool(
                "create_3d_model", {"title": "MCP Paladin", "mode": "print-resin"}
            )
            assert not res.is_error
            model: dict[str, Any] = res.structured_content or {}
            model_id = model["id"]

            add_res = await client.call_tool(
                "add_3d_view", {"model_id": model_id, "slot": "front", "image_path": str(photo)}
            )
            assert not add_res.is_error

            quote_res = await client.call_tool("estimate_3d_model", {"model_id": model_id})
            assert not quote_res.is_error
            quote = quote_res.structured_content or {}

            # Refusing confirmation must block rendering
            refused = await client.call_tool(
                "render_3d_model",
                {
                    "model_id": model_id,
                    "quote_id": quote["quote_id"],
                    "max_units": quote["suggested_max_units"],
                },
            )
            assert refused.is_error
            assert isinstance(refused.content[0], TextContent)

        approver = Person(agrees=True)
        async with session(studio, approver) as client:
            quote_res = await client.call_tool("estimate_3d_model", {"model_id": "mcp-paladin"})
            quote = quote_res.structured_content or {}
            started = await client.call_tool(
                "render_3d_model",
                {
                    "model_id": "mcp-paladin",
                    "quote_id": quote["quote_id"],
                    "max_units": quote["suggested_max_units"],
                },
            )
            assert not started.is_error
            status = await client.call_tool(
                "get_3d_status", {"model_id": "mcp-paladin", "wait_seconds": 30}
            )
            assert not status.is_error
            assert (status.structured_content or {})["state"] == "done"

            info = (
                await client.call_tool("get_3d_model", {"model_id": "mcp-paladin"})
            ).structured_content or {}
            assert info["print_ready"] is True
            assert Path(info["stl_file"]).is_file()
            assert Path(info["threemf_file"]).is_file()

            # Switch to FDM and re-prepare locally (0 CU)
            upd = await client.call_tool(
                "update_3d_settings",
                {
                    "model_id": "mcp-paladin",
                    "version": info["version"],
                    "mode": "print-fdm",
                    "scale_preset": "50mm",
                    "nozzle_mm": 0.2,
                },
            )
            assert not upd.is_error
            prep = await client.call_tool("prepare_3d_print", {"model_id": "mcp-paladin"})
            assert not prep.is_error
            fdm_info = prep.structured_content or {}
            assert fdm_info["print_report"]["printer"] == "fdm"
            assert "mcp-paladin" in (
                (await client.call_tool("list_3d_models", {})).structured_content or {}
            ).get("result", [])

    asyncio.run(run_flow())
