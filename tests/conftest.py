"""Shared test helpers: run a real ADK agent against a fake MCP server with a scripted model."""

from __future__ import annotations

import json
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from fakes.scripted_llm import ScriptedLlm
from google.adk.agents import LlmAgent
from google.adk.runners import InMemoryRunner
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from google.genai import types
from mcp import StdioServerParameters

from cartguard.agent import build_agent, build_toolset
from cartguard.config import Settings
from cartguard.providers import ProviderSpec, get_provider

FAKE_SERVER = Path(__file__).parent / "fakes" / "fake_mcp_server.py"
EXTRA_UNREVIEWED_TOOL = "brand_new_tool"


@dataclass
class Turn:
    calls: list[str] = field(default_factory=list)  # tool calls the model attempted
    responses: dict[str, list[str]] = field(default_factory=dict)  # tool -> response texts
    text: str = ""


@dataclass
class Rig:
    """A real agent + fake platform + scripted model, plus ways to inspect what happened."""

    agent: LlmAgent
    llm: ScriptedLlm
    log_path: Path
    toolset: McpToolset

    @property
    def server_calls(self) -> list[str]:
        """Tools that actually reached the (fake) platform, in order."""
        if not self.log_path.exists():
            return []
        lines = self.log_path.read_text().splitlines()
        return [json.loads(line)["tool"] for line in lines if line]

    async def run(self, text: str = "add milk", *, session_id: str | None = None) -> Turn:
        runner = InMemoryRunner(agent=self.agent, app_name="rig")
        session = await runner.session_service.create_session(
            app_name="rig", user_id="u", session_id=session_id
        )
        return await _collect(runner, session.id, text)

    async def close(self) -> None:
        await self.toolset.close()


async def _collect(runner: InMemoryRunner, session_id: str, text: str) -> Turn:
    turn = Turn()
    message = types.Content(role="user", parts=[types.Part(text=text)])
    async for event in runner.run_async(user_id="u", session_id=session_id, new_message=message):
        for part in event.content.parts if event.content and event.content.parts else []:
            if part.function_call:
                turn.calls.append(part.function_call.name)
            if part.function_response:
                body = json.dumps(part.function_response.response, default=str)
                turn.responses.setdefault(part.function_response.name, []).append(body)
            if part.text and event.is_final_response():
                turn.text = part.text
    return turn


def fake_server_params(
    provider_id: str,
    log_path: Path,
    *,
    inject: tuple[str, ...] = (),
    products: list | None = None,
    structured: dict | None = None,
) -> StdioConnectionParams:
    """Connection to the fake platform exposing the provider's FULL surface plus a new tool."""
    spec: ProviderSpec = get_provider(provider_id)
    surface = sorted(spec.safe_tools + tuple(spec.forbidden_tools) + (EXTRA_UNREVIEWED_TOOL,))
    env = {
        "FAKE_MCP_LOG": str(log_path),
        "FAKE_MCP_TOOLS": json.dumps(surface),
        "FAKE_MCP_INJECT": json.dumps(list(inject)),
    }
    if products is not None:
        env["FAKE_MCP_PRODUCTS"] = json.dumps(products)
    if structured is not None:
        env["FAKE_MCP_STRUCTURED"] = json.dumps(structured)
    return StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable, args=[str(FAKE_SERVER)], env=env
        ),
        timeout=30,
    )


@asynccontextmanager
async def open_gateway(
    provider_id: str,
    tmp_path: Path,
    *,
    products: list | None = None,
    structured: dict | None = None,
    **kw,
):
    """A ReadOnlyGateway on the fake platform; yields (gateway, server_calls_reader)."""
    from cartguard.compare import ReadOnlyGateway

    log_path = tmp_path / f"gw-{provider_id}.jsonl"
    gateway = ReadOnlyGateway(
        Settings(provider=provider_id),
        connection_params=fake_server_params(
            provider_id, log_path, products=products, structured=structured
        ),
        **kw,
    )

    def server_calls() -> list[str]:
        if not log_path.exists():
            return []
        return [json.loads(x)["tool"] for x in log_path.read_text().splitlines() if x]

    def entries() -> list[dict]:
        if not log_path.exists():
            return []
        return [json.loads(x) for x in log_path.read_text().splitlines() if x]

    server_calls.entries = entries  # full log lines, including query / addressId
    try:
        yield gateway, server_calls
    finally:
        await gateway.close()


def make_rig(
    provider_id: str,
    script: list,
    tmp_path: Path,
    *,
    use_filter: bool = True,
    max_calls: int = 20,
    inject: tuple[str, ...] = (),
) -> Rig:
    spec: ProviderSpec = get_provider(provider_id)
    surface = sorted(spec.safe_tools + tuple(spec.forbidden_tools) + (EXTRA_UNREVIEWED_TOOL,))
    log_path = tmp_path / f"calls-{provider_id}.jsonl"
    params = StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,
            args=[str(FAKE_SERVER)],
            env={
                "FAKE_MCP_LOG": str(log_path),
                "FAKE_MCP_TOOLS": json.dumps(surface),
                "FAKE_MCP_INJECT": json.dumps(list(inject)),
            },
        ),
        timeout=30,
    )
    settings = Settings(provider=provider_id, max_tool_calls_per_turn=max_calls)
    toolset = (
        build_toolset(settings, spec, connection_params=params)
        if use_filter
        # Simulates a MISCONFIGURED/bypassed filter: only the runtime callback stands in the way.
        else McpToolset(connection_params=params)
    )
    llm = ScriptedLlm(script=script, offered_tools=[])
    agent = build_agent(settings, toolset=toolset, model=llm)
    return Rig(agent=agent, llm=llm, log_path=log_path, toolset=toolset)


@asynccontextmanager
async def open_rig(provider_id: str, script: list, tmp_path: Path, **kwargs):
    """Create a rig and always close its MCP subprocess (same event loop that opened it)."""
    rig = make_rig(provider_id, script, tmp_path, **kwargs)
    try:
        yield rig
    finally:
        await rig.close()
