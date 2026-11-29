import json
import re

import pytest


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("CAM_ICU_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CAM_ICU_SEED_PATIENTS", "300")
    monkeypatch.setenv("CAM_ICU_SEED_ASSESSMENTS", "1500")
    import os
    monkeypatch.setenv("CAM_ICU_MIMIC_DIR", os.path.join(os.path.dirname(__file__), "fixtures", "mimic_sample"))
    for k in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AI_PROVIDER"):
        monkeypatch.delenv(k, raising=False)
    import app as appmod
    a = appmod.create_app({"TESTING": True, "SECRET_KEY": "test"})
    return a


def csrf(client, path="/login"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf" content="([^"]+)"', html).group(1)


def login(client, u, pw):
    t = csrf(client)
    return client.post("/login", data={"username": u, "password": pw, "csrf_token": t})


def first_patient(app, nurse="nurse01", other=False):
    import db
    with app.app_context():
        c = db.get_db()
        q = ("SELECT p.id FROM patients p JOIN users u ON u.id=p.nurse_id WHERE u.username{}? AND p.status='입원' LIMIT 1"
             .format("!=" if other else "="))
        return c.execute(q, (nurse,)).fetchone()[0]


def test_login_redirects(app):
    c = app.test_client()
    assert login(c, "nurse01", "1234").headers["Location"].endswith("/")
    assert c.get("/").headers["Location"].endswith("/dashboard")
    c2 = app.test_client()
    login(c2, "admin", "admin1234")
    assert c2.get("/").headers["Location"].endswith("/admin")


def test_bad_login_and_csrf(app):
    c = app.test_client()
    assert login(c, "nurse01", "wrong").status_code == 401
    r = c.post("/login", data={"username": "nurse01", "password": "1234"})
    assert r.status_code == 302 and "/dashboard" not in r.headers["Location"]


def test_all_pages_render(app):
    c = app.test_client()
    login(c, "nurse01", "1234")
    pid = first_patient(app)
    for path in ["/dashboard", "/handoff", "/mypage", "/stats", f"/patients/{pid}", f"/patients/{pid}/assess"]:
        assert c.get(path).status_code == 200, path
    for s in ["room", "risk", "reassess", "name", "recent"]:
        assert c.get(f"/dashboard?sort={s}").status_code == 200
    a = app.test_client()
    login(a, "admin", "admin1234")
    for path in ["/admin", "/admin?ward=ICU-A&page=2", "/admin?q=P0001", "/stats", "/stats?ward=ICU-B",
                 "/admin/audit", "/admin/patients/new", f"/admin/patients/{pid}/edit", f"/patients/{pid}"]:
        assert a.get(path).status_code == 200, path


def test_access_control(app):
    c = app.test_client()
    login(c, "nurse01", "1234")
    other = first_patient(app, "nurse01", other=True)
    assert c.get(f"/patients/{other}").status_code == 403
    assert c.get(f"/patients/{other}/assess").status_code == 403
    assert c.get("/admin").status_code == 403


def test_assessment_flow_and_server_formula(app):
    c = app.test_client()
    login(c, "nurse01", "1234")
    pid = first_patient(app)
    t = csrf(c, f"/patients/{pid}/assess")
    # 클라이언트가 결과를 지정할 수 없음: cam_result 필드는 무시된다
    r = c.post(f"/patients/{pid}/assess", data={
        "csrf_token": t, "narrative": "이름을 부르면 잠깐 눈을 맞춤", "proc_observe": "not_alert",
        "proc_voice": "eye_contact_short", "final_rass": "-2", "f1": "1", "f2_errors": "4",
        "cam_result": "NEGATIVE", "memo": "미다졸람 감량"})
    assert r.status_code == 302
    page = c.get(r.headers["Location"]).get_data(as_text=True)
    assert "b-POSITIVE" in page and "미다졸람 감량" in page and "NOT_RUN" in page


def test_gate_saves_unassessable(app):
    c = app.test_client()
    login(c, "nurse01", "1234")
    pid = first_patient(app)
    t = csrf(c, f"/patients/{pid}/assess")
    r = c.post(f"/patients/{pid}/assess", data={
        "csrf_token": t, "proc_observe": "not_alert", "proc_voice": "no_response",
        "proc_physical": "no_response", "final_rass": "-5", "f1": "0", "f2_errors": "0"})
    assert r.status_code == 302
    assert "평가 불가" in c.get(r.headers["Location"]).get_data(as_text=True)


def test_validation_preserves_input(app):
    c = app.test_client()
    login(c, "nurse01", "1234")
    pid = first_patient(app)
    t = csrf(c, f"/patients/{pid}/assess")
    r = c.post(f"/patients/{pid}/assess", data={"csrf_token": t, "narrative": "보존될 서술", "memo": "보존될 메모",
                                                "proc_observe": "alert_calm", "final_rass": "0"})
    assert r.status_code == 400
    html = r.get_data(as_text=True)
    assert "보존될 서술" in html and "보존될 메모" in html


def test_ai_run_linkage(app, monkeypatch):
    import ai
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(ai, "_call", lambda p, m, n: json.dumps(
        {"status": "SCORED", "rass": -1, "quotes": ["10초 이상 눈을 맞춤"], "reason": "음성에 10초 이상 눈맞춤"}))
    c = app.test_client()
    login(c, "nurse01", "1234")
    pid = first_patient(app)
    t = csrf(c, f"/patients/{pid}/assess")
    narr = "이름을 부르면 10초 이상 눈을 맞춤"
    res = c.post("/api/ai-rass", json={"patient_id": pid, "narrative": narr}, headers={"X-CSRF-Token": t}).get_json()
    assert res["status"] == "SCORED" and res["rass"] == -1
    base = {"csrf_token": t, "proc_observe": "not_alert", "proc_voice": "eye_contact_short", "final_rass": "-2",
            "f1": "0", "f2_errors": "0", "ai_run_id": str(res["run_id"])}
    page = c.get(c.post(f"/patients/{pid}/assess", data={**base, "narrative": narr}).headers["Location"]).get_data(as_text=True)
    assert "SCORED" in page and "불일치" in page
    # 서술을 바꾸면 AI 결과가 연결되지 않음
    page2 = c.get(c.post(f"/patients/{pid}/assess", data={**base, "narrative": narr + " 수정"}).headers["Location"]).get_data(as_text=True)
    assert "NOT_RUN" in page2


def test_stats_scope_and_masking(app):
    c = app.test_client()
    login(c, "nurse02", "1234")
    html = c.get("/stats").get_data(as_text=True)
    assert "중환자실 B" in html and "중환자실 A</td>" not in html


def test_status_change_and_audit(app):
    c = app.test_client()
    login(c, "nurse01", "1234")
    pid = first_patient(app)
    t = csrf(c, "/mypage")
    r = c.post(f"/api/patients/{pid}/status", json={"status": "퇴원"}, headers={"X-CSRF-Token": t})
    assert r.get_json()["ok"]
    assert c.get(f"/patients/{pid}/assess").status_code == 302
    a = app.test_client()
    login(a, "admin", "admin1234")
    assert "PATIENT_STATUS" in a.get("/admin/audit").get_data(as_text=True)


def test_admin_crud(app):
    a = app.test_client()
    login(a, "admin", "admin1234")
    t = csrf(a, "/admin")
    a.post("/admin/nurses", data={"csrf_token": t, "name": "박간호", "username": "nurse03", "password": "abcd",
                                  "employee_no": "N9", "ward": "ICU-A"})
    import db
    with app.app_context():
        uid = db.get_db().execute("SELECT id FROM users WHERE username='nurse03'").fetchone()[0]
    a.post(f"/admin/nurses/{uid}/delete", data={"csrf_token": t, "confirm_username": "nurse03", "confirm_password": "wrong"})
    with app.app_context():
        assert db.get_db().execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone()
    a.post(f"/admin/nurses/{uid}/delete", data={"csrf_token": t, "confirm_username": "nurse03", "confirm_password": "abcd"})
    with app.app_context():
        assert not db.get_db().execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone()
    r = a.post("/admin/patients/new", data={"csrf_token": t, "name": "테스트환자", "room": "A999-1", "age": "70",
                                           "sex": "F", "ward": "ICU-A", "status": "입원", "sedation": "1"})
    assert r.status_code == 302
    assert "테스트환자" in a.get("/admin?q=테스트환자").get_data(as_text=True)


def mimic_patient(app):
    import db
    with app.app_context():
        return db.get_db().execute(
            "SELECT p.id FROM patients p WHERE p.source='mimic' "
            "AND EXISTS (SELECT 1 FROM assessments a WHERE a.patient_id=p.id) LIMIT 1").fetchone()[0]


def test_mimic_imported(app):
    import db
    with app.app_context():
        c = db.get_db()
        assert c.execute("SELECT COUNT(*) FROM patients WHERE source='mimic'").fetchone()[0] == 100
        assert c.execute("SELECT COUNT(*) FROM assessments a JOIN patients p ON p.id=a.patient_id "
                         "WHERE p.source='mimic'").fetchone()[0] > 1000
        # 대량 데이터 대비: MIMIC 환자는 담당 간호사를 배정하지 않음
        assert c.execute("SELECT COUNT(*) FROM patients WHERE source='mimic' AND nurse_id IS NOT NULL").fetchone()[0] == 0
        # RASS -4/-5 는 항상 평가 불가 (앱 규칙과 일치)
        assert c.execute("SELECT COUNT(*) FROM assessments a JOIN patients p ON p.id=a.patient_id "
                         "WHERE p.source='mimic' AND a.final_rass<=-4 AND a.cam_result!='UNASSESSABLE'").fetchone()[0] == 0
    db.init_db()  # 재실행해도 중복 없음
    with app.app_context():
        assert db.get_db().execute("SELECT COUNT(*) FROM patients WHERE source='mimic'").fetchone()[0] == 100


def test_mimic_readonly_and_visible(app):
    import db
    pid = mimic_patient(app)
    a = app.test_client()
    login(a, "admin", "admin1234")
    html = a.get(f"/patients/{pid}").get_data(as_text=True)
    assert "MIMIC-IV v3.1 실제 기록" in html and "정보 수정" not in html
    assert a.get(f"/admin/patients/{pid}/edit").status_code == 302
    assert "MIMIC-IV v3.1 실제 기록" in a.get("/stats?src=mimic").get_data(as_text=True)
    assert a.get("/admin?src=mimic").status_code == 200
    # 담당으로 지정돼도 평가·상태 변경 불가
    with app.app_context():
        c = db.get_db()
        nid = c.execute("SELECT id FROM users WHERE username='nurse01'").fetchone()[0]
        c.execute("UPDATE patients SET nurse_id=? WHERE id=?", (nid, pid))
        c.commit()
    n = app.test_client()
    login(n, "nurse01", "1234")
    assert "새 평가" not in n.get(f"/patients/{pid}").get_data(as_text=True)
    assert n.get(f"/patients/{pid}/assess").status_code == 302
    t = csrf(n, "/mypage")
    assert n.post(f"/api/patients/{pid}/status", json={"status": "입원"}, headers={"X-CSRF-Token": t}).status_code == 400


def test_default_db_has_ten_demo_patients(tmp_path, monkeypatch):
    monkeypatch.setenv("CAM_ICU_DB_PATH", str(tmp_path / "empty.db"))
    for k in ("CAM_ICU_SEED_PATIENTS", "CAM_ICU_SEED_ASSESSMENTS", "CAM_ICU_MIMIC_DIR"):
        monkeypatch.delenv(k, raising=False)
    import db
    db.init_db()
    c = db.connect()
    # 간호사마다 입원 중인 가상 환자 5명
    assert c.execute("SELECT COUNT(*) FROM patients WHERE source='synthetic' AND status='입원'").fetchone()[0] == 10
    assert [r[0] for r in c.execute(
        "SELECT COUNT(*) FROM patients p JOIN users u ON u.id=p.nurse_id GROUP BY u.username ORDER BY u.username")] == [5, 5]
    assert c.execute("SELECT COUNT(*) FROM assessments").fetchone()[0] > 0
    assert c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 3


def test_mimic_overview_aggregates_visible_to_all(app):
    for u, pw in (("nurse01", "1234"), ("admin", "admin1234")):
        c = app.test_client()
        login(c, u, pw)
        html = c.get("/mimic").get_data(as_text=True)
        assert "MIMIC-IV v3.1 전체 분포" in html and "65,366" in html and "506,510" in html
        assert "24.7%" in html and "31.3%" in html and "99.6%" in html
