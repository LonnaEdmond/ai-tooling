"""Contract behavior: envelope shape, structured errors, audit logging, freshness."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_tooling import server  # noqa: E402
from ai_tooling.audit import LOG_FILE  # noqa: E402


def call(tool_name, **kwargs):
    """Invoke the undecorated tool function through its contract wrapper."""
    fn = getattr(server, tool_name)
    # FastMCP wraps tools; the contract-wrapped callable is stored as .fn
    inner = getattr(fn, "fn", fn)
    return inner(**kwargs)


def test_success_envelope_shape():
    out = call("get_active_jobs")
    assert out["ok"] is True
    assert "call_id" in out and len(out["call_id"]) == 12
    assert out["data"]["count"] > 0
    assert out["sources"] and all("age_seconds" in s for s in out["sources"])
    assert out["stale_sources"] is False


def test_invalid_status_returns_structured_error_not_exception():
    out = call("get_active_jobs", status="exploded")
    assert out["ok"] is False
    assert out["error_type"] == "ValueError"
    assert "recovery_hint" in out


def test_unknown_job_id_names_known_ids():
    out = call("get_job_detail", job_id="99-999")
    assert out["ok"] is False
    assert "Known job ids" in out["error"]


def test_every_call_is_audit_logged():
    before = LOG_FILE.read_text().count("\n") if LOG_FILE.exists() else 0
    call("get_daily_briefing")
    after = LOG_FILE.read_text().count("\n")
    assert after == before + 1
    last = json.loads(LOG_FILE.read_text().splitlines()[-1])
    assert last["tool"] == "get_daily_briefing"
    assert last["status"] == "ok"
    assert len(last["sources"]) == 4  # briefing reads four datasets


def test_failed_calls_are_audit_logged_too():
    before = LOG_FILE.read_text().count("\n") if LOG_FILE.exists() else 0
    call("get_job_detail", job_id="nope")
    after = LOG_FILE.read_text().count("\n")
    assert after == before + 1
    last = json.loads(LOG_FILE.read_text().splitlines()[-1])
    assert last["status"].startswith("error:")


def test_field_alert_validates_message():
    out = call("send_field_alert", job_id="26-100", message="")
    assert out["ok"] is False
    long = call("send_field_alert", job_id="26-100", message="x" * 501)
    assert long["ok"] is False
    good = call("send_field_alert", job_id="26-100", message="Permit cleared — roll at 7.")
    assert good["ok"] is True
    assert "simulated" in good["data"]["delivery"]


def test_weather_risk_scores_phase_sensitivity():
    out = call("get_weather_impact_report", min_risk="low")
    assert out["ok"] is True
    risks = {j["risk"] for j in out["data"]["jobs"]}
    assert risks <= {"low", "moderate", "high"}


def test_billing_summary_math_is_internally_consistent():
    out = call("get_billing_summary")
    d = out["data"]
    assert round(d["collected"] + d["outstanding"], 2) == round(d["invoiced_total"], 2)
