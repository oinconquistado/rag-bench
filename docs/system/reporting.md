# Reporting

`ragbench report runs/<id>` renders `site/index.html` (static, Jinja2 with autoescape, Chart.js) and `site/summary.md` from run files only; it never imports the runner, the LLM client or the store. Template tests carry the `report` pytest marker, which the T1 gate selects. Status: not built yet (SPEC Phase 7).
