"""MIMIC-IV icu 모듈에서 RASS · CAM-ICU · ICU 진정제 분포 추출.

로컬에 icu 모듈(chartevents 포함)이 있을 때 쓰는 파이썬 버전. 보통은 BigQuery 용 bigquery_icu_assessments.sql 을 쓴다.

사용법:
    pip install pandas
    python extract_icu_assessments.py "…/mimic-iv-clinical-database-demo-2.2"
        (그 안에 icu/ 폴더가 있어야 함. icu 폴더 자체를 넘겨도 됨)

결과:
    - 화면 요약 + 항목 탐색 결과 (어떤 itemid 를 RASS/CAM-ICU 로 썼는지)
    - 같은 폴더에 mimic_icu_params.json (집계값만)

설계:
    - itemid 를 하드코딩하지 않고 d_items 의 label 로 찾는다 → 버전이 달라도 동작, 사용한 항목을 출력해 검증 가능
    - CAM-ICU 는 같은 stay·같은 시각에 기록된 F1~F4 로 판정 (POSITIVE = F1 AND F2 AND (F3 OR F4))
      '평가 불가' 계열 값이 있으면 UNASSESSABLE
    - 양성률은 평가 1건 단위와 ICU 체류(환자) 단위를 모두 계산 (문헌 유병률은 보통 환자 단위)
"""
from __future__ import annotations

import json
import os
import re
import sys

import pandas as pd

RASS_LABEL = re.compile(r"Richmond|\bRASS\b", re.I)
CAM_LABEL = re.compile(r"CAM-?ICU", re.I)
# CAM-ICU 특징 판별 (label 기준)
FEATURE_RULES = [
    ("F1", re.compile(r"MS Change|Mental Status|Acute|Fluctuat", re.I)),
    ("F2", re.compile(r"Inattention|Attention", re.I)),
    ("F4", re.compile(r"Disorganized|Thinking", re.I)),
    ("F3", re.compile(r"LOC|Level of Consciousness|Altered", re.I)),
]
SEDATIVE_LABEL = re.compile(r"Propofol|Midazolam|Dexmedetomidine|Lorazepam|Ketamine", re.I)

UNABLE = re.compile(r"unable|UTA|not assess|cannot|can't|dementia|language barrier", re.I)
YES = re.compile(r"^\s*(yes|y|positive|pos|present|true|1)\b", re.I)
NO = re.compile(r"^\s*(no|n|negative|neg|absent|false|0)\b", re.I)


def find(folder, name):
    for ext in (".csv.gz", ".csv"):
        p = os.path.join(folder, name + ext)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(f"{name}.csv(.gz) 가 {folder} 에 없습니다. 압축을 풀었는지 확인하세요.")


def icu_dir(root):
    return os.path.join(root, "icu") if os.path.isdir(os.path.join(root, "icu")) else root


def parse_rass(row):
    if pd.notna(row["valuenum"]):
        return row["valuenum"]
    m = re.match(r"\s*([+-]?\d)", str(row["value"]))
    return float(m.group(1)) if m else None


def to_flag(v):
    s = str(v)
    if UNABLE.search(s):
        return "UTA"
    if YES.search(s):
        return True
    if NO.search(s):
        return False
    return None


def feature_of(label):
    for f, pat in FEATURE_RULES:
        if pat.search(label):
            return f
    return None


