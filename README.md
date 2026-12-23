# Adobe Web SDK -> Amplitude Migration Agent (POC)

Scans a website's source for Adobe Web SDK (`alloy`) calls, builds an Amplitude tracking
plan, generates `amplitude.track(...)` code, and writes patched copies of the source files.
Standard library only (tested on Python 3.15). Source files are never modified.

## Run
    python -m migrator --src sample_site --out output
    python -m migrator --src sample_site --out output --rename promo.interaction="Promo Clicked"
    python -m migrator --src sample_site --out output --use-llm   # needs ANTHROPIC_API_KEY
    python -m unittest discover -s tests

`--use-llm` sends Adobe event types and property names (no source code) to the Anthropic API.
Check that this is acceptable for the client before using it.

## Human review
Events with a low-confidence name (`needs_review`) are listed in the report but are **not patched**
until you approve a name with `--rename TYPE="Object Action"` (past tense, Title Case).

## Output (in output/)
- migration_report.md  - summary, tracking plan, review list, risks, calls not patched, consent
- tracking_plan.json   - the plan as data
- amplitude_init.js    - one-time setup; contains `YOUR_AMPLITUDE_API_KEY`, never a real key
- amplitude_calls.js   - new code for every event
- patched/             - copies of your source with alloy() calls replaced

The tool skips (and lists in the report) calls it cannot safely rewrite: dynamic event types,
variable payloads, `if (x) alloy(...)`, `return alloy(...)`, `.then(...)` chains, Target
personalization and other commands. Patched HTML still needs the Amplitude SDK loaded.

## MCP server
`mcp_server.py` is a stdio MCP server with two tools: `scan_site` (read-only) and `migrate_site`.
This project's `.mcp.json` already registers it for Claude Code. For another MCP client, add:

    {"mcpServers": {"adobe-to-amplitude": {"command": "python", "args": ["<absolute-path-to>/mcp_server.py"]}}}

## Sending test events
`python send_test_events.py` needs `AMPLITUDE_API_KEY` for a TEST Amplitude project.

## How it works
scanner -> planner -> (optional LLM names) -> codegen -> patcher -> report
