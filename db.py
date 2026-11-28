"""SQLite 스키마, 연결, 감사 로그, 가상 데이터 생성."""
from __future__ import annotations

import json
import os
import random
import sqlite3
from datetime import timedelta

from flask import g
from werkzeug.security import generate_password_hash

import logic

WARDS = {"ICU-A": "중환자실 A", "ICU-B": "중환자실 B"}
PATIENT_STATUSES = ["입원", "퇴원", "전동"]
# 주진단 질환군 분포 — MIMIC-IV v2.2 hosp, ICU 성인 입원 67,764건 (seq_num=1, ICD 코드 기준)
DIAGNOSES = [
    ("패혈증", 10.0), ("관상동맥질환·심근경색", 10.4), ("심부전", 3.6), ("판막질환", 4.7),
    ("부정맥", 2.2), ("뇌졸중·두개내출혈", 5.8), ("호흡부전", 2.4), ("폐렴", 2.6),
    ("외상", 8.0), ("위장관 출혈", 2.2), ("급성 신손상", 1.1), ("종양", 6.6), ("기타", 40.3),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin','nurse')),
    employee_no TEXT,
    ward TEXT,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    room TEXT NOT NULL,
    age INTEGER,
    sex TEXT CHECK (sex IN ('M','F')),
    ward TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '입원',
    diagnosis TEXT,
    admitted_on TEXT,
    sedation INTEGER NOT NULL DEFAULT 0,
    nurse_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'synthetic'
);
CREATE INDEX IF NOT EXISTS ix_patients_nurse ON patients(nurse_id);
CREATE INDEX IF NOT EXISTS ix_patients_ward ON patients(ward);
CREATE TABLE IF NOT EXISTS ai_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    patient_id INTEGER NOT NULL,
    narrative TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    nurse_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    nurse_name TEXT,
    assessed_at TEXT NOT NULL,
    proc_observe TEXT, proc_voice TEXT, proc_physical TEXT,
    procedure_rass INTEGER,
    narrative TEXT,
    ai_status TEXT NOT NULL DEFAULT 'NOT_RUN',
    ai_rass INTEGER, ai_criterion TEXT, ai_quotes TEXT, ai_reason TEXT,
    ai_provider TEXT, ai_model TEXT,
    final_rass INTEGER NOT NULL,
    f1 INTEGER, f2_errors INTEGER, f2 INTEGER, f3 INTEGER,
    f4_errors INTEGER, f4 INTEGER,
    cam_result TEXT NOT NULL CHECK (cam_result IN ('POSITIVE','NEGATIVE','UNASSESSABLE')),
    memo TEXT,
    is_synthetic INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_assess_patient ON assessments(patient_id, assessed_at);
CREATE INDEX IF NOT EXISTS ix_assess_time ON assessments(assessed_at);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    user_id INTEGER,
    username TEXT,
    action TEXT NOT NULL,
    target TEXT,
    detail TEXT
);
"""


def db_path() -> str:
    default = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "data", "cam_icu_v3.db")
    return os.environ.get("CAM_ICU_DB_PATH", default)


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or db_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def audit(conn, user, action, target=None, detail=None):
    conn.execute(
        "INSERT INTO audit_log(at,user_id,username,action,target,detail) VALUES (?,?,?,?,?,?)",
        (logic.to_iso(logic.utcnow()), user["id"] if user else None,
         user["username"] if user else None, action, target,
         json.dumps(detail, ensure_ascii=False) if isinstance(detail, (dict, list)) else detail),
    )


# ---------------- 초기화 ----------------

def init_db(path: str | None = None, reset: bool = False, seed: bool = True,
            n_patients: int | None = None, n_assessments: int | None = None,
            rng_seed: int = 42) -> None:
    path = path or db_path()
    if reset and os.path.exists(path):
        os.remove(path)
    conn = connect(path)
    conn.executescript(SCHEMA)
    _migrate(conn)
    has_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if not has_users:
        _create_accounts(conn)
        if seed:
            n_patients = n_patients or int(os.environ.get("CAM_ICU_SEED_PATIENTS", 10000))
            n_assessments = n_assessments or int(os.environ.get("CAM_ICU_SEED_ASSESSMENTS", 10000))
            seed_synthetic(conn, n_patients, n_assessments, rng_seed)
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (logic.APP_VERSION,))
        conn.commit()
    elif os.environ.get("CAM_ICU_ADMIN_PASSWORD"):
        # 기존 DB 에서도 환경변수로 관리자 비밀번호를 교체할 수 있게 함 (공개 링크 시연 대비)
        conn.execute("UPDATE users SET password_hash=? WHERE username='admin'",
                     (generate_password_hash(os.environ["CAM_ICU_ADMIN_PASSWORD"], method="pbkdf2:sha256"),))
        conn.commit()
    if os.environ.get("CAM_ICU_LOAD_DEMO", "1") != "0":
        import_mimic_demo(conn)
    conn.close()


def _migrate(conn):
    """이전 v3 DB 호환: patients.source 컬럼이 없으면 추가."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(patients)")]
    if "source" not in cols:
        conn.execute("ALTER TABLE patients ADD COLUMN source TEXT NOT NULL DEFAULT 'synthetic'")
        conn.commit()


