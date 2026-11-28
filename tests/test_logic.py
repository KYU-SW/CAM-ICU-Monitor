import itertools

import pytest

import ai
import logic


def test_procedure_mapping():
    assert logic.rass_from_procedure("combative") == 4
    assert logic.rass_from_procedure("alert_calm") == 0
    assert logic.rass_from_procedure("not_alert", "eye_contact_long") == -1
    assert logic.rass_from_procedure("not_alert", "movement_no_contact") == -3
    assert logic.rass_from_procedure("not_alert", "no_response", "movement") == -4
    assert logic.rass_from_procedure("not_alert", "no_response", "no_response") == -5
    with pytest.raises(logic.ValidationError):
        logic.rass_from_procedure("not_alert")
    with pytest.raises(logic.ValidationError):
        logic.rass_from_procedure(None)


@pytest.mark.parametrize("rass", [-4, -5])
def test_gate_unassessable(rass):
    r = logic.compute_cam_icu(rass, True, 9, 5)
    assert r["result"] == "UNASSESSABLE" and r["f3"] is None


def test_formula_exhaustive():
    for rass, f1, f2e, f4e in itertools.product(range(-3, 5), [True, False], range(0, 11), [None, *range(0, 6)]):
        f2, f3 = f2e > 2, rass != 0
        f4 = None if f4e is None else f4e > 1
        if f1 and f2 and not f3 and f4 is None:
            with pytest.raises(logic.ValidationError):
                logic.compute_cam_icu(rass, f1, f2e, f4e)
            continue
        r = logic.compute_cam_icu(rass, f1, f2e, f4e)
        expected = f1 and f2 and (f3 or bool(f4))
        assert r["result"] == ("POSITIVE" if expected else "NEGATIVE")
        assert r["f3"] == f3


def test_f2_threshold():
    assert logic.compute_cam_icu(-1, True, 2, None)["result"] == "NEGATIVE"
    assert logic.compute_cam_icu(-1, True, 3, None)["result"] == "POSITIVE"


def test_reassess():
    t = "2026-01-01T00:00:00Z"
    assert logic.reassess_due("POSITIVE", t) == "2026-01-01T04:00:00Z"
    assert logic.reassess_due("NEGATIVE", t) == "2026-01-01T08:00:00Z"
    assert logic.reassess_due("UNASSESSABLE", t) is None
    assert logic.reassess_status(None, None)["code"] == "never"
    assert logic.reassess_status("POSITIVE", t)["code"] == "overdue"


def test_ai_validation_blocks_fake_quotes():
    n = "이름을 부르자 눈을 뜨고 5초 정도 눈을 맞춘 뒤 다시 감음."
    ok = ai.validate({"status": "SCORED", "rass": -2, "quotes": ["5초 정도 눈을 맞춘 뒤 다시 감음"]}, n)
    assert ok["status"] == "SCORED" and ok["rass"] == -2
    bad = ai.validate({"status": "SCORED", "rass": -2, "quotes": ["10초 이상 눈맞춤"]}, n)
    assert bad["status"] == "ABSTAIN"
    noq = ai.validate({"status": "SCORED", "rass": -2, "quotes": []}, n)
    assert noq["status"] == "ABSTAIN"
    oor = ai.validate({"status": "SCORED", "rass": 7, "quotes": ["다시 감음"]}, n)
    assert oor["status"] == "ABSTAIN"


def test_ai_unavailable_without_key(monkeypatch):
    for k in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AI_PROVIDER"):
        monkeypatch.delenv(k, raising=False)
    assert ai.suggest_rass("환자가 차분함")["status"] == "UNAVAILABLE"


def test_ai_pii_not_sent(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    called = []
    monkeypatch.setattr(ai, "_call", lambda *a: called.append(1))
    r = ai.suggest_rass("보호자 연락처 010-1234-5678, 환자 차분함")
    assert r["status"] == "ABSTAIN" and not called


def test_ai_mocked_success(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setattr(ai, "_call", lambda p, m, n: '```json\n{"status":"SCORED","rass":-3,"quotes":["눈은 뜨지만 맞추지 않음"],"reason":"r"}\n```')
    r = ai.suggest_rass("이름을 부르면 눈은 뜨지만 맞추지 않음.")
    assert r["status"] == "SCORED" and r["rass"] == -3 and r["provider"] == "anthropic"


def test_gemini_parts_with_thought(monkeypatch):
    class R:
        def raise_for_status(self): pass
        def json(self):
            return {"candidates": [{"content": {"parts": [
                {"text": "생각 중", "thought": True},
                {"text": '{"status":"SCORED","rass":0,"quotes":["차분히 누워"]}', "thoughtSignature": "x"}]}}]}
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(ai.requests, "post", lambda *a, **k: R())
    out = ai._call("gemini", "gemini-3.8-flash", "눈을 뜨고 차분히 누워 있음")
    assert out.startswith('{"status"')


def test_retry_on_503(monkeypatch):
    import requests as rq
    monkeypatch.setenv("AI_PROVIDER", "gemini"); monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(ai, "RETRY_WAITS", [0, 0])
    calls = []
    def fake(p, m, n):
        calls.append(1)
        if len(calls) < 3:
            resp = rq.Response(); resp.status_code = 503
            raise rq.HTTPError(response=resp)
        return '{"status":"ABSTAIN","reason":"근거 부족"}'
    monkeypatch.setattr(ai, "_call", fake)
    r = ai.suggest_rass("몸은 차분하지만 말에 집중 못함")
    assert len(calls) == 3 and r["status"] == "ABSTAIN"


def test_no_retry_on_400(monkeypatch):
    import requests as rq
    monkeypatch.setenv("AI_PROVIDER", "gemini"); monkeypatch.setenv("GEMINI_API_KEY", "x")
    calls = []
    def fake(p, m, n):
        calls.append(1); resp = rq.Response(); resp.status_code = 400
        raise rq.HTTPError(response=resp)
    monkeypatch.setattr(ai, "_call", fake)
    r = ai.suggest_rass("차분함")
    assert len(calls) == 1 and r["status"] == "UNAVAILABLE" and "400" in r["reason"]
