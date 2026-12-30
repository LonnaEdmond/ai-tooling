# AI operations tooling with Python and FastMCP

[![CI](https://github.com/LonnaEdmond/ai-tooling/actions/workflows/ci.yml/badge.svg)](https://github.com/LonnaEdmond/ai-tooling/actions/workflows/ci.yml)

[Try the interactive example](https://www.lonnaedmond.com/work/ai-tooling) · [Open the showcase](https://ai-tooling-green.vercel.app/) · [Lonna Edmond, PMP](https://www.lonnaedmond.com/)

A manager asks where a piece of equipment is. Before acting on the answer, they need to know when its location was last reported. I built this Model Context Protocol (MCP) prototype to make that evidence visible.

The [FastMCP server](src/ai_tooling/server.py) exposes **31 typed tools** across six domains. The public prototype uses synthetic records. Of the 31 tools, 29 read or analyze data and two simulate an alert or an invoice export.

## What each tool checks

1. **Input validation.** The tool checks the request. An unknown job ID returns a structured error with a recovery hint.
2. **Data freshness.** Each read includes the dataset, its age and the configured freshness window. The response flags stale sources.
3. **Audit history.** Every call writes a JSONL entry with its arguments, duration and outcome, including failed calls.

The [contract wrapper](src/ai_tooling/contracts.py) applies these checks. The [data store](src/ai_tooling/datastore.py) tracks the age of each source.

### Example response

```json
{
  "ok": true,
  "call_id": "d570e6fc24c6",
  "data": { "active_jobs": 16, "at_risk": 3, "overdue_invoices": { "count": 3, "total": 530993.11 } },
  "sources": [
    { "source": "synthetic:jobs", "age_seconds": 0, "window_seconds": 300, "stale": false }
  ],
  "stale_sources": false
}
```

### Example error

```json
{
  "ok": false,
  "call_id": "9e1f0f6dbcd3",
  "error": "No job with id 'bad-id'. Known job ids: ['26-100', '26-101', ...]",
  "error_type": "ValueError",
  "recovery_hint": "Check the arguments against the tool description and retry, or report the failure to the user plainly."
}
```

## Tool domains

| Domain | Tools | Examples |
|---|---|---|
| Command & visibility | 6 | `get_daily_briefing`, `get_jobs_at_risk` |
| Labor & field | 5 | `get_labor_cost_by_job`, `flag_scope_creep`, `send_field_alert` |
| Weather & risk | 3 | `get_job_weather_risk` (scores forecast against phase rain-sensitivity) |
| Billing & collections | 7 | `get_overdue_invoices`, `get_collections_risk`, `get_unbilled_jobs` |
| Fleet & equipment | 5 | `flag_equipment_idle`, `get_maintenance_due` |
| Compliance & documentation | 5 | `get_expiring_certifications`, `get_weekly_scorecard` |

## Run the prototype

Use Python 3.10 or newer in a virtual environment.

```bash
git clone https://github.com/LonnaEdmond/ai-tooling
cd ai-tooling
python -m pip install -e ".[dev]"
fastmcp run src/ai_tooling/server.py
```

Connect an MCP client and try “Give me the daily briefing” or “Which invoices are overdue?” The bundled sample data requires no company credentials.

### Check the behavior

```bash
python -m pytest -q
ruff check src tests
```

The [tests](tests/test_contracts.py) cover response structure, validation, audit logs and billing calculations. [GitHub Actions](.github/workflows/ci.yml) runs lint and tests on pushes to main and on pull requests.

## Implementation notes

The public server reads [synthetic datasets](data/synthetic). Timestamps age while the process runs, so a source can become stale during a session. Inspect the freshness fields when comparing two responses.

The tools `send_field_alert` and `trigger_invoice_export` simulate their actions. The response identifies the simulation and the audit log records the request. No message or invoice leaves the demo.

[Operations dashboard](https://www.lonnaedmond.com/work/operations-dashboard) · [AI engineering notes](https://github.com/LonnaEdmond/ai-engineering-lab)