SOURCES = {"synthetic": "가상", "mimic_demo": "MIMIC Demo"}
DEMO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mimic_demo")


def import_mimic_demo(conn, demo_dir: str | None = None) -> int:
    """MIMIC-IV Demo v2.2 실제 기록을 퇴원 환자로 가져온다 (이미 있으면 건너뜀).

    날짜는 환자별 마지막 ICU 퇴실을 '현재 - end_days_ago 일'에 두고, 환자 내부 시간 간격은 원자료 그대로 유지한다.
    """
    import csv
    demo_dir = demo_dir or DEMO_DIR
    pfile, afile = os.path.join(demo_dir, "demo_patients.csv"), os.path.join(demo_dir, "demo_assessments.csv")
    if not (os.path.exists(pfile) and os.path.exists(afile)):
        return 0
    if conn.execute("SELECT 1 FROM patients WHERE source='mimic_demo' LIMIT 1").fetchone():
        return 0
    if not conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return 0
    nurses = {r["ward"]: r["id"] for r in conn.execute("SELECT id, ward FROM users WHERE role='nurse' ORDER BY id")}
    now = logic.utcnow()
    with open(pfile, encoding="utf-8") as f:
        pats = list(csv.DictReader(f))
    with open(afile, encoding="utf-8") as f:
        assess = list(csv.DictReader(f))
    last_out, ids = {}, {}
    for p in pats:
        sid = p["subject_id"]
        end = now - timedelta(days=float(p["end_days_ago"]))
        last_out[sid] = end
        admit = end + timedelta(hours=float(p["first_in_rel_hours"]))
        cur = conn.execute(
            "INSERT INTO patients(code,name,room,age,sex,ward,status,diagnosis,admitted_on,sedation,nurse_id,created_at,source)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'mimic_demo')",
            (f"M{sid}", f"MIMIC {sid}", "DEMO", int(p["age"]), p["sex"], p["ward"], "퇴원", p["diagnosis"],
             admit.astimezone(logic.KST).strftime("%Y-%m-%d"), int(p["sedation"]),
             nurses.get(p["ward"]), logic.to_iso(now)))
        ids[sid] = cur.lastrowid
    to_int = lambda v: None if v in ("", None) else int(float(v))  # noqa: E731
    rows = []
    for a in assess:
        sid = a["subject_id"]
        if sid not in ids:
            continue
        at = last_out[sid] + timedelta(hours=float(a["rel_hours"]))
        rows.append((ids[sid], None, "MIMIC 기록", logic.to_iso(at), int(a["final_rass"]),
                     to_int(a["f1"]), to_int(a["f2"]), to_int(a["f3"]), to_int(a["f4"]), a["cam_result"],
                     f"MIMIC-IV Demo v2.2 실제 기록 (ICU stay {a['stay_id']}) · 날짜는 시연용으로 재배치"))
    conn.executemany(
        "INSERT INTO assessments(patient_id,nurse_id,nurse_name,assessed_at,final_rass,f1,f2,f3,f4,cam_result,memo,"
        "ai_status,is_synthetic) VALUES (?,?,?,?,?,?,?,?,?,?,?,'NOT_RUN',0)", rows)
    audit(conn, None, "MIMIC_DEMO_IMPORT", None, {"patients": len(ids), "assessments": len(rows)})
    conn.commit()
    return len(ids)


def _create_accounts(conn):
    now = logic.to_iso(logic.utcnow())
    admin_pw = os.environ.get("CAM_ICU_ADMIN_PASSWORD") or "admin1234"
    nurse_pw = os.environ.get("CAM_ICU_NURSE_PASSWORD") or "1234"
    rows = [
        ("admin", admin_pw, "관리자", "admin", "A0001", None),
        ("nurse01", nurse_pw, "김간호", "nurse", "N2401", "ICU-A"),
        ("nurse02", nurse_pw, "이간호", "nurse", "N2402", "ICU-B"),
    ]
    for u, pw, name, role, emp, ward in rows:
        conn.execute(
            "INSERT INTO users(username,password_hash,name,role,employee_no,ward,created_at) VALUES (?,?,?,?,?,?,?)",
            (u, generate_password_hash(pw, method="pbkdf2:sha256"), name, role, emp, ward, now),
        )


