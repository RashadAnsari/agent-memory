.PHONY: local validate format lint test eval-retrieval eval-agents

SERVER := plugins/agent-memory/mcp-servers/agent-memory

# Run all validation, formatting, linting, and testing tasks.
local: validate format lint test

# Validate the plugin and the marketplace manifest.
validate:
	claude plugin validate plugins/agent-memory
	claude plugin validate .

# Format the agent-memory MCP server.
format:
	uv run --directory $(SERVER) ruff format src tests evals

# Lint the agent-memory MCP server.
lint:
	uv run --directory $(SERVER) ruff check src tests evals

# Test the agent-memory MCP server.
test:
	uv run --directory $(SERVER) python -m pytest

# Measure search quality on the real-world retrieval dataset and compare it with
# the recorded baseline. Not part of `local` or CI. Pass options with ARGS, e.g.
# ARGS="--noise 3000".
eval-retrieval:
	uv run --directory $(SERVER) python evals/retrieval/run.py $(ARGS)

# Run the agent behavior evals: real Claude Code sessions with the plugin loaded,
# scored against runs without it. Uses model credits; not part of `local` or CI.
# Results land in plugins/agent-memory/evals/results/. Pass options with ARGS,
# e.g. ARGS="--case saves-durable-decision --runs 1".
eval-agents:
	@if [ -n "$$(find plugins/agent-memory -type f -links +1 -print -quit)" ]; then \
		echo "claude plugin eval refuses plugins that contain hard links, and uv hard-links packages into .venv on Linux."; \
		echo "Rebuild the venv with copies, then run make eval-agents again:"; \
		echo "  UV_LINK_MODE=copy uv sync --reinstall --directory $(SERVER)"; \
		exit 1; \
	fi
	cd plugins/agent-memory && claude plugin eval . --trust-plugin --scaffold $(ARGS)
