<!-- Rename this file to CLAUDE.md to activate these conventions, then build from PROMPT.md (in the reference repo's SDD/ folder). -->

# CLAUDE.md — build conventions

- `server/` is a fixed dependency: start it and call its tools over MCP. Never edit it, never import its functions directly, and never hard-code anything about a tool's logic — discover the tools at runtime.
- Build on LangChain / LangGraph (`langchain`, `langgraph`, `langchain-mcp-adapters`), and let the adapter turn the discovered MCP tools into framework tools rather than hand-writing schemas.
- Keep the MCP SDK pinned to `mcp<2` — `langchain-mcp-adapters` doesn't support the 2.0 SDK yet, and an unpinned `pip install` will silently pull 2.x back in and break every import.
- Load all configuration from the environment via `load_dotenv(find_dotenv())`; never hard-code a value. If a required variable is missing, STOP and ask rather than guess. Required: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, `BEDROCK_MODEL_ID`, `BEDROCK_EMBEDDING_MODEL_ID`. (No `.env.example` ships here — bring the `.env` you used elsewhere in this course.)
- Reach Bedrock through the framework's chat-model class, and keep that construction in one small function so the provider stays swappable.
- Comment only non-obvious AI/SDK decisions; leave self-evident code uncommented.