# ---------------- 가상 데이터 ----------------

SURNAMES = list("김이박최정강조윤장임한오서신권황안송류전홍고문양손배백허유남심노하곽성차주우구민진나지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예봉경")
GIVEN = list("민서지윤하준도현수예진우성영은재경미숙철호희정혜원주연태상동기광석순자옥남훈규빈아유나라솔결찬율")

SYNTH_NARRATIVES = {
    4: "환자가 침대 난간을 발로 차며 간호사를 때리려 함.",
    3: "기관내관을 반복적으로 잡아당기며 소리를 지름.",
    2: "목적 없이 팔다리를 계속 움직이고 인공호흡기와 맞지 않음.",
    1: "불안한 표정으로 주위를 두리번거리나 격한 움직임은 없음.",
    0: "눈을 뜨고 차분하게 누워 질문에 고개를 끄덕임.",
    -1: "졸고 있으나 이름을 부르자 눈을 뜨고 10초 이상 눈을 맞춤.",
    -2: "이름을 부르면 잠깐 눈을 맞추다 곧 다시 눈을 감음.",
    -3: "이름을 부르면 눈을 뜨지만 눈을 맞추지 않음.",
    -4: "불러도 반응이 없고 어깨를 흔들자 눈을 뜸.",
    -5: "음성과 흉골 자극에 모두 반응 없음.",
}


def _proc_for_rass(r):
    observe = {4: "combative", 3: "very_agitated", 2: "agitated", 1: "restless", 0: "alert_calm"}
    if r in observe:
        return observe[r], None, None
    voice = {-1: "eye_contact_long", -2: "eye_contact_short", -3: "movement_no_contact"}
    if r in voice:
        return "not_alert", voice[r], None
    return "not_alert", "no_response", "movement" if r == -4 else "no_response"


# ── 평가 분포 기준 (MIMIC-IV Demo v2.2 icu, 환자 100명) ──
# RASS -4/-5 측정 비율 8.8% → 평가 불가 8.8%
# 평가 가능 91.2% × Demo CAM-ICU 양성률 32.1% → 양성 29.3%, 나머지 음성 61.9%
P_UNASSESSABLE = 0.088
P_POSITIVE = 0.293
# 결과별 RASS 조건부 가중치: 전체 RASS 분포가 Demo 실측(중앙값 0)과 일치하도록 역산
RASS_SCORES = [-3, -2, -1, 0, 1, 2, 3, 4]
RASS_W_POSITIVE = [14, 16, 26, 16, 20, 4, 3, 1]          # 양성: RASS ≠ 0 (F3) 비중이 큼
RASS_W_NEGATIVE = [310, 411, 1318, 3821, 294, 33, 22, 1]  # 음성: Demo 분포 − 양성 기여분


def _synthetic_assessment(rng):
    """MIMIC 기반 비율로 일관된 평가 1건 생성 (F1~F4 가 판정 공식과 항상 일치)."""
    u = rng.random()
    if u < P_UNASSESSABLE:
        rass = rng.choice([-4, -5])
        return rass, None, None, None
    if u < P_UNASSESSABLE + P_POSITIVE:
        target = "POSITIVE"
        rass = rng.choices(RASS_SCORES, RASS_W_POSITIVE)[0]
        f1, f2e = True, rng.randint(3, 8)
        f4e = rng.randint(2, 4) if rass == 0 else rng.choice([None, rng.randint(0, 4)])
    else:
        target = "NEGATIVE"
        rass = rng.choices(RASS_SCORES, RASS_W_NEGATIVE)[0]
        f1 = rng.random() < 0.35
        f2e = rng.randint(0, 2) if f1 else rng.randint(0, 5)
        f4e = rng.randint(0, 1) if (f1 and f2e > 2 and rass == 0) else rng.choice([None, rng.randint(0, 1)])
    res = logic.compute_cam_icu(rass, f1, f2e, f4e)
    assert res["result"] == target, (target, res)
    return rass, f1, f2e, f4e


def _name(rng):
    return rng.choice(SURNAMES) + rng.choice(GIVEN) + rng.choice(GIVEN)


