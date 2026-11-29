"""BigQuery 추출 결과(CSV) → 앱 가져오기용 MIMIC 파일 생성 (본인 PC 에서만 실행).

⚠️ 입력과 출력 모두 MIMIC-IV 환자 단위 자격 증명 데이터다.
   승인받은 본인 PC 안에서만 두고, GitHub·공개 서버·팀원·외부 AI 로 보내지 말 것.
   출력 폴더를 이 저장소(ICU_CAM_v3) 안에 만들지 말 것.

사용법:
    python build_full_import.py "<BigQuery CSV 폴더>" "<출력 폴더>"
    예) python build_full_import.py "C:\\MIMIC_v3.1\\bq_export" "C:\\MIMIC_v3.1\\app_import"

입력 폴더: bigquery_full_export.sql 의 [A] 결과 1개 + [B] 결과 4개 (파일 이름은 상관없음, 헤더로 구분)
출력 폴더: mimic_patients.csv, mimic_assessments.csv, mimic_summary.json
          → 앱 실행 시 CAM_ICU_MIMIC_DIR 로 이 폴더를 지정 (run_local_full.bat 참고)
"""
from __future__ import annotations

import csv
import glob
import json
import os
import random
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_dx_groups import classify  # noqa: E402  (ICD 질환군 규칙 공용)

P_COLS = {"subject_id", "age", "sex", "icd_code", "icd_version", "sedation", "first_in_rel_hours"}
A_COLS = {"subject_id", "stay_id", "rel_hours", "final_rass", "f1", "f2", "f3", "f4", "cam_result"}


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main(src, out):
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.abspath(out).startswith(repo + os.sep):
        sys.exit("❌ 출력 폴더를 저장소(ICU_CAM_v3) 밖으로 지정하세요. (MIMIC 데이터가 GitHub 에 올라가는 것을 막기 위함)")
    os.makedirs(out, exist_ok=True)

    pats, assess, used = None, [], []
    for path in sorted(glob.glob(os.path.join(src, "*.csv"))):
        with open(path, encoding="utf-8-sig", newline="") as f:
            header = set(next(csv.reader(f), []))
        if P_COLS <= header:
            pats = read_csv(path)
            used.append(("환자", os.path.basename(path), len(pats)))
        elif A_COLS <= header:
            rows = read_csv(path)
            assess.extend(rows)
            used.append(("평가", os.path.basename(path), len(rows)))
    for kind, name, n in used:
        print(f"  [{kind}] {name}: {n:,}행")
    if pats is None or not assess:
        sys.exit("❌ [A] 환자 CSV 와 [B] 평가 CSV 가 모두 있어야 합니다.")
    n_parts = sum(1 for k, _, _ in used if k == "평가")
    if n_parts != 4:
        print(f"⚠️ 평가 CSV 가 {n_parts}개입니다. part 0~3 을 모두 저장했는지 확인하세요.")

    # 평가: 중복 제거 (같은 파트를 두 번 저장한 경우 대비)
    seen, a_rows, n_no_time = set(), [], 0
    for a in assess:
        if not (a.get("rel_hours") or "").strip():
            n_no_time += 1  # ICU 퇴실 시각 결측 → 앱에서 날짜를 배치할 수 없어 제외
            continue
        key = (a["stay_id"], a["rel_hours"])
        if key in seen:
            continue
        seen.add(key)
        a_rows.append(a)
    per_subject = Counter(a["subject_id"] for a in a_rows)

    rng = random.Random(2026)
    p_rows = []
    for p in sorted(pats, key=lambda r: int(r["subject_id"])):
        sid = int(p["subject_id"])
        code = (p["icd_code"] or "").replace(".", "").strip().upper()
        ver = int(float(p["icd_version"])) if p["icd_version"] else 0
        p_rows.append({
            "subject_id": sid,
            "age": int(float(p["age"])),
            "sex": p["sex"],
            "diagnosis": classify(code, ver) if code else "기타",
            "sedation": int(float(p["sedation"])),
            "ward": "ICU-A" if sid % 2 == 0 else "ICU-B",
            "first_in_rel_hours": p["first_in_rel_hours"] or "",
            # 앱 '현재' 기준으로 마지막 퇴실을 며칠 전에 둘지 (환자마다 다르게, 재현 가능)
            "end_days_ago": round(rng.uniform(2, 170), 2),
            "n_assessments": per_subject.get(p["subject_id"], 0),
        })

    with open(os.path.join(out, "mimic_patients.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(p_rows[0].keys()))
        w.writeheader()
        w.writerows(p_rows)
    cols = ["subject_id", "stay_id", "rel_hours", "final_rass", "f1", "f2", "f3", "f4", "cam_result"]
    with open(os.path.join(out, "mimic_assessments.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(a_rows)

    res = Counter(a["cam_result"] for a in a_rows)
    summary = {
        "source": "MIMIC-IV v3.1 (PhysioNet credentialed) — 본인 PC 전용",
        "patients": len(p_rows),
        "patients_with_assessments": sum(1 for p in p_rows if p["n_assessments"] > 0),
        "assessments": len(a_rows),
        "skipped_missing_icu_outtime": n_no_time,
        "cam_result_pct": {k: round(100 * v / len(a_rows), 1) for k, v in res.items()},
        "diagnosis_pct": {k: round(100 * v / len(p_rows), 1) for k, v in Counter(p["diagnosis"] for p in p_rows).most_common()},
    }
    with open(os.path.join(out, "mimic_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\n저장: {out}")
    print("다음: run_local_full.bat 에서 MIMIC_DIR 을 이 폴더로 지정하고 실행")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print('사용법: python build_full_import.py "<BigQuery CSV 폴더>" "<출력 폴더>"')
        sys.exit(1)
    main(sys.argv[1], sys.argv[2])
