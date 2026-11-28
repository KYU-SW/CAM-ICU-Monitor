"""MIMIC-IV hosp 모듈에서 ICU 환자 특성값 추출.

사용법 (MIMIC 파일이 있는 PC 에서 실행):
    pip install pandas
    python extract_mimic_params.py "C:/Users/.../MIMIC-4/MIMIC-4"

결과:
    - 화면에 요약 출력
    - 같은 폴더에 mimic_params.json 저장 (집계값만 들어 있음, 환자 단위 기록 없음)

추출 항목 (ICU 입원 = transfers.careunit 이 ICU 병동인 입원):
    ICU 입원 수, 환자 수, 평균·중앙 연령, 남성 비율, ICU 재원 기간,
    패혈증 진단 비율, 주요 진단 Top 10, 진정제 처방 비율,
    섬망 ICD 코드 비율(참고용 — CAM-ICU 양성률과 다른 지표)

주의:
    - CSV 를 Excel 로 열어 저장하지 마세요 (약 104만 행에서 잘림).
    - 이 스크립트의 입력이나 결과 원자료를 외부 AI 서비스에 보내지 마세요 (PhysioNet DUA).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

import pandas as pd

# ICU 병동명 판별 (Intermediate / Stepdown 은 ICU 아님)
ICU_PAT = re.compile(r"Intensive Care|\bICU\b|SICU|MICU|CVICU|CCU|Coronary Care", re.I)
NON_ICU_PAT = re.compile(r"Intermediate|Stepdown|Step-down", re.I)

# 패혈증: ICD-10 A40*, A41*, R65.2* / ICD-9 038*, 995.91, 995.92, 785.52
SEPSIS_10 = ("A40", "A41", "R652")
SEPSIS_9 = ("038", "99591", "99592", "78552")
# 섬망 (참고용): ICD-10 F05* / ICD-9 293.0, 293.1
DELIRIUM_10 = ("F05",)
DELIRIUM_9 = ("2930", "2931")

SEDATIVES = {
    "propofol": "프로포폴",
    "midazolam": "미다졸람",
    "dexmedetomidine": "덱스메데토미딘",
    "lorazepam": "로라제팜",
    "ketamine": "케타민",
}
SED_PAT = re.compile("|".join(SEDATIVES), re.I)


def find(folder, name):
    for ext in (".csv.gz", ".csv"):
        p = os.path.join(folder, name + ext)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(f"{name}.csv 또는 {name}.csv.gz 를 {folder} 에서 찾지 못했습니다.")


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def startswith_any(codes: pd.Series, prefixes) -> pd.Series:
    return codes.str.startswith(tuple(prefixes))


def main(folder):
    t0 = time.time()

    # 1) ICU 입원 찾기 (transfers)
    log("transfers 읽는 중…")
    tr = pd.read_csv(find(folder, "transfers"),
                     usecols=["subject_id", "hadm_id", "careunit", "intime", "outtime"])
    for c in ("intime", "outtime"):
        tr[c] = pd.to_datetime(tr[c], errors="coerce")
    cu = tr["careunit"].fillna("")
    icu = tr[cu.str.contains(ICU_PAT) & ~cu.str.contains(NON_ICU_PAT)].dropna(subset=["hadm_id"]).copy()
    icu["hadm_id"] = icu["hadm_id"].astype("int64")
    icu["hours"] = (icu["outtime"] - icu["intime"]).dt.total_seconds() / 3600
    icu_hadm = set(icu["hadm_id"])
    units = icu["careunit"].value_counts()
    los_days = icu.groupby("hadm_id")["hours"].sum() / 24
    first_icu = icu.groupby("hadm_id").agg(subject_id=("subject_id", "first"), intime=("intime", "min"))
    log(f"ICU 입원 {len(icu_hadm):,}건")

    # 2) 나이·성별 (patients) — 나이 = anchor_age + (ICU 입실 연도 - anchor_year)
    log("patients 읽는 중…")
    pt = pd.read_csv(find(folder, "patients"), usecols=["subject_id", "gender", "anchor_age", "anchor_year"])
    fi = first_icu.reset_index().merge(pt, on="subject_id", how="left")
    fi["age"] = (fi["anchor_age"] + (fi["intime"].dt.year - fi["anchor_year"])).clip(upper=91)
    adults = fi[fi["age"] >= 18]
    by_subject = adults.sort_values("intime").drop_duplicates("subject_id")

    # 3) 진단 (diagnoses_icd)
    log("diagnoses_icd 읽는 중…")
    dx = pd.read_csv(find(folder, "diagnoses_icd"),
                     usecols=["hadm_id", "seq_num", "icd_code", "icd_version"],
                     dtype={"icd_code": str})
    dx = dx[dx["hadm_id"].isin(set(adults["hadm_id"]))]
    code = dx["icd_code"].str.replace(".", "", regex=False).str.strip()
    v10 = dx["icd_version"] == 10
    is_sepsis = (v10 & startswith_any(code, SEPSIS_10)) | (~v10 & startswith_any(code, SEPSIS_9))
    is_delir = (v10 & startswith_any(code, DELIRIUM_10)) | (~v10 & startswith_any(code, DELIRIUM_9))
    n_adm = adults["hadm_id"].nunique()
    sepsis_rate = dx.loc[is_sepsis, "hadm_id"].nunique() / n_adm
    delir_rate = dx.loc[is_delir, "hadm_id"].nunique() / n_adm

    titles = pd.read_csv(find(folder, "d_icd_diagnoses"), dtype={"icd_code": str})
    primary = dx[dx["seq_num"] == 1].merge(titles, on=["icd_code", "icd_version"], how="left")
    top_dx = primary["long_title"].value_counts().head(10)

    # 4) 진정제 (prescriptions, 대용량 → 청크 단위)
    log("prescriptions 읽는 중… (용량이 커서 몇 분 걸릴 수 있음)")
    adult_hadm = set(adults["hadm_id"])
    sed_any, sed_by = set(), {k: set() for k in SEDATIVES}
    for i, ch in enumerate(pd.read_csv(find(folder, "prescriptions"), usecols=["hadm_id", "drug"],
                                       chunksize=2_000_000, dtype={"drug": str})):
        ch = ch.dropna(subset=["hadm_id"])
        ch = ch[ch["hadm_id"].astype("int64").isin(adult_hadm)]
        ch = ch[ch["drug"].fillna("").str.contains(SED_PAT)]
        for k in SEDATIVES:
            ids = set(ch.loc[ch["drug"].str.contains(k, case=False), "hadm_id"].astype("int64"))
            sed_by[k] |= ids
            sed_any |= ids
        log(f"  청크 {i + 1} 처리")
    sed_rate = len(sed_any) / n_adm

    # 5) 결과
    res = {
        "source": "MIMIC-IV hosp module (transfers, patients, diagnoses_icd, d_icd_diagnoses, prescriptions)",
        "cohort": "ICU 병동 입실 이력이 있는 성인(18세 이상) 입원",
        "icu_admissions": int(n_adm),
        "icu_patients": int(by_subject["subject_id"].nunique()),
        "age_mean": round(float(by_subject["age"].mean()), 1),
        "age_median": float(by_subject["age"].median()),
        "age_sd": round(float(by_subject["age"].std()), 1),
        "male_ratio": round(float((by_subject["gender"] == "M").mean()), 3),
        "icu_los_days_median": round(float(los_days[los_days.index.isin(adult_hadm)].median()), 2),
        "sepsis_rate": round(float(sepsis_rate), 3),
        "sedative_rate": round(float(sed_rate), 3),
        "sedative_by_drug": {SEDATIVES[k]: round(len(v) / n_adm, 3) for k, v in sed_by.items()},
        "delirium_icd_rate_reference_only": round(float(delir_rate), 3),
        "top_primary_diagnoses": {str(k): int(v) for k, v in top_dx.items()},
        "icu_units": {str(k): int(v) for k, v in units.items()},
        "notes": [
            "나이는 anchor_age 기준이며 91세 이상은 91로 기록됨(MIMIC 비식별화)",
            "진정제는 입원 중 처방 기록 기준(ICU 체류 중 투여만으로 한정하지 않음)",
            "섬망 ICD 코드 비율은 퇴원 진단 기준으로 CAM-ICU 양성률과 다른 지표임",
        ],
    }
    out = os.path.join(folder, "mimic_params.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)

    print("\n" + "=" * 60)
    print(f" MIMIC-IV ICU 성인 입원 {res['icu_admissions']:,}건 / 환자 {res['icu_patients']:,}명")
    print("=" * 60)
    print(f" 연령        평균 {res['age_mean']}세 (중앙 {res['age_median']}, SD {res['age_sd']})")
    print(f" 남성 비율    {res['male_ratio']:.1%}")
    print(f" ICU 재원     중앙 {res['icu_los_days_median']}일")
    print(f" 패혈증 진단  {res['sepsis_rate']:.1%}")
    print(f" 진정제 처방  {res['sedative_rate']:.1%}  " +
          ", ".join(f"{k} {v:.0%}" for k, v in res["sedative_by_drug"].items()))
    print(f" 섬망 ICD 코드 {res['delirium_icd_rate_reference_only']:.1%}  ← 참고용, CAM-ICU 양성률 아님")
    print("\n 주진단 Top 10:")
    for k, v in res["top_primary_diagnoses"].items():
        print(f"   {v:6,}  {k}")
    print(f"\n 저장: {out}  ({time.time() - t0:.0f}초)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('사용법: python extract_mimic_params.py "MIMIC 파일 폴더 경로"')
        sys.exit(1)
    main(sys.argv[1])
