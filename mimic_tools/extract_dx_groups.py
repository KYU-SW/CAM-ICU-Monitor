"""MIMIC-IV hosp: ICU 성인 입원의 주진단(seq_num=1)을 질환군으로 묶어 분포 산출.

사용법 (Full MIMIC 이 있는 PC 에서):
    python extract_dx_groups.py "C:/…/MIMIC-4/MIMIC-4"

결과: 화면 요약 + 같은 폴더에 mimic_dx_groups.json (집계값만)

분류 규칙: ICD-9 / ICD-10 코드 앞자리 기준, 위에서부터 먼저 걸리는 군으로 분류.
"""
from __future__ import annotations

import json
import os
import re
import sys

import pandas as pd

ICU_PAT = re.compile(r"Intensive Care|\bICU\b|SICU|MICU|CVICU|CCU|Coronary Care", re.I)
NON_ICU_PAT = re.compile(r"Intermediate|Stepdown|Step-down", re.I)


def r9(a, b):
    """ICD-9 3자리 범위 a~b"""
    return tuple(f"{i:03d}" for i in range(a, b + 1))


def r10(letter, a, b):
    return tuple(f"{letter}{i:02d}" for i in range(a, b + 1))


# (군 이름, ICD-10 접두어, ICD-9 접두어)
GROUPS = [
    ("패혈증", ("A40", "A41", "R652"), ("038", "99591", "99592", "78552")),
    ("관상동맥질환·심근경색", r10("I", 20, 25), r9(410, 414)),
    ("심부전", ("I50", "I110", "I130", "I132"), ("428", "40201", "40211", "40291", "40401", "40403", "40411", "40413", "40491", "40493")),
    ("판막질환", r10("I", 5, 8) + r10("I", 34, 37), r9(394, 397) + ("424",)),
    ("부정맥", r10("I", 47, 49), ("427",)),
    ("뇌졸중·두개내출혈", r10("I", 60, 64), r9(430, 434) + ("436",)),
    ("호흡부전", ("J96", "J80"), ("51881", "51882", "51884", "7991")),
    ("폐렴", r10("J", 12, 18) + ("J69",), r9(480, 486) + ("507",)),
    ("외상", tuple(f"S{i:02d}" for i in range(100)) + r10("T", 0, 14), r9(800, 959)),
    ("위장관 출혈", ("K920", "K921", "K922", "K250", "K254", "K260", "K264", "K270", "K274", "K280", "K284", "I8501", "I8511"),
     ("578", "5310", "5314", "5320", "5324", "5330", "5334", "5340", "5344", "4560", "45620")),
    ("급성 신손상", ("N17",), ("584",)),
    ("종양", tuple(f"C{i:02d}" for i in range(100)) + r10("D", 0, 49), r9(140, 239)),
]


def find(folder, name):
    for ext in (".csv.gz", ".csv"):
        p = os.path.join(folder, name + ext)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(f"{name}.csv(.gz) 가 {folder} 에 없습니다.")


def classify(code, ver):
    for name, p10, p9 in GROUPS:
        if code.startswith(p10 if ver == 10 else p9):
            return name
    return "기타"


def main(folder):
    tr = pd.read_csv(find(folder, "transfers"), usecols=["subject_id", "hadm_id", "careunit", "intime"])
    cu = tr["careunit"].fillna("")
    icu = tr[cu.str.contains(ICU_PAT) & ~cu.str.contains(NON_ICU_PAT)].dropna(subset=["hadm_id"]).copy()
    icu["hadm_id"] = icu["hadm_id"].astype("int64")
    icu["intime"] = pd.to_datetime(icu["intime"], errors="coerce")
    first = icu.groupby("hadm_id").agg(subject_id=("subject_id", "first"), intime=("intime", "min")).reset_index()
    pt = pd.read_csv(find(folder, "patients"), usecols=["subject_id", "anchor_age", "anchor_year"])
    first = first.merge(pt, on="subject_id", how="left")
    first["age"] = first["anchor_age"] + (first["intime"].dt.year - first["anchor_year"])
    adult = set(first.loc[first["age"] >= 18, "hadm_id"])

    dx = pd.read_csv(find(folder, "diagnoses_icd"), usecols=["hadm_id", "seq_num", "icd_code", "icd_version"],
                     dtype={"icd_code": str})
    dx = dx[(dx["seq_num"] == 1) & dx["hadm_id"].isin(adult)].copy()
    dx["code"] = dx["icd_code"].str.replace(".", "", regex=False).str.strip().str.upper()
    dx["group"] = [classify(c, v) for c, v in zip(dx["code"], dx["icd_version"])]

    n = len(dx)
    counts = dx["group"].value_counts()
    order = [g for g, _, _ in GROUPS] + ["기타"]
    res = {
        "source": "MIMIC-IV hosp diagnoses_icd (seq_num=1), ICU 성인 입원",
        "n_admissions_with_primary_dx": int(n),
        "groups_pct": {g: round(100 * counts.get(g, 0) / n, 1) for g in order},
        "groups_n": {g: int(counts.get(g, 0)) for g in order},
        "top_other_codes": {f"{v}:{c}": int(k) for (c, v), k in
                            dx[dx["group"] == "기타"].groupby(["code", "icd_version"]).size().nlargest(15).items()},
    }
    out = os.path.join(folder, "mimic_dx_groups.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)

    print("=" * 50)
    print(f" ICU 성인 입원 주진단 {n:,}건 질환군 분포")
    print("=" * 50)
    for g in order:
        print(f" {g:14s} {res['groups_pct'][g]:5.1f}%  ({res['groups_n'][g]:,})")
    print("\n '기타' 상위 코드 (버전:코드 건수):")
    for k, v in res["top_other_codes"].items():
        print(f"   {k}  {v:,}")
    print(f"\n 저장: {out}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('사용법: python extract_dx_groups.py "MIMIC 폴더"')
        sys.exit(1)
    main(sys.argv[1])
