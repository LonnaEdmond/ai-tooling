"""ai-tooling MCP server — 28 typed tool contracts over field-operations data.

Six domains: jobs & visibility, labor & field, weather & risk, billing &
collections, fleet & equipment, compliance & documentation.

Run:  fastmcp run src/ai_tooling/server.py
Mode: synthetic by default (bundled demo data, zero credentials).
      Set AI_TOOLING_MODE=live and fill .env to point at real backends.
"""
from __future__ import annotations

import os
from datetime import date, timedelta

from fastmcp import FastMCP

from .contracts import tool_contract
from .datastore import store

mcp = FastMCP(
    "ai-tooling",
    instructions=(
        "Field-operations tool server. Every response includes `sources` with "
        "freshness info — if `stale_sources` is true, tell the user the data "
        "may be out of date. Every call is audit-logged with a `call_id`."
    ),
)

TODAY = date(2026, 6, 4)  # synthetic dataset anchor date
MODE = os.environ.get("AI_TOOLING_MODE", "synthetic")


def _job_or_fail(job_id: str) -> tuple[dict, object]:
    jobs, fresh = store.get("jobs")
    match = next((j for j in jobs if j["job_id"] == job_id), None)
    if match is None:
        known = [j["job_id"] for j in jobs]
        raise ValueError(f"No job with id '{job_id}'. Known job ids: {known}")
    return match, fresh


# ---------------------------------------------------------------- Phase 1 —
# Command & Visibility