def main(root):
    d = icu_dir(root)
    items = pd.read_csv(find(d, "d_items"), usecols=["itemid", "label", "linksto"])
    stays = pd.read_csv(find(d, "icustays"), usecols=["subject_id", "stay_id", "intime", "outtime", "los"])

    rass_items = items[items["label"].str.contains(RASS_LABEL, na=False) & ~items["label"].str.contains(CAM_LABEL, na=False)
                       & ~items["label"].str.contains(r"^\s*Goal", case=False, na=False)  # 목표 RASS 는 측정값 아님
                       & (items["linksto"] == "chartevents")]  # "CAM-ICU RASS LOC" 같은 CAM 항목은 제외
    cam_items = items[items["label"].str.contains(CAM_LABEL, na=False) & (items["linksto"] == "chartevents")].copy()
    cam_items["feature"] = cam_items["label"].map(feature_of)
    want = set(rass_items["itemid"]) | set(cam_items["itemid"])

    print("── 사용한 RASS 항목 ──")
    print(rass_items.to_string(index=False) if len(rass_items) else "  (없음)")
    print("\n── 사용한 CAM-ICU 항목 (feature = 판정에 쓰인 특징) ──")
    print(cam_items.to_string(index=False) if len(cam_items) else "  (없음)")

    ce = []
    for ch in pd.read_csv(find(d, "chartevents"), usecols=["subject_id", "stay_id", "charttime", "itemid", "value", "valuenum"],
                          chunksize=2_000_000):
        ce.append(ch[ch["itemid"].isin(want)])
    ce = pd.concat(ce) if ce else pd.DataFrame()
    ce["charttime"] = pd.to_datetime(ce["charttime"], errors="coerce")

    # ── RASS ──
    r = ce[ce["itemid"].isin(rass_items["itemid"])].copy()
    r["rass"] = r.apply(parse_rass, axis=1)
    r = r.dropna(subset=["rass"])
    r = r[r["rass"].between(-5, 4)]
    r["rass"] = r["rass"].astype(int)
    dist = r["rass"].value_counts().reindex(range(-5, 5), fill_value=0)
    r = r.sort_values(["stay_id", "charttime"])
    gap_h = r.groupby("stay_id")["charttime"].diff().dt.total_seconds().div(3600).dropna()

    # ── CAM-ICU ──
    c = ce[ce["itemid"].isin(cam_items["itemid"])].merge(cam_items[["itemid", "label", "feature"]], on="itemid")
    print("\n── CAM-ICU 항목별 실제 값 (상위) ── 판정 규칙 검증용")
    for lab, g in c.groupby("label"):
        print(f"  {lab}: {({k: int(v) for k, v in g['value'].astype(str).value_counts().head(6).items()})}")
    c["flag"] = c["value"].map(to_flag)
    results = []
    for (stay, t), g in c.groupby(["stay_id", "charttime"]):
        fl = {}
        for _, row in g.iterrows():
            if row["feature"]:
                fl[row["feature"]] = row["flag"]
        if not fl:
            continue
        f1, f2, f3, f4 = (fl.get(k) for k in ("F1", "F2", "F3", "F4"))
        # 실제 CAM-ICU 차팅은 단계식: F1=No 또는 F2=No 이면 거기서 '섬망 아님'으로 종료하고 이후 항목을 기록하지 않음
        if f1 == "UTA" or f2 == "UTA":
            res = "UNASSESSABLE"
        elif f1 is False or f2 is False:
            res = "NEGATIVE"
        elif f1 is True and f2 is True:
            if f3 is True or f4 is True:
                res = "POSITIVE"
            elif f3 is False and f4 is False:
                res = "NEGATIVE"
            elif f3 is False and f4 == "UTA":
                res = "UNASSESSABLE"
            else:
                continue  # F3/F4 정보 부족 → 판정 불가, 제외
        else:
            continue  # F1 또는 F2 미기록 → 제외
        results.append((stay, t, res))
    cam = pd.DataFrame(results, columns=["stay_id", "charttime", "result"])
    cc = cam["result"].value_counts()
    n_cam = len(cam)
    assessable = cc.get("POSITIVE", 0) + cc.get("NEGATIVE", 0)
    stay_any_pos = cam.groupby("stay_id")["result"].apply(lambda s: (s == "POSITIVE").any())
    cam = cam.sort_values(["stay_id", "charttime"])
    cam_gap = cam.groupby("stay_id")["charttime"].diff().dt.total_seconds().div(3600).dropna()

    # ── ICU 진정제 (inputevents) ──
    sed_rate, sed_by = None, {}
    try:
        sed_items = items[items["label"].str.contains(SEDATIVE_LABEL, na=False) & (items["linksto"] == "inputevents")]
        ie = []
        for ch in pd.read_csv(find(d, "inputevents"), usecols=["stay_id", "itemid"], chunksize=2_000_000):
            ie.append(ch[ch["itemid"].isin(sed_items["itemid"])])
        ie = pd.concat(ie).merge(sed_items[["itemid", "label"]], on="itemid")
        sed_rate = ie["stay_id"].nunique() / stays["stay_id"].nunique()
        for lab in ["Propofol", "Midazolam", "Dexmedetomidine", "Lorazepam", "Ketamine"]:
            sed_by[lab] = round(ie.loc[ie["label"].str.contains(lab, case=False), "stay_id"].nunique() / stays["stay_id"].nunique(), 3)
    except FileNotFoundError:
        pass

    def rate(a, b):
        return round(a / b, 3) if b else None

    res = {
        "source": os.path.abspath(root),
        "icu_patients": int(stays["subject_id"].nunique()),
        "icu_stays": int(stays["stay_id"].nunique()),
        "icu_los_days_median": round(float(stays["los"].median()), 2),
        "rass": {
            "measurements": int(len(r)),
            "stays_with_rass": int(r["stay_id"].nunique()),
            "median": float(r["rass"].median()) if len(r) else None,
            "distribution": {str(k): int(v) for k, v in dist.items()},
            "distribution_pct": {str(k): rate(int(v), int(dist.sum())) for k, v in dist.items()},
            "interval_hours_median": round(float(gap_h.median()), 2) if len(gap_h) else None,
        },
        "cam_icu": {
            "assessments": int(n_cam),
            "stays_with_cam": int(cam["stay_id"].nunique()) if n_cam else 0,
            "positive": int(cc.get("POSITIVE", 0)),
            "negative": int(cc.get("NEGATIVE", 0)),
            "unassessable": int(cc.get("UNASSESSABLE", 0)),
            "pct_of_all": {k: rate(int(cc.get(k, 0)), n_cam) for k in ["POSITIVE", "NEGATIVE", "UNASSESSABLE"]},
            "positive_rate_assessable": rate(int(cc.get("POSITIVE", 0)), int(assessable)),
            "stay_level_ever_positive": rate(int(stay_any_pos.sum()), int(len(stay_any_pos))),
            "interval_hours_median": round(float(cam_gap.median()), 2) if len(cam_gap) else None,
        },
        "icu_sedative_rate": None if sed_rate is None else round(sed_rate, 3),
        "icu_sedative_by_drug": sed_by,
        "items_used": {
            "rass": rass_items[["itemid", "label"]].to_dict("records"),
            "cam_icu": cam_items[["itemid", "label", "feature"]].to_dict("records"),
        },
    }
    out = os.path.join(root, "mimic_icu_params.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2, default=str)

    R, C = res["rass"], res["cam_icu"]
    print("\n" + "=" * 62)
    print(f" ICU 환자 {res['icu_patients']}명 / 체류 {res['icu_stays']}건 / 재원 중앙 {res['icu_los_days_median']}일")
    print("=" * 62)
    print(f" RASS  측정 {R['measurements']:,}건 (체류 {R['stays_with_rass']}건) · 중앙값 {R['median']} · 측정 간격 중앙 {R['interval_hours_median']}시간")
    print("   분포: " + "  ".join(f"{k}:{v:.0%}" for k, v in R["distribution_pct"].items() if v is not None))
    print(f" CAM-ICU 평가 {C['assessments']:,}건 (체류 {C['stays_with_cam']}건) · 평가 간격 중앙 {C['interval_hours_median']}시간")
    p = C["pct_of_all"]
    if C["assessments"]:
        print(f"   평가 1건 단위: 양성 {p['POSITIVE']:.1%} / 음성 {p['NEGATIVE']:.1%} / 평가 불가 {p['UNASSESSABLE']:.1%}")
        print(f"   양성률(평가 불가 제외) {C['positive_rate_assessable']:.1%} · 체류 단위 한 번이라도 양성 {C['stay_level_ever_positive']:.1%}")
    if res["icu_sedative_rate"] is not None:
        print(f" ICU 진정제 투여 체류 {res['icu_sedative_rate']:.1%}  " + ", ".join(f"{k} {v:.0%}" for k, v in sed_by.items()))
    print(f"\n 저장: {out}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('사용법: python extract_icu_assessments.py "MIMIC 폴더(안에 icu 폴더)"')
        sys.exit(1)
    main(sys.argv[1])
