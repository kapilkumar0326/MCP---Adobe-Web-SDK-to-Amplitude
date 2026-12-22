# Adobe Web SDK -> Amplitude Migration Agent (POC)

Scans a website's source for Adobe Web SDK (`alloy`) calls, builds an Amplitude tracking
plan, generates `amplitude.track(...)` code, and writes patched copies of the source files.

## Run
    python -m migrator --src sample_site --out output
    python -m migrator --src sample_site --out output --use-llm   # needs ANTHROPIC_API_KEY
    python -m unittest discover -s tests

## Output (in output/)
- migration_report.md  - summary, tracking plan, items needing review, risks
- tracking_plan.json   - the plan as data
- amplitude_init.js    - one-time Amplitude setup
- amplitude_calls.js   - new code for every event
- patched/             - copies of your source with alloy() calls replaced (originals untouched)

## How it works
scanner -> planner -> (optional LLM names) -> codegen -> patcher -> report