@mcp.tool()
@tool_contract
def get_active_jobs(state: str | None = None, status: str | None = None) -> dict:
    """Live project list. Optional filters: state (two-letter, e.g. 'GA'),
    status ('on_track' | 'watch' | 'at_risk')."""
    jobs, fresh = store.get("jobs")
    if state:
        jobs = [j for j in jobs if j["state"] == state.upper()]
    if status:
        if status not in {"on_track", "watch", "at_risk"}:
            raise ValueError("status must be one of: on_track, watch, at_risk")
        jobs = [j for j in jobs if j["status"] == status]
    return {"data": {"count": len(jobs), "jobs": jobs}, "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_job_detail(job_id: str) -> dict:
    """Deep dive on one job: scope, phase, PM, timeline, contract value."""
    job, fresh = _job_or_fail(job_id)
    return {"data": job, "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_upcoming_jobs(days_ahead: int = 14) -> dict:
    """Jobs whose start date falls within the next `days_ahead` days (1–60)."""
    if not 1 <= days_ahead <= 60:
        raise ValueError("days_ahead must be between 1 and 60")
    jobs, fresh = store.get("jobs")
    horizon = TODAY + timedelta(days=days_ahead)
    upcoming = [
        j for j in jobs
        if TODAY <= date.fromisoformat(j["start_date"]) <= horizon
    ]
    return {"data": {"count": len(upcoming), "jobs": upcoming}, "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_jobs_at_risk() -> dict:
    """Jobs flagged 'at_risk' or 'watch', sorted worst-first with margin context."""
    jobs, fresh = store.get("jobs")
    risky = sorted(
        (j for j in jobs if j["status"] in ("at_risk", "watch")),
        key=lambda j: (j["status"] != "at_risk", j["estimated_margin_pct"]),
    )
    return {"data": {"count": len(risky), "jobs": risky}, "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_daily_briefing() -> dict:
    """Morning summary across all systems: job counts, risk, overdue billing,
    fleet alerts, compliance flags. The one-call answer to 'how are we doing?'"""
    jobs, f1 = store.get("jobs")
    invoices, f2 = store.get("invoices")
    fleet, f3 = store.get("fleet")
    compliance, f4 = store.get("compliance")
    overdue = [i for i in invoices if i["status"] == "overdue"]
    briefing = {
        "active_jobs": len(jobs),
        "at_risk": sum(1 for j in jobs if j["status"] == "at_risk"),
        "watch": sum(1 for j in jobs if j["status"] == "watch"),
        "overdue_invoices": {"count": len(overdue), "total": round(sum(i["amount"] for i in overdue), 2)},
        "equipment_needing_service": sum(1 for e in fleet if e["status"] == "needs_service"),
        "compliance_flags": sum(
            1 for c in compliance
            if c["medical_cert_status"] != "current" or c["cdl_expires_in_days"] < 60
        ),
    }
    return {"data": briefing, "sources": [f1, f2, f3, f4]}


@mcp.tool()
@tool_contract
def get_at_risk_summary() -> dict:
    """Single view of everything needing attention: risky jobs, overdue invoices,
    idle/service equipment, expiring credentials."""
    jobs, f1 = store.get("jobs")
    invoices, f2 = store.get("invoices")
    fleet, f3 = store.get("fleet")
    compliance, f4 = store.get("compliance")
    summary = {
        "jobs_at_risk": [
            {"job_id": j["job_id"], "job_name": j["job_name"], "status": j["status"],
             "margin_pct": j["estimated_margin_pct"]}
            for j in jobs if j["status"] != "on_track"
        ],
        "overdue_invoices": [
            {"invoice_id": i["invoice_id"], "job_id": i["job_id"],
             "amount": i["amount"], "days_overdue": i["days_overdue"]}
            for i in invoices if i["status"] == "overdue"
        ],
        "equipment_flags": [
            {"asset_id": e["asset_id"], "issue": e["status"]}
            for e in fleet if e["status"] == "needs_service"
        ],
        "credential_flags": [
            {"driver": c["driver"], "issue": c["medical_cert_status"]}
            for c in compliance if c["medical_cert_status"] != "current"
        ],
    }
    return {"data": summary, "sources": [f1, f2, f3, f4]}


# ---------------------------------------------------------------- Phase 2 —
# Labor & Field Intelligence

@mcp.tool()
@tool_contract
def get_hours_by_job(job_id: str) -> dict:
    """Total crew-hours burned on a job, with the date range covered."""
    _job_or_fail(job_id)
    sheets, fresh = store.get("timesheets")
    rows = [t for t in sheets if t["job_id"] == job_id]
    return {
        "data": {
            "job_id": job_id,
            "total_hours": round(sum(t["hours"] for t in rows), 1),
            "entries": len(rows),
            "first_entry": min((t["date"] for t in rows), default=None),
            "last_entry": max((t["date"] for t in rows), default=None),
        },
        "sources": [fresh],
    }


@mcp.tool()
@tool_contract
def get_labor_cost_by_job(job_id: str) -> dict:
    """Labor spend on a job and its share of contract value."""
    job, f1 = _job_or_fail(job_id)
    sheets, f2 = store.get("timesheets")
    cost = round(sum(t["labor_cost"] for t in sheets if t["job_id"] == job_id), 2)
    return {
        "data": {
            "job_id": job_id,
            "labor_cost": cost,
            "contract_amount": job["contract_amount"],
            "labor_pct_of_contract": round(100 * cost / job["contract_amount"], 1),
        },
        "sources": [f1, f2],
    }


@mcp.tool()
@tool_contract
def get_job_completion_forecast(job_id: str) -> dict:
    """Projected completion based on elapsed vs. planned duration and current pace."""
    job, f1 = _job_or_fail(job_id)
    start = date.fromisoformat(job["start_date"])
    planned_end = date.fromisoformat(job["planned_end_date"])
    planned_days = (planned_end - start).days
    elapsed = (TODAY - start).days
    pace_penalty = {"on_track": 1.0, "watch": 1.12, "at_risk": 1.3}[job["status"]]
    projected_days = round(planned_days * pace_penalty)
    projected_end = start + timedelta(days=projected_days)
    return {
        "data": {
            "job_id": job_id,
            "planned_end": planned_end.isoformat(),
            "projected_end": projected_end.isoformat(),
            "projected_slip_days": (projected_end - planned_end).days,
            "pct_elapsed": min(round(100 * elapsed / planned_days, 1), 100.0),
            "basis": f"status-weighted pace model (status={job['status']})",
        },
        "sources": [f1],
    }


@mcp.tool()
@tool_contract
def flag_scope_creep(job_id: str, threshold_pct: float = 15.0) -> dict:
    """Flag when labor burn outpaces schedule progress by more than threshold_pct."""
    job, f1 = _job_or_fail(job_id)
    sheets, f2 = store.get("timesheets")
    cost = sum(t["labor_cost"] for t in sheets if t["job_id"] == job_id)
    start = date.fromisoformat(job["start_date"])
    planned_days = (date.fromisoformat(job["planned_end_date"]) - start).days
    pct_elapsed = min(100 * (TODAY - start).days / planned_days, 100)
    expected_labor = job["contract_amount"] * 0.30 * (pct_elapsed / 100)
    overrun_pct = round(100 * (cost - expected_labor) / expected_labor, 1) if expected_labor else 0.0
    return {
        "data": {
            "job_id": job_id,
            "flagged": overrun_pct > threshold_pct,
            "labor_overrun_pct_vs_schedule": overrun_pct,
            "threshold_pct": threshold_pct,
            "model": "expected labor = 30% of contract, prorated by schedule elapsed",
        },
        "sources": [f1, f2],
    }


@mcp.tool()
@tool_contract
def send_field_alert(job_id: str, message: str) -> dict:
    """Queue an alert to the job's crew/foreman. In synthetic mode the alert is
    recorded in the audit log but not delivered anywhere."""
    job, f1 = _job_or_fail(job_id)
    if not message.strip():
        raise ValueError("message must not be empty")
    if len(message) > 500:
        raise ValueError("message too long (max 500 chars) — alerts are for the field, keep them short")
    return {
        "data": {
            "queued": True,
            "delivery": "simulated (synthetic mode — no message actually sent)",
            "job_id": job_id,
            "recipient": job["pm_email"],
            "message": message,
        },
        "sources": [f1],
    }


# ---------------------------------------------------------------- Phase 3 —
# Weather & Risk

_WEATHER = {
    "GA": {"condition": "thunderstorms", "rain_chance_pct": 70, "high_f": 88},
    "AL": {"condition": "scattered showers", "rain_chance_pct": 45, "high_f": 86},
    "SC": {"condition": "clear", "rain_chance_pct": 10, "high_f": 91},
    "NC": {"condition": "clear", "rain_chance_pct": 15, "high_f": 84},
    "TN": {"condition": "overcast", "rain_chance_pct": 30, "high_f": 79},
    "FL": {"condition": "thunderstorms", "rain_chance_pct": 80, "high_f": 92},
    "MS": {"condition": "clear", "rain_chance_pct": 5, "high_f": 90},
    "VA": {"condition": "light rain", "rain_chance_pct": 55, "high_f": 76},
}
_RAIN_SENSITIVE_PHASES = {"Asphalt Binder", "Track Surfacing", "Striping", "Laser Grading"}


@mcp.tool()
@tool_contract
def get_job_weather_risk(job_id: str) -> dict:
    """Weather outlook for one job, scored against how rain-sensitive its current phase is."""
    job, f1 = _job_or_fail(job_id)
    wx = _WEATHER[job["state"]]
    sensitive = job["phase"] in _RAIN_SENSITIVE_PHASES
    risk = "high" if sensitive and wx["rain_chance_pct"] >= 50 else (
        "moderate" if wx["rain_chance_pct"] >= 50 or (sensitive and wx["rain_chance_pct"] >= 30)
        else "low"
    )
    return {
        "data": {
            "job_id": job_id, "state": job["state"], "phase": job["phase"],
            "forecast": wx, "phase_rain_sensitive": sensitive, "risk": risk,
        },
        "sources": [f1],
    }


@mcp.tool()
@tool_contract
def get_weather_impact_report(min_risk: str = "moderate") -> dict:
    """All jobs vs. weather, filtered to at least `min_risk` ('low'|'moderate'|'high')."""
    order = {"low": 0, "moderate": 1, "high": 2}
    if min_risk not in order:
        raise ValueError("min_risk must be 'low', 'moderate', or 'high'")
    jobs, f1 = store.get("jobs")
    report = []
    for job in jobs:
        wx = _WEATHER[job["state"]]
        sensitive = job["phase"] in _RAIN_SENSITIVE_PHASES
        risk = "high" if sensitive and wx["rain_chance_pct"] >= 50 else (
            "moderate" if wx["rain_chance_pct"] >= 50 or (sensitive and wx["rain_chance_pct"] >= 30)
            else "low"
        )
        if order[risk] >= order[min_risk]:
            report.append({"job_id": job["job_id"], "job_name": job["job_name"],
                           "state": job["state"], "phase": job["phase"], "risk": risk,
                           "rain_chance_pct": wx["rain_chance_pct"]})
    report.sort(key=lambda r: -order[r["risk"]])
    return {"data": {"count": len(report), "jobs": report}, "sources": [f1]}


@mcp.tool()
@tool_contract
def get_state_operations_summary() -> dict:
    """Per-state rollup: job counts, contract value, risk mix."""
    jobs, f1 = store.get("jobs")
    states: dict[str, dict] = {}
    for j in jobs:
        s = states.setdefault(j["state"], {"jobs": 0, "contract_value": 0, "at_risk": 0, "watch": 0})
        s["jobs"] += 1
        s["contract_value"] += j["contract_amount"]
        if j["status"] == "at_risk":
            s["at_risk"] += 1
        elif j["status"] == "watch":
            s["watch"] += 1
    return {"data": states, "sources": [f1]}


# ---------------------------------------------------------------- Phase 4 —
# Billing & Collections

@mcp.tool()
@tool_contract
def get_invoice_status(status: str | None = None) -> dict:
    """All invoices, optionally filtered: 'open' | 'overdue' | 'paid'."""
    invoices, fresh = store.get("invoices")
    if status:
        if status not in {"open", "overdue", "paid"}:
            raise ValueError("status must be one of: open, overdue, paid")
        invoices = [i for i in invoices if i["status"] == status]
    return {
        "data": {"count": len(invoices), "total": round(sum(i["amount"] for i in invoices), 2),
                 "invoices": invoices},
        "sources": [fresh],
    }


@mcp.tool()
@tool_contract
def get_overdue_invoices() -> dict:
    """Past-due invoices sorted by days overdue, worst first."""
    invoices, fresh = store.get("invoices")
    overdue = sorted((i for i in invoices if i["status"] == "overdue"),
                     key=lambda i: -i["days_overdue"])
    return {
        "data": {"count": len(overdue), "total": round(sum(i["amount"] for i in overdue), 2),
                 "invoices": overdue},
        "sources": [fresh],
    }


@mcp.tool()
@tool_contract
def get_unbilled_jobs() -> dict:
    """Jobs past 50% schedule elapsed with no invoice on record — revenue sitting idle."""
    jobs, f1 = store.get("jobs")
    invoices, f2 = store.get("invoices")
    billed_ids = {i["job_id"] for i in invoices}
    unbilled = []
    for j in jobs:
        start = date.fromisoformat(j["start_date"])
        planned = (date.fromisoformat(j["planned_end_date"]) - start).days
        pct = 100 * (TODAY - start).days / planned if planned else 0
        if pct >= 50 and j["job_id"] not in billed_ids:
            unbilled.append({"job_id": j["job_id"], "job_name": j["job_name"],
                             "pct_elapsed": round(min(pct, 100), 1),
                             "contract_amount": j["contract_amount"]})
    return {"data": {"count": len(unbilled), "jobs": unbilled}, "sources": [f1, f2]}


@mcp.tool()
@tool_contract
def trigger_invoice_export(job_id: str) -> dict:
    """Fire the invoice-export pipeline for a job. Synthetic mode records the
    trigger in the audit log without exporting anything."""
    job, f1 = _job_or_fail(job_id)
    return {
        "data": {"triggered": True, "job_id": job_id,
                 "delivery": "simulated (synthetic mode — no export executed)",
                 "pipeline": "apps-script invoice export"},
        "sources": [f1],
    }


@mcp.tool()
@tool_contract
def get_collections_risk() -> dict:
    """Customers ranked by overdue exposure — who to call first."""
    invoices, fresh = store.get("invoices")
    by_customer: dict[str, dict] = {}
    for i in invoices:
        if i["status"] != "overdue":
            continue
        c = by_customer.setdefault(i["customer"], {"overdue_total": 0.0, "worst_days": 0, "invoices": 0})
        c["overdue_total"] = round(c["overdue_total"] + i["amount"], 2)
        c["worst_days"] = max(c["worst_days"], i["days_overdue"])
        c["invoices"] += 1
    ranked = sorted(
        ({"customer": k, **v} for k, v in by_customer.items()),
        key=lambda c: -c["overdue_total"],
    )
    return {"data": {"customers": ranked}, "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_revenue_by_state() -> dict:
    """Invoiced revenue rolled up by job state."""
    jobs, f1 = store.get("jobs")
    invoices, f2 = store.get("invoices")
    state_of = {j["job_id"]: j["state"] for j in jobs}
    rollup: dict[str, float] = {}
    for i in invoices:
        st = state_of.get(i["job_id"], "??")
        rollup[st] = round(rollup.get(st, 0.0) + i["amount"], 2)
    return {"data": rollup, "sources": [f1, f2]}


@mcp.tool()
@tool_contract
def get_billing_summary() -> dict:
    """Snapshot: invoiced, collected, outstanding, overdue — the CFO view."""
    invoices, fresh = store.get("invoices")
    total = sum(i["amount"] for i in invoices)
    paid = sum(i["amount"] for i in invoices if i["status"] == "paid")
    overdue = sum(i["amount"] for i in invoices if i["status"] == "overdue")
    return {
        "data": {
            "invoiced_total": round(total, 2),
            "collected": round(paid, 2),
            "outstanding": round(total - paid, 2),
            "overdue": round(overdue, 2),
            "collection_rate_pct": round(100 * paid / total, 1) if total else 0.0,
        },
        "sources": [fresh],
    }


# ---------------------------------------------------------------- Phase 5 —
# Fleet & Equipment

@mcp.tool()
@tool_contract
def get_fleet_status(status: str | None = None) -> dict:
    """All equipment, optionally filtered: 'on_job' | 'available' | 'needs_service'."""
    fleet, fresh = store.get("fleet")
    if status:
        if status not in {"on_job", "available", "needs_service"}:
            raise ValueError("status must be one of: on_job, available, needs_service")
        fleet = [e for e in fleet if e["status"] == status]
    return {"data": {"count": len(fleet), "equipment": fleet}, "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_equipment_by_job(job_id: str) -> dict:
    """Assets currently assigned to one job."""
    _job_or_fail(job_id)
    fleet, fresh = store.get("fleet")
    assigned = [e for e in fleet if e["job_id"] == job_id]
    return {"data": {"job_id": job_id, "count": len(assigned), "equipment": assigned},
            "sources": [fresh]}


@mcp.tool()
@tool_contract
def flag_equipment_idle(idle_days_threshold: int = 14) -> dict:
    """Deployed equipment sitting on site longer than the threshold — rent burning
    with no telemetry movement."""
    if idle_days_threshold < 1:
        raise ValueError("idle_days_threshold must be >= 1")
    fleet, fresh = store.get("fleet")
    idle = [e for e in fleet
            if e["status"] == "on_job" and e["days_on_site"] >= idle_days_threshold
            and e["last_telemetry_ping_minutes"] > 60 * 24]
    return {"data": {"threshold_days": idle_days_threshold, "count": len(idle),
                     "equipment": idle}, "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_maintenance_due(within_hours: int = 100) -> dict:
    """Equipment approaching its service interval within `within_hours` engine-hours."""
    fleet, fresh = store.get("fleet")
    due = sorted((e for e in fleet if e["next_service_hours"] <= within_hours),
                 key=lambda e: e["next_service_hours"])
    return {"data": {"within_hours": within_hours, "count": len(due), "equipment": due},
            "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_visionlink_data(asset_id: str) -> dict:
    """Raw telematics for one asset: engine hours, last ping, service runway."""
    fleet, fresh = store.get("fleet")
    asset = next((e for e in fleet if e["asset_id"] == asset_id), None)
    if asset is None:
        known = [e["asset_id"] for e in fleet]
        raise ValueError(f"No asset '{asset_id}'. Known asset ids: {known}")
    return {"data": asset, "sources": [fresh]}


# ---------------------------------------------------------------- Phase 6 —
# Compliance & Documentation

@mcp.tool()
@tool_contract
def get_dot_compliance_status() -> dict:
    """Driver compliance board: credentials, HOS violations, safety scores."""
    compliance, fresh = store.get("compliance")
    flagged = [c for c in compliance
               if c["medical_cert_status"] != "current"
               or c["cdl_expires_in_days"] < 60 or c["hos_violations_30d"] > 0]
    return {"data": {"drivers": len(compliance), "flagged": len(flagged),
                     "flags": flagged}, "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_expiring_certifications(within_days: int = 60) -> dict:
    """Credentials (CDL, medical cert) expiring within `within_days`."""
    if not 1 <= within_days <= 365:
        raise ValueError("within_days must be between 1 and 365")
    compliance, fresh = store.get("compliance")
    expiring = []
    for c in compliance:
        items = []
        if 0 <= c["cdl_expires_in_days"] <= within_days:
            items.append({"credential": "CDL", "expires_in_days": c["cdl_expires_in_days"]})
        if c["medical_cert_expires_in_days"] <= within_days:
            items.append({"credential": "medical_certificate",
                          "expires_in_days": c["medical_cert_expires_in_days"]})
        if items:
            expiring.append({"driver": c["driver"], "expiring": items})
    return {"data": {"within_days": within_days, "drivers": expiring}, "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_safety_incidents(open_only: bool = False) -> dict:
    """Field safety incident log, optionally only open incidents."""
    incidents, fresh = store.get("safety_incidents")
    if open_only:
        incidents = [i for i in incidents if i["status"] == "open"]
    return {"data": {"count": len(incidents), "incidents": incidents}, "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_missing_documentation() -> dict:
    """Jobs missing closeout documents — the audit-readiness view."""
    docs, fresh = store.get("documentation")
    return {"data": {"jobs_with_gaps": len(docs), "gaps": docs}, "sources": [fresh]}


@mcp.tool()
@tool_contract
def get_weekly_scorecard() -> dict:
    """Full KPI rollup across all systems — the Friday report in one call."""
    jobs, f1 = store.get("jobs")
    invoices, f2 = store.get("invoices")
    fleet, f3 = store.get("fleet")
    compliance, f4 = store.get("compliance")
    incidents, f5 = store.get("safety_incidents")
    total_inv = sum(i["amount"] for i in invoices)
    paid = sum(i["amount"] for i in invoices if i["status"] == "paid")
    return {
        "data": {
            "jobs": {"active": len(jobs),
                     "on_track_pct": round(100 * sum(1 for j in jobs if j["status"] == "on_track") / len(jobs), 1)},
            "billing": {"invoiced": round(total_inv, 2),
                        "collection_rate_pct": round(100 * paid / total_inv, 1) if total_inv else 0},
            "fleet": {"utilization_pct": round(100 * sum(1 for e in fleet if e["status"] == "on_job") / len(fleet), 1),
                      "needs_service": sum(1 for e in fleet if e["status"] == "needs_service")},
            "compliance": {"drivers_flagged": sum(1 for c in compliance if c["medical_cert_status"] != "current")},
            "safety": {"open_incidents": sum(1 for i in incidents if i["status"] == "open")},
        },
        "sources": [f1, f2, f3, f4, f5],
    }


if __name__ == "__main__":
    mcp.run()
