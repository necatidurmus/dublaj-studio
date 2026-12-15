"""Exercise actual stdio initialization and the opt-in tool boundary."""

import asyncio
import sys

import pytest

from dublaj.moss import precision


def test_precision():
    assert precision("moss8", 14, "auto") == "nf4"
    assert precision("moss8", 40, "auto") == "native"
    assert precision("moss4", 14, "auto") == "native"
    assert precision("moss4", 8, "native") == "native"


@pytest.mark.parametrize("enabled", [False, True])
def test_mcp(enabled):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        args = ["-m", "dublaj", "mcp"] + (["--allow-render"] if enabled else [])
        async with stdio_client(StdioServerParameters(command=sys.executable, args=args)) as (
            read,
            write,
        ):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                names = [t.name for t in tools.tools]
                assert "voices" in names and ("render" in names) == enabled
                response = await session.call_tool(
                    "validate",
                    {"project": {"title": "A", "cues": [{"start": 0, "end": 200, "text": "ok"}]}},
                )
                assert not response.isError

    asyncio.run(run())