def seed_synthetic(conn, n_patients=10000, n_assessments=10000, rng_seed=42,
                   active_per_ward=24, recent_discharged_per_nurse=4):
    rng = random.Random(rng_seed)
    now = logic.utcnow()
    nurses = {r["ward"]: r for r in conn.execute("SELECT * FROM users WHERE role='nurse'")}
    diag_names = [d for d, _ in DIAGNOSES]
    diag_w = [w for _, w in DIAGNOSES]
    created = logic.to_iso(now)

    patients = []  # (code,name,room,age,sex,ward,status,diag,admitted,sed,nurse_id,created)
    meta = []      # (active, admit_dt, discharge_dt)
    wards = list(WARDS)
    for i in range(n_patients):
        ward = wards[i % 2]
        idx_in_ward = i // 2
        active = idx_in_ward < active_per_ward
        recent_dc = (not active) and idx_in_ward < active_per_ward + recent_discharged_per_nurse
        if active:
            admit = now - timedelta(hours=rng.randint(12, 24 * 12))
            dc = None
            status = "입원"
            room = f"{ward[-1]}{101 + idx_in_ward // 4}-{idx_in_ward % 4 + 1}"
        else:
            admit = now - timedelta(days=rng.uniform(3, 182))
            stay = timedelta(days=rng.uniform(1, 14))
            dc = min(admit + stay, now - timedelta(hours=6))
            if recent_dc:
                dc = now - timedelta(hours=rng.randint(6, 48))
                admit = dc - stay
            status = rng.choices(["퇴원", "전동"], [85, 15])[0]
            room = f"{ward[-1]}{101 + rng.randint(0, 9)}-{rng.randint(1, 4)}"
        age = max(18, min(91, int(round(rng.gauss(64.4, 17.3)))))  # MIMIC-IV hosp: 평균 64.4, SD 17.3 (91세 상한)
        sex = "M" if rng.random() < 0.563 else "F"  # MIMIC-IV hosp: 남성 56.3%
        nurse_id = nurses[ward]["id"] if (active or recent_dc) else None
        patients.append((f"P{i + 1:06d}", _name(rng), room, age, sex, ward, status,
                         rng.choices(diag_names, diag_w)[0],
                         admit.astimezone(logic.KST).strftime("%Y-%m-%d"),
                         1 if rng.random() < 0.612 else 0, nurse_id, created))  # MIMIC-IV hosp: 진정제 처방 61.2%
        meta.append((active or recent_dc, admit, dc or now))
    conn.executemany(
        "INSERT INTO patients(code,name,room,age,sex,ward,status,diagnosis,admitted_on,sedation,nurse_id,created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", patients)
    ids = [r[0] for r in conn.execute("SELECT id FROM patients ORDER BY id")]

    rows = []

    def add(pid, ward, at, prev=None):
        # 같은 환자의 연속 평가는 70% 확률로 직전 상태 유지 → 인계 플래그가 현실적인 빈도로 나타남
        if prev is not None and rng.random() < 0.7:
            rass, f1, f2e, f4e = prev
        else:
            rass, f1, f2e, f4e = _synthetic_assessment(rng)
        res = logic.compute_cam_icu(rass, f1, f2e, f4e)
        o, v, p = _proc_for_rass(rass)
        nurse = nurses[ward]
        rows.append((pid, nurse["id"], nurse["name"], logic.to_iso(at), o, v, p, rass,
                     SYNTH_NARRATIVES[rass], "NOT_RUN", rass,
                     None if res["f1"] is None else int(res["f1"]), f2e,
                     None if res["f2"] is None else int(res["f2"]),
                     None if res["f3"] is None else int(res["f3"]), f4e,
                     None if res["f4"] is None else int(res["f4"]), res["result"],
                     None, 1))
        return rass, f1, f2e, f4e

    # 담당(현재·최근 퇴원) 환자: 입원 기간 동안 4~10시간 간격 반복 평가 → 추이 그래프 의미 있음
    for pid, (assigned, admit, end), prow in zip(ids, meta, patients):
        if not assigned:
            continue
        if prow[6] == "입원" and (now - admit).total_seconds() < 6 * 3600 + 86400 and rng.random() < 0.5:
            continue  # 최근 입원 환자 일부는 미평가 상태로 둠 (첫 평가 필요 시연용)
        t = admit + timedelta(hours=rng.uniform(0.5, 3))
        stop = end - timedelta(hours=rng.uniform(0, 9)) if prow[6] == "입원" else end
        prev = None
        while t < stop and len(rows) < n_assessments:
            prev = add(pid, prow[5], t, prev)
            t += timedelta(hours=rng.uniform(4, 10))
    # 나머지 평가는 과거 환자에게 분산 (일부 환자는 여러 번 → Top10 의미 있음)
    pool = [(pid, m, p) for pid, m, p in zip(ids, meta, patients) if not m[0]]
    while len(rows) < n_assessments and pool:
        pid, (_a, admit, dc), prow = rng.choice(pool)
        at = admit + (dc - admit) * rng.random()
        add(pid, prow[5], at)
    conn.executemany(
        "INSERT INTO assessments(patient_id,nurse_id,nurse_name,assessed_at,proc_observe,proc_voice,proc_physical,"
        "procedure_rass,narrative,ai_status,final_rass,f1,f2_errors,f2,f3,f4_errors,f4,cam_result,memo,is_synthetic)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
