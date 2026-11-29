"""KY CAM-ICU/RASS v3 — Flask 애플리케이션.

교육·시연용 시스템이며 실제 임상 판단이나 의료진의 진단을 대체하지 않는다.
"""
from __future__ import annotations

import json
import math
import os
import secrets
import time
from collections import Counter, defaultdict
from datetime import timedelta
from functools import wraps

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import ai
import db
import logic
from db import WARDS, audit, get_db

CHART_JS_CDN = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"
PAGE_SIZE = 50
LOCK_AFTER = 5
LOCK_SECONDS = 300


def _secret_key():
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = os.path.join(os.path.dirname(os.path.abspath(db.db_path())), ".secret_key")
    try:
        with open(path) as f:
            return f.read().strip()
    except FileNotFoundError:
        key = secrets.token_hex(32)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(key)
        return key


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("CAM_ICU_SECURE_COOKIE") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        JSON_AS_ASCII=False,
    )
    if test_config:
        app.config.update(test_config)
    app.secret_key = app.config.get("SECRET_KEY") or _secret_key()
    db.init_db(reset=os.environ.get("CAM_ICU_RESET_DB") == "1")
    app.teardown_appcontext(db.close_db)
    _register(app)
    return app


# ---------------- 공통 ----------------

_failed: dict[str, list] = defaultdict(lambda: [0, 0.0])


def current_user():
    if "user" not in g:
        uid = session.get("uid")
        g.user = get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone() if uid else None
    return g.user


def login_required(role=None):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            user = current_user()
            if not user:
                if request.path.startswith("/api/"):
                    return jsonify(error="로그인이 필요합니다."), 401
                return redirect(url_for("login", next=request.path))
            if role and user["role"] != role:
                abort(403)
            return fn(*a, **kw)
        return wrapper
    return deco


def load_patient(pid: int):
    p = get_db().execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
    if not p:
        abort(404)
    user = current_user()
    if user["role"] != "admin" and p["nurse_id"] != user["id"]:
        abort(403)
    return p


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


LATEST_SQL = """
SELECT p.*, a.id AS a_id, a.cam_result, a.final_rass, a.assessed_at, a.memo,
       u.name AS nurse_name
FROM patients p
LEFT JOIN assessments a ON a.id = (
    SELECT id FROM assessments WHERE patient_id = p.id
    ORDER BY assessed_at DESC, id DESC LIMIT 1)
LEFT JOIN users u ON u.id = p.nurse_id
"""


def enrich(rows, now=None):
    now = now or logic.utcnow()
    out = []
    for r in rows:
        d = dict(r)
        d["reassess"] = logic.reassess_status(d.get("cam_result"), d.get("assessed_at"), now)
        out.append(d)
    return out


SORTS = {
    "room": ("병실 순", lambda d: d["room"]),
    "risk": ("위험 순", lambda d: (logic.RISK_ORDER.get(d["cam_result"], 2),
                                  -abs(d["final_rass"] or 0), d["room"])),
    "reassess": ("재평가 필요 순", lambda d: (d["reassess"]["priority"],
                                         d["reassess"]["seconds_left"] if d["reassess"]["seconds_left"] is not None else 0)),
    "name": ("이름 순", lambda d: d["name"]),
    "recent": ("최근 검사 순", lambda d: d["assessed_at"] or ""),
}


def sort_rows(rows, key):
    key = key if key in SORTS else "room"
    rows.sort(key=SORTS[key][1], reverse=(key == "recent"))
    # 퇴원/전동 환자는 항상 뒤로
    rows.sort(key=lambda d: d["status"] != "입원")
    return key


def _bool_field(v):
    if v in ("1", "true", "yes", "on"):
        return True
    if v in ("0", "false", "no"):
        return False
    return None


def _opt_int(v):
    return None if v in (None, "") else v


# ---------------- 라우트 ----------------

