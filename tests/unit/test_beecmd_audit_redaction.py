# tests/unit/test_beecmd_audit_redaction.py
"""`beecmd batch --audit` 不得把 API Key/密码原值写入审计流水。"""


def test_audit_job_redacts_api_key():
    from beeoffice.beecmd import _redact_for_audit

    job = {
        "op": "ai",
        "src": "a.md",
        "api_key": "sk-secret-123",
        "model": "deepseek-chat",
        "max_tokens": 900,
        "nested": {"access_token": "ya29.secret", "ok": 1},
    }
    redacted = _redact_for_audit(job)

    assert redacted["api_key"] == "***"
    assert redacted["nested"]["access_token"] == "***"
    assert redacted["nested"]["ok"] == 1
    assert redacted["model"] == "deepseek-chat"
    assert redacted["max_tokens"] == 900
    # 原 job 不被修改
    assert job["api_key"] == "sk-secret-123"


def test_audit_job_empty_secret_stays_empty():
    from beeoffice.beecmd import _redact_for_audit

    assert _redact_for_audit({"api_key": ""})["api_key"] == ""
    assert _redact_for_audit({"password": None})["password"] is None


def test_cmd_batch_audit_file_has_no_api_key(tmp_path):
    """端到端：失败任务也会记审计，但 api_key 必须脱敏。"""
    import json

    from beeoffice.beecmd import cmd_batch

    jobs = tmp_path / "jobs.json"
    jobs.write_text(json.dumps([{
        "op": "convert",
        "src": str(tmp_path / "missing.xlsx"),
        "to": "csv",
        "api_key": "sk-plain-secret",
    }]), encoding="utf-8")
    audit = tmp_path / "audit.jsonl"

    cmd_batch(str(jobs), str(audit))

    text = audit.read_text(encoding="utf-8")
    assert "sk-plain-secret" not in text
    assert "***" in text
    records = [json.loads(line) for line in text.splitlines() if line.strip()]
    assert records
    assert records[0]["job"]["api_key"] == "***"
