# Adobe Web SDK -> Amplitude migration agent

## What this project is
A Python tool (standard library only) that scans a website for Adobe Web SDK `alloy(...)` calls,
builds an Amplitude tracking plan, generates `amplitude.track(...)` code, patches copies of the
source files and writes a report.

## How to run
- Migrate:  `python -m migrator --src sample_site --out output`
- Tests:    `python -m unittest discover -s tests`
- Send sample events to Amplitude (test project only): `python send_test_events.py`
  (needs the AMPLITUDE_API_KEY environment variable; the user runs this step themselves)

## Layout
migrator/ (js_parse, scanner, xdm_map, planner, codegen, patcher, report, llm, cli),
sample_site/ (the Adobe code to migrate), tests/, output/ (generated, safe to overwrite).

## Rules
- Never modify files in sample_site/. Generated output goes in output/.
- Never print, log or write API keys anywhere.
- Event names must follow Amplitude's "Object Action" past-tense Title Case (e.g. "Promo Clicked").
- Events with status needs_review need a human decision: propose names and ask before changing code.
- Run the tests after every code change and report the result.
- Be honest about what was skipped or could not be migrated.