def _register(app: Flask):

    def chart_js_url():
        # colab_start 가 내려받은 로컬 사본이 있으면 사용 (CDN 차단 환경 대비)
        if os.path.exists(os.path.join(app.static_folder, "vendor", "chart.umd.min.js")):
            return url_for("static", filename="vendor/chart.umd.min.js")
        return CHART_JS_CDN

    @app.context_processor
    def inject():
        return {"me": current_user(), "csrf_token": csrf_token, "WARDS": WARDS, "chart_js_url": chart_js_url,
                "RASS_LABELS": logic.RASS_LABELS, "APP_VERSION": logic.APP_VERSION, "SOURCES": db.SOURCES, "MIMIC_LABEL": db.MIMIC_LABEL,
                "ai_provider": ai.configured_provider()}

    app.jinja_env.filters["kst"] = logic.kst
    app.jinja_env.filters["ward"] = lambda w: WARDS.get(w, w or "-")
    app.jinja_env.filters["signed"] = lambda v: "-" if v is None else f"{v:+d}" if v else "0"

    @app.before_request
    def check_csrf():
        if request.method == "POST":
            token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
            if not token or token != session.get("csrf"):
                if request.path.startswith("/api/"):
                    return jsonify(error="보안 토큰이 만료되었습니다. 새로고침 후 다시 시도하세요."), 400
                flash("보안 토큰이 만료되었습니다. 다시 시도하세요.", "error")
                return redirect(request.referrer or url_for("index"))

    @app.after_request
    def headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp

    @app.errorhandler(403)
    def forbidden(_e):
        return render_template("error.html", code=403,
                               message="담당하지 않은 환자이거나 접근 권한이 없습니다."), 403

    @app.errorhandler(404)
    def notfound(_e):
        return render_template("error.html", code=404, message="페이지를 찾을 수 없습니다."), 404

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "version": logic.APP_VERSION}

    @app.get("/")
    def index():
        user = current_user()
        if not user:
            return redirect(url_for("login"))
        return redirect(url_for("admin_home" if user["role"] == "admin" else "dashboard"))

    # ---- 인증 ----
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            cnt, until = _failed[username]
            if until > time.time():
                flash(f"로그인 실패가 반복되어 {int(until - time.time())}초 동안 잠겼습니다.", "error")
                return render_template("login.html", username=username), 429
            conn = get_db()
            user = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            if not user or not check_password_hash(user["password_hash"], password):
                cnt += 1
                _failed[username] = [0, time.time() + LOCK_SECONDS] if cnt >= LOCK_AFTER else [cnt, 0.0]
                audit(conn, None, "LOGIN_FAIL", username)
                conn.commit()
                flash("아이디 또는 비밀번호가 올바르지 않습니다.", "error")
                return render_template("login.html", username=username), 401
            _failed.pop(username, None)
            session.clear()
            session.permanent = True
            session["uid"] = user["id"]
            conn.execute("UPDATE users SET last_login_at=? WHERE id=?",
                         (logic.to_iso(logic.utcnow()), user["id"]))
            audit(conn, user, "LOGIN")
            conn.commit()
            nxt = request.args.get("next", "")
            if nxt.startswith("/") and not nxt.startswith("//"):
                return redirect(nxt)
            return redirect(url_for("index"))
        return render_template("login.html", username="")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ---- 간호사 대시보드 ----
    @app.get("/dashboard")
    @login_required("nurse")
    def dashboard():
        me = current_user()
        rows = enrich(get_db().execute(LATEST_SQL + " WHERE p.nurse_id=? AND p.status='입원'",
                                       (me["id"],)).fetchall())
        sort = sort_rows(rows, request.args.get("sort", "room"))
        counts = Counter(r["reassess"]["code"] for r in rows)
        return render_template("dashboard.html", rows=rows, sort=sort, sorts=SORTS,
                               counts=counts, hospital=os.environ.get("CAM_ICU_HOSPITAL", "KY 대학병원"))

    # ---- 환자 상세 ----
    @app.get("/patients/<int:pid>")
    @login_required()
    def patient_detail(pid):
        p = load_patient(pid)
        conn = get_db()
        hist = conn.execute("SELECT * FROM assessments WHERE patient_id=? ORDER BY assessed_at DESC, id DESC",
                            (pid,)).fetchall()
        nurse = conn.execute("SELECT name FROM users WHERE id=?", (p["nurse_id"],)).fetchone()
        chron = list(reversed(hist))[-60:]
        chart = {"labels": [logic.kst(a["assessed_at"], "%m-%d %H:%M") for a in chron],
                 "rass": [a["final_rass"] for a in chron],
                 "cam": [a["cam_result"] for a in chron]}
        latest = hist[0] if hist else None
        rs = logic.reassess_status(latest["cam_result"] if latest else None,
                                   latest["assessed_at"] if latest else None)
        return render_template("patient.html", p=p, hist=hist, chart=chart, nurse=nurse,
                               reassess=rs)

    # ---- 평가 ----
    @app.route("/patients/<int:pid>/assess", methods=["GET", "POST"])
    @login_required("nurse")
    def assess(pid):
        p = load_patient(pid)
        if p["source"] == "mimic":
            flash("MIMIC-IV 실제 기록 환자는 조회만 가능합니다.", "error")
            return redirect(url_for("patient_detail", pid=pid))
        if p["status"] != "입원":
            flash("입원 중인 환자만 평가할 수 있습니다.", "error")
            return redirect(url_for("patient_detail", pid=pid))
        form = request.form if request.method == "POST" else {}
        error = None
        if request.method == "POST":
            try:
                aid = _save_assessment(p, request.form)
                return redirect(url_for("assessment_result", aid=aid))
            except logic.ValidationError as e:
                error = str(e)
        return render_template("assess.html", p=p, form=form, error=error,
                               procedure=logic.PROCEDURE, defs=logic.RASS_DEFINITIONS), (400 if error else 200)

    def _save_assessment(p, f):
        me = current_user()
        conn = get_db()
        narrative = (f.get("narrative") or "").strip()
        proc_rass = logic.rass_from_procedure(f.get("proc_observe"), f.get("proc_voice") or None,
                                              f.get("proc_physical") or None)
        final_rass = logic.parse_rass(f.get("final_rass"))
        f1 = f2e = f4e = None
        if final_rass >= -3:
            f1 = _bool_field(f.get("f1"))
            if _opt_int(f.get("f2_errors")) is not None:
                f2e = logic.parse_count(f.get("f2_errors"), 0, 10, "F2 오류 개수")
            if _opt_int(f.get("f4_errors")) is not None:
                f4e = logic.parse_count(f.get("f4_errors"), 0, 5, "F4 오류 개수")
        cam = logic.compute_cam_icu(final_rass, f1, f2e, f4e)
        if cam["result"] == "UNASSESSABLE":
            f2e = f4e = None

        ai_res = {"status": "NOT_RUN"}
        run_id = f.get("ai_run_id")
        if run_id:
            run = conn.execute("SELECT * FROM ai_runs WHERE id=? AND user_id=? AND patient_id=?",
                               (run_id, me["id"], p["id"])).fetchone()
            if run and run["narrative"] == narrative:
                ai_res = json.loads(run["result_json"])
            elif run:
                ai_res = {"status": "NOT_RUN",
                          "reason": "AI 해석 후 관찰 서술이 수정되어 AI 결과를 연결하지 않았습니다."}
        cur = conn.execute(
            """INSERT INTO assessments(patient_id,nurse_id,nurse_name,assessed_at,proc_observe,proc_voice,
               proc_physical,procedure_rass,narrative,ai_status,ai_rass,ai_criterion,ai_quotes,ai_reason,
               ai_provider,ai_model,final_rass,f1,f2_errors,f2,f3,f4_errors,f4,cam_result,memo,is_synthetic)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
            (p["id"], me["id"], me["name"], logic.to_iso(logic.utcnow()),
             f.get("proc_observe"), f.get("proc_voice") or None, f.get("proc_physical") or None,
             proc_rass, narrative or None, ai_res["status"], ai_res.get("rass"),
             ai_res.get("criterion"), json.dumps(ai_res.get("quotes") or [], ensure_ascii=False),
             ai_res.get("reason"), ai_res.get("provider"), ai_res.get("model"), final_rass,
             _b(cam["f1"]), f2e, _b(cam["f2"]), _b(cam["f3"]), f4e, _b(cam["f4"]),
             cam["result"], (f.get("memo") or "").strip()[:1000] or None))
        audit(conn, me, "ASSESSMENT_SAVE", f"patient:{p['id']}",
              {"assessment_id": cur.lastrowid, "result": cam["result"], "final_rass": final_rass,
               "ai_status": ai_res["status"]})
        conn.commit()
        return cur.lastrowid

    @app.post("/api/ai-rass")
    @login_required("nurse")
    def api_ai_rass():
        data = request.get_json(silent=True) or {}
        try:
            pid = int(data.get("patient_id"))
        except (TypeError, ValueError):
            return jsonify(error="patient_id 가 필요합니다."), 400
        p = load_patient(pid)
        narrative = (data.get("narrative") or "").strip()
        res = ai.suggest_rass(narrative)
        conn = get_db()
        cur = conn.execute("INSERT INTO ai_runs(user_id,patient_id,narrative,result_json,created_at) VALUES (?,?,?,?,?)",
                           (current_user()["id"], p["id"], narrative, json.dumps(res, ensure_ascii=False),
                            logic.to_iso(logic.utcnow())))
        conn.commit()
        res["run_id"] = cur.lastrowid
        res["label"] = logic.RASS_LABELS.get(res["rass"]) if res["rass"] is not None else None
        return jsonify(res)

    @app.get("/assessments/<int:aid>")
    @login_required()
    def assessment_result(aid):
        a = get_db().execute("SELECT * FROM assessments WHERE id=?", (aid,)).fetchone()
        if not a:
            abort(404)
        p = load_patient(a["patient_id"])
        quotes = json.loads(a["ai_quotes"] or "[]")
        proc_labels = {stage: {c: l for c, l, _ in opts} for stage, opts in logic.PROCEDURE.items()}
        return render_template("result.html", a=a, p=p, quotes=quotes, proc_labels=proc_labels)

    # ---- 근무 인계 ----
    @app.get("/handoff")
    @login_required("nurse")
    def handoff():
        me = current_user()
        conn = get_db()
        pts = conn.execute("SELECT * FROM patients WHERE nurse_id=? AND status='입원'", (me["id"],)).fetchall()
        now = logic.utcnow()
        items = []
        for p in pts:
            last2 = conn.execute("SELECT * FROM assessments WHERE patient_id=? ORDER BY assessed_at DESC, id DESC LIMIT 2",
                                 (p["id"],)).fetchall()
            cur = last2[0] if last2 else None
            prev = last2[1] if len(last2) > 1 else None
            rs = logic.reassess_status(cur["cam_result"] if cur else None,
                                       cur["assessed_at"] if cur else None, now)
            flags = []
            if not cur:
                flags.append(("never", "미평가"))
            if rs["code"] == "overdue":
                flags.append(("overdue", "재평가 마감 초과"))
            if cur and prev:
                if cur["cam_result"] == "POSITIVE" and prev["cam_result"] != "POSITIVE":
                    flags.append(("pos_new", "CAM-ICU 양성 전환"))
                elif prev["cam_result"] == "POSITIVE" and cur["cam_result"] != "POSITIVE":
                    flags.append(("pos_off", "CAM-ICU 양성 해제"))
                if abs(cur["final_rass"] - prev["final_rass"]) >= 2:
                    flags.append(("rass", f"RASS {prev['final_rass']:+d} → {cur['final_rass']:+d}"))
            weight = {"overdue": 0, "pos_new": 1, "never": 2, "rass": 3, "pos_off": 4}
            pr = min([weight[c] for c, _ in flags], default=9)
            if pr == 9 and cur and cur["cam_result"] == "POSITIVE":
                pr = 5
            items.append({"p": p, "cur": cur, "prev": prev, "rs": rs, "flags": flags, "priority": pr})
        items.sort(key=lambda x: (x["priority"], x["p"]["room"]))
        return render_template("handoff.html", items=items, now=logic.to_iso(now))

    # ---- 마이페이지 ----
    @app.get("/mypage")
    @login_required("nurse")
    def mypage():
        me = current_user()
        conn = get_db()
        st = dict(conn.execute("SELECT cam_result, COUNT(*) FROM assessments WHERE nurse_id=? GROUP BY cam_result",
                               (me["id"],)).fetchall())
        stats = {"total": sum(st.values()), "pos": st.get("POSITIVE", 0),
                 "neg": st.get("NEGATIVE", 0), "una": st.get("UNASSESSABLE", 0)}
        rows = enrich(conn.execute(LATEST_SQL + " WHERE p.nurse_id=?", (me["id"],)).fetchall())
        sort = sort_rows(rows, request.args.get("sort", "room"))
        return render_template("mypage.html", stats=stats, rows=rows, sort=sort, sorts=SORTS,
                               statuses=db.PATIENT_STATUSES)

    @app.post("/api/patients/<int:pid>/status")
    @login_required()
    def api_patient_status(pid):
        p = load_patient(pid)
        if p["source"] == "mimic":
            return jsonify(error="MIMIC-IV 실제 기록 환자는 상태를 변경할 수 없습니다."), 400
        status = (request.get_json(silent=True) or {}).get("status")
        if status not in db.PATIENT_STATUSES:
            return jsonify(error="잘못된 상태 값입니다."), 400
        conn = get_db()
        conn.execute("UPDATE patients SET status=? WHERE id=?", (status, pid))
        audit(conn, current_user(), "PATIENT_STATUS", f"patient:{pid}", {"from": p["status"], "to": status})
        conn.commit()
        return jsonify(ok=True, status=status)

    # ---- 통계 ----
    @app.get("/mimic")
    @login_required()
    def mimic_overview():
        """MIMIC-IV v3.1 전체 분포 — 집계값만(환자 단위 기록 없음). 공개 사이트·팀원 PC 에서도 표시 가능."""
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aggregates", "mimic_iv_v31.json")
        with open(path, encoding="utf-8") as f:
            agg = json.load(f)
        cam = agg["cam"]
        assessable = cam["POSITIVE"] + cam["NEGATIVE"]
        n_cam = assessable + cam["UNASSESSABLE"]
        rass_total = sum(agg["rass"].values())
        groups = sorted(agg["primary_dx"]["groups"].items(), key=lambda kv: (kv[0] == "기타", -kv[1]))
        stays = agg["scale"]["icu_stays"]
        view = {
            "pos_rate": _rate(cam["POSITIVE"], assessable),
            "pos_rate_all": _rate(cam["POSITIVE"], n_cam),
            "stay_pos_rate": _rate(cam["stays_ever_positive"], agg["scale"]["stays_with_cam"]),
            "unassessable_pct": _rate(cam["UNASSESSABLE"], n_cam),
            "rass_pct": {k: _rate(v, rass_total) for k, v in agg["rass"].items()},
            "dx": [(g, n, _rate(n, agg["primary_dx"]["n"])) for g, n in groups],
            "sed": [(k, n, _rate(n, stays)) for k, n in agg["sedation_stays"].items() if k != "any"],
            "sed_any": _rate(agg["sedation_stays"]["any"], stays),
        }
        fv = agg.get("f3_validation")
        if fv:
            view["f3_agree"] = round(100 * fv["agree"] / fv["compared"], 1) if fv["compared"] else None
        charts = {
            "cam": [cam["POSITIVE"], cam["NEGATIVE"], cam["UNASSESSABLE"]],
            "rass_labels": [f"{s:+d}" if s else "0" for s in range(-5, 5)],
            "rass": [agg["rass"][str(s)] for s in range(-5, 5)],
            "dx_labels": [g for g, _, _ in view["dx"]],
            "dx": [n for _, n, _ in view["dx"]],
        }
        return render_template("mimic_overview.html", agg=agg, view=view, charts=charts)

    @app.get("/stats")
    @login_required()
    def stats():
        me = current_user()
        conn = get_db()
        if me["role"] == "admin":
            ward = request.args.get("ward")
            wards = [ward] if ward in WARDS else list(WARDS)
        else:
            ward = me["ward"]
            wards = [me["ward"]]
        src = request.args.get("src", "")
        src = src if src in db.SOURCES else ""
        ph = ",".join("?" * len(wards))
        sw, sa = (" AND p.source=?", [src]) if src else ("", [])
        total_pat = conn.execute(f"SELECT COUNT(*) FROM patients p WHERE p.ward IN ({ph}){sw}", wards + sa).fetchone()[0]
        # 집계는 SQL 에서 (MIMIC Full 수십만 건에서도 1초 안팎)
        base = f"FROM assessments a JOIN patients p ON p.id=a.patient_id WHERE p.ward IN ({ph}){sw}"
        args = wards + sa
        cam, ward_cam, rass_dist = Counter(), {w: Counter() for w in wards}, Counter()
        for w, res, rass, n in conn.execute(
                f"SELECT p.ward, a.cam_result, a.final_rass, COUNT(*) {base} GROUP BY 1, 2, 3", args).fetchall():
            cam[res] += n
            ward_cam[w][res] += n
            rass_dist[rass] += n
        n_assess = sum(cam.values())
        assessable = cam["POSITIVE"] + cam["NEGATIVE"]
        now = logic.utcnow()
        week_ago = logic.to_iso(now - timedelta(days=7))
        last7 = conn.execute(f"SELECT COUNT(*) {base} AND a.assessed_at >= ?", args + [week_ago]).fetchone()[0]

        # 최근 12주 (KST 기준, 이번 주 포함)
        today = now.astimezone(logic.KST).date()
        week0 = today - timedelta(days=today.weekday()) - timedelta(weeks=11)
        weeks = [week0 + timedelta(weeks=i) for i in range(12)]
        wk_pos, wk_all = Counter(), Counter()
        kst_day = "date(a.assessed_at, '+9 hours')"
        for idx, n_all, n_pos in conn.execute(
                f"""SELECT CAST((julianday({kst_day}) - julianday(?)) / 7 AS INTEGER) AS idx,
                           SUM(a.cam_result != 'UNASSESSABLE'), SUM(a.cam_result = 'POSITIVE')
                    {base} AND {kst_day} >= ? GROUP BY idx""",
                [week0.isoformat()] + args + [week0.isoformat()]).fetchall():
            if 0 <= idx < 12:
                wk_all[idx], wk_pos[idx] = n_all or 0, n_pos or 0
        trend = {"labels": [w.strftime("%m/%d") for w in weeks],
                 "pos": [wk_pos[i] for i in range(12)],
                 "rate": [round(100 * wk_pos[i] / wk_all[i], 1) if wk_all[i] else None for i in range(12)]}

        ward_rows = []
        for w in wards:
            c = ward_cam[w]
            npat = conn.execute(f"SELECT COUNT(*), SUM(status='입원') FROM patients p WHERE ward=?{sw}", [w] + sa).fetchone()
            ward_rows.append({"ward": w, "patients": npat[0], "admitted": npat[1] or 0, "assess": sum(c.values()),
                              "pos": c["POSITIVE"], "neg": c["NEGATIVE"], "una": c["UNASSESSABLE"],
                              "rate": _rate(c["POSITIVE"], c["POSITIVE"] + c["NEGATIVE"])})
        top = conn.execute(
            f"""SELECT p.id, p.name, p.code, p.room, p.ward, p.nurse_id, COUNT(*) AS n
                FROM assessments a JOIN patients p ON p.id=a.patient_id
                WHERE a.cam_result='POSITIVE' AND p.ward IN ({ph}){sw}
                GROUP BY p.id ORDER BY n DESC, p.id LIMIT 10""", wards + sa).fetchall()
        top_rows = []
        for t in top:
            visible = me["role"] == "admin" or t["nurse_id"] == me["id"]
            top_rows.append({**dict(t), "visible": visible,
                             "display": t["name"] if visible else _mask(t["name"])})
        charts = {
            "cam": [cam["POSITIVE"], cam["NEGATIVE"], cam["UNASSESSABLE"]],
            "rass_labels": [f"{s:+d}" if s else "0" for s in range(-5, 5)],
            "rass": [rass_dist.get(s, 0) for s in range(-5, 5)],
            "trend": trend,
            "ward_labels": [WARDS[w["ward"]] for w in ward_rows],
            "ward_patients": [w["patients"] for w in ward_rows],
            "ward_assess": [w["assess"] for w in ward_rows],
        }
        summary = {"patients": total_pat, "assess": n_assess,
                   "pos_rate": _rate(cam["POSITIVE"], assessable),
                   "pos_rate_all": _rate(cam["POSITIVE"], n_assess), "last7": last7}
        return render_template("stats.html", summary=summary, ward_rows=ward_rows, top=top_rows,
                               charts=charts, ward=ward, src=src, scope_all=me["role"] == "admin" and ward not in WARDS)

    # ---- 관리자 ----
    @app.get("/admin")
    @login_required("admin")
    def admin_home():
        conn = get_db()
        nurses = conn.execute(
            """SELECT u.*, (SELECT COUNT(*) FROM patients p WHERE p.nurse_id=u.id AND p.status='입원') AS n_active,
               (SELECT COUNT(*) FROM patients p WHERE p.nurse_id=u.id) AS n_all
               FROM users u WHERE role='nurse' ORDER BY u.id""").fetchall()
        ward = request.args.get("ward", "")
        q = request.args.get("q", "").strip()
        status = request.args.get("status", "")
        where, args = [], []
        if ward in WARDS:
            where.append("p.ward=?"); args.append(ward)
        if status in db.PATIENT_STATUSES:
            where.append("p.status=?"); args.append(status)
        src = request.args.get("src", "")
        if src in db.SOURCES:
            where.append("p.source=?"); args.append(src)
        if q:
            where.append("(p.name LIKE ? OR p.code LIKE ? OR p.room LIKE ?)")
            args += [f"%{q}%"] * 3
        wsql = (" WHERE " + " AND ".join(where)) if where else ""
        total = conn.execute(f"SELECT COUNT(*) FROM patients p{wsql}", args).fetchone()[0]
        pages = max(1, math.ceil(total / PAGE_SIZE))
        page = min(max(1, request.args.get("page", 1, type=int)), pages)
        pts = conn.execute(
            f"""SELECT p.*, u.name AS nurse_name FROM patients p LEFT JOIN users u ON u.id=p.nurse_id{wsql}
                ORDER BY (p.status='입원') DESC, p.ward, p.room, p.id LIMIT ? OFFSET ?""",
            args + [PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()
        return render_template("admin.html", nurses=nurses, pts=pts, total=total, page=page, pages=pages,
                               ward=ward, q=q, status=status, src=src, statuses=db.PATIENT_STATUSES)

    @app.post("/admin/nurses")
    @login_required("admin")
    def admin_nurse_create():
        f = request.form
        username, pw = f.get("username", "").strip(), f.get("password", "")
        name, emp, ward = f.get("name", "").strip(), f.get("employee_no", "").strip(), f.get("ward")
        if not (username and pw and name and ward in WARDS):
            flash("아이디, 비밀번호, 이름, 병동은 필수입니다.", "error")
            return redirect(url_for("admin_home"))
        if len(pw) < 4:
            flash("비밀번호는 4자 이상이어야 합니다.", "error")
            return redirect(url_for("admin_home"))
        conn = get_db()
        if conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            flash("이미 사용 중인 아이디입니다.", "error")
            return redirect(url_for("admin_home"))
        conn.execute("INSERT INTO users(username,password_hash,name,role,employee_no,ward,created_at) VALUES (?,?,?,?,?,?,?)",
                     (username, generate_password_hash(pw, method="pbkdf2:sha256"), name, "nurse", emp, ward,
                      logic.to_iso(logic.utcnow())))
        audit(conn, current_user(), "NURSE_CREATE", username)
        conn.commit()
        flash(f"간호사 {name}({username}) 계정을 등록했습니다.", "ok")
        return redirect(url_for("admin_home"))

    @app.post("/admin/nurses/<int:uid>/delete")
    @login_required("admin")
    def admin_nurse_delete(uid):
        conn = get_db()
        n = conn.execute("SELECT * FROM users WHERE id=? AND role='nurse'", (uid,)).fetchone()
        if not n:
            abort(404)
        if (request.form.get("confirm_username") != n["username"]
                or not check_password_hash(n["password_hash"], request.form.get("confirm_password", ""))):
            flash("삭제 확인 실패: 해당 간호사의 아이디와 비밀번호가 일치하지 않습니다.", "error")
            return redirect(url_for("admin_home"))
        conn.execute("UPDATE patients SET nurse_id=NULL WHERE nurse_id=?", (uid,))
        conn.execute("DELETE FROM users WHERE id=?", (uid,))
        audit(conn, current_user(), "NURSE_DELETE", n["username"])
        conn.commit()
        flash(f"{n['name']} 계정을 삭제했습니다. 담당 환자는 미배정 상태가 되었습니다.", "ok")
        return redirect(url_for("admin_home"))

    def _patient_form_values(f):
        vals = {k: (f.get(k) or "").strip() for k in
                ("name", "room", "age", "sex", "ward", "status", "diagnosis", "admitted_on", "nurse_id")}
        vals["sedation"] = 1 if f.get("sedation") else 0
        if not vals["name"] or not vals["room"] or vals["ward"] not in WARDS:
            raise logic.ValidationError("이름, 병실, 병동은 필수입니다.")
        if vals["sex"] not in ("M", "F"):
            raise logic.ValidationError("성별을 선택하세요.")
        if vals["status"] not in db.PATIENT_STATUSES:
            raise logic.ValidationError("상태 값이 올바르지 않습니다.")
        vals["age"] = logic.parse_count(vals["age"], 0, 120, "나이") if vals["age"] else None
        vals["nurse_id"] = int(vals["nurse_id"]) if vals["nurse_id"] else None
        if vals["nurse_id"]:
            n = get_db().execute("SELECT ward FROM users WHERE id=? AND role='nurse'", (vals["nurse_id"],)).fetchone()
            if not n:
                raise logic.ValidationError("존재하지 않는 간호사입니다.")
        return vals

    @app.route("/admin/patients/new", methods=["GET", "POST"])
    @app.route("/admin/patients/<int:pid>/edit", methods=["GET", "POST"])
    @login_required("admin")
    def admin_patient_form(pid=None):
        conn = get_db()
        p = conn.execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone() if pid else None
        if pid and not p:
            abort(404)
        if p and p["source"] == "mimic":
            flash("MIMIC-IV 실제 기록 환자는 수정할 수 없습니다 (원자료 보존).", "error")
            return redirect(url_for("patient_detail", pid=pid))
        nurses = conn.execute("SELECT id,name,username,ward FROM users WHERE role='nurse' ORDER BY ward,name").fetchall()
        if request.method == "POST":
            try:
                v = _patient_form_values(request.form)
            except logic.ValidationError as e:
                flash(str(e), "error")
                return render_template("patient_form.html", p=request.form, pid=pid, nurses=nurses,
                                       statuses=db.PATIENT_STATUSES), 400
            cols = ["name", "room", "age", "sex", "ward", "status", "diagnosis", "admitted_on", "sedation", "nurse_id"]
            if p:
                conn.execute(f"UPDATE patients SET {', '.join(c + '=?' for c in cols)} WHERE id=?",
                             [v[c] for c in cols] + [pid])
                changes = {c: [p[c], v[c]] for c in cols if str(p[c] if p[c] is not None else "") != str(v[c] if v[c] is not None else "")}
                audit(conn, current_user(), "PATIENT_UPDATE", f"patient:{pid}", changes)
            else:
                last = conn.execute("SELECT MAX(id) FROM patients").fetchone()[0] or 0
                code = f"P{last + 1:06d}"
                while conn.execute("SELECT 1 FROM patients WHERE code=?", (code,)).fetchone():
                    last += 1
                    code = f"P{last + 1:06d}"
                cur = conn.execute(
                    f"INSERT INTO patients(code,{','.join(cols)},created_at) VALUES (?,{','.join('?' * len(cols))},?)",
                    [code] + [v[c] for c in cols] + [logic.to_iso(logic.utcnow())])
                pid = cur.lastrowid
                audit(conn, current_user(), "PATIENT_CREATE", f"patient:{pid}", {"code": code})
            conn.commit()
            flash("환자 정보를 저장했습니다.", "ok")
            return redirect(url_for("admin_home", q=v["name"]))
        return render_template("patient_form.html", p=p, pid=pid, nurses=nurses, statuses=db.PATIENT_STATUSES)

    @app.post("/admin/patients/<int:pid>/delete")
    @login_required("admin")
    def admin_patient_delete(pid):
        conn = get_db()
        p = conn.execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
        if not p:
            abort(404)
        n = conn.execute("SELECT COUNT(*) FROM assessments WHERE patient_id=?", (pid,)).fetchone()[0]
        conn.execute("DELETE FROM patients WHERE id=?", (pid,))
        audit(conn, current_user(), "PATIENT_DELETE", f"patient:{pid}",
              {"code": p["code"], "name": p["name"], "assessments_deleted": n})
        conn.commit()
        flash(f"{p['name']}({p['code']}) 환자와 평가 기록 {n}건을 삭제했습니다.", "ok")
        return redirect(url_for("admin_home"))

    @app.get("/admin/audit")
    @login_required("admin")
    def admin_audit():
        logs = get_db().execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 300").fetchall()
        return render_template("audit.html", logs=logs)


def _b(v):
    return None if v is None else int(bool(v))


def _rate(n, d):
    return round(100 * n / d, 1) if d else 0.0


def _mask(name):
    return name[0] + "*" * (len(name) - 1) if name else "-"


app = None

if __name__ == "__main__":
    app = create_app()
    port = int(os.environ.get("PORT", 5000))
    host = os.environ.get("HOST", "127.0.0.1")
    print(f"KY CAM-ICU/RASS {logic.APP_VERSION} → http://{host}:{port}")
    app.run(host=host, port=port, debug=False, threaded=True)
