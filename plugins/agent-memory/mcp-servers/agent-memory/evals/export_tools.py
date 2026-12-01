"""Write the server's tools/list response to the plugin's eval mocks as _tools.json.

The agent behavior evals mock this server, and the mocks take their tool descriptions and
input schemas from that file. Run this after changing a tool's description or parameters:

    uv run python evals/export_tools.py
"""

import asyncio
import json
import tempfile
from pathlib import Path

from fastmcp import Client

from agent_memory.db import AgentMemoryStore
from agent_memory.memory_service import ProjectMemoryService, UserMemoryService
from agent_memory.server import create_server

OUTPUT = Path(__file__).resolve().parents[3] / "evals" / "mocks" / "agent-memory" / "_tools.json"


async def main() -> None:
    store = AgentMemoryStore(str(Path(tempfile.mkdtemp()) / "memory.sqlite"))
    server = create_server(ProjectMemoryService(store), UserMemoryService(store))
    async with Client(server) as client:
        tools = await client.list_tools()
    store.close()
    listing = {"tools": [tool.model_dump(mode="json", exclude_none=True) for tool in tools]}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(listing, indent=2) + "\n")
    print(f"Wrote {len(tools)} tools to {OUTPUT}")


if __name__ == "__main__":
    asyncio.run(main())
