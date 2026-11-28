"""MIMIC-IV Clinical Database Demo v2.2 → 앱 가져오기용 CSV 생성.

MIMIC-IV Demo 는 ODbL 공개 데이터이므로 변환 결과를 앱에 포함할 수 있다.
(Full MIMIC-IV 에는 절대 사용하지 말 것 — 사용 계약상 앱·공개 링크·외부 AI 로 내보낼 수 없음)

사용법:
    python build_demo_import.py "<demo 폴더(hosp, icu 포함)>" "<출력 폴더>"

출력:
    demo_patients.csv     환자 1명 = 1행 (ICU 입실 이력이 있는 Demo 환자)
    demo_assessments.csv  CAM-ICU 평가 시점마다 1행 (가장 가까운 RASS 와 짝지음)
    demo_summary.json     변환 요약

시간 처리:
    Demo 날짜는 PhysioNet 이 무작위로 이동한 값(2100년대)이다. 앱에서 최근 기록처럼 보이도록
    환자별 마지막 ICU 퇴실 시각 기준의 상대 시간(시간 단위, 음수)만 저장하고,
    앱이 가져올 때 '현재'를 기준으로 다시 배치한다. 환자 내부의 시간 간격은 원자료 그대로다.

판정 처리:
    - 각 평가 시점의 F1/F2/F4 는 Demo 차팅 값(예/아니오/평가불가)을 사용
    - 최종 RASS 는 같은 ICU 체류에서 ±2시간 안의 가장 가까운 RASS 측정값
    - 앱 규칙과 같게 F3 = (RASS ≠ 0), RASS -4/-5 → UNASSESSABLE 로 판정
    - 차팅된 LOC 항목으로 판정한 결과와의 일치율을 요약에 기록
"""
from __future__ import annotations

import json
import os
import random
import re
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_dx_groups import classify  # noqa: E402

RASS_LABEL = re.compile(r"Richmond|\bRASS\b", re.I)
CAM_LABEL = re.compile(r"CAM-?ICU", re.I)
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
MAX_GAP_H = 2.0


def rd(folder, mod, name):
    for ext in (".csv.gz", ".csv"):
        p = os.path.join(folder, mod, name + ext)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(f"{mod}/{name}.csv(.gz) 없음")


def flag(v):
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


def app_result(rass, f1, f2, f4):
    """앱과 같은 규칙으로 판정. 판정 불가면 None."""
    if rass <= -4:
        return "UNASSESSABLE", None
    if f1 == "UTA" or f2 == "UTA":
        return "UNASSESSABLE", None
    if f1 is False or f2 is False:
        return "NEGATIVE", rass != 0
    if f1 is True and f2 is True:
        f3 = rass != 0
        if f3 or f4 is True:
            return "POSITIVE", f3
        if f4 is False:
            return "NEGATIVE", f3
        if f4 == "UTA":
            return "UNASSESSABLE", f3
    return None, None


def charted_result(f1, f2, f3c, f4):
    if f1 == "UTA" or f2 == "UTA":
        return "UNASSESSABLE"
    if f1 is False or f2 is False:
        return "NEGATIVE"
    if f1 is True and f2 is True:
        if f3c is True or f4 is True:
            return "POSITIVE"
        if f3c is False and f4 is False:
            return "NEGATIVE"
    return None


def main(src, out):
    os.makedirs(out, exist_ok=True)
    items = pd.read_csv(rd(src, "icu", "d_items"), usecols=["itemid", "label", "linksto"])
    stays = pd.read_csv(rd(src, "icu", "icustays"), parse_dates=["intime", "outtime"])
    pts = pd.read_csv(rd(src, "hosp", "patients"))
    dx = pd.read_csv(rd(src, "hosp", "diagnoses_icd"), dtype={"icd_code": str})

    rass_items = items[items["label"].str.contains(RASS_LABEL, na=False)
                       & ~items["label"].str.contains(CAM_LABEL, na=False)
                       & ~items["label"].str.contains(r"^\s*Goal", case=False, na=False)
                       & (items["linksto"] == "chartevents")]
    cam_items = items[items["label"].str.contains(CAM_LABEL, na=False) & (items["linksto"] == "chartevents")].copy()
    cam_items["feature"] = cam_items["label"].map(feature_of)
    want = set(rass_items["itemid"]) | set(cam_items["itemid"])

    ce = pd.read_csv(rd(src, "icu", "chartevents"),
                     usecols=["subject_id", "stay_id", "charttime", "itemid", "value", "valuenum"])
    ce = ce[ce["itemid"].isin(want)].copy()
    ce["charttime"] = pd.to_datetime(ce["charttime"])

    # RASS 측정값
    r = ce[ce["itemid"].isin(rass_items["itemid"])].copy()
    r["rass"] = r["valuenum"].where(r["valuenum"].notna(),
                                    r["value"].astype(str).str.extract(r"([+-]?\d)")[0].astype(float))
    r = r.dropna(subset=["rass"])
    r = r[r["rass"].between(-5, 4)]
    r["rass"] = r["rass"].astype(int)

    # CAM-ICU 평가 시점별 특징
    c = ce[ce["itemid"].isin(cam_items["itemid"])].merge(cam_items[["itemid", "feature"]], on="itemid")
    c["flag"] = c["value"].map(flag)

    rows, n_skip_rass, n_skip_feat, agree, compared = [], 0, 0, 0, 0
    for (stay, t), g in c.groupby(["stay_id", "charttime"]):
        fl = {row.feature: row.flag for row in g.itertuples() if row.feature}
        f1, f2, f3c, f4 = (fl.get(k) for k in ("F1", "F2", "F3", "F4"))
        rs = r[r["stay_id"] == stay]
        if rs.empty:
            n_skip_rass += 1
            continue
        gap = (rs["charttime"] - t).abs()
        i = gap.idxmin()
        if gap[i].total_seconds() / 3600 > MAX_GAP_H:
            n_skip_rass += 1
            continue
        rass = int(rs.loc[i, "rass"])
        res, f3 = app_result(rass, f1, f2, f4)
        if res is None:
            n_skip_feat += 1
            continue
        ch = charted_result(f1, f2, f3c, f4)
        if ch is not None:
            compared += 1
            agree += ch == res
        b = lambda v: None if v in (None, "UTA") else int(v)  # noqa: E731
        rows.append({"subject_id": int(g["subject_id"].iloc[0]), "stay_id": int(stay), "charttime": t,
                     "final_rass": rass, "f1": b(f1), "f2": b(f2),
                     "f3": None if res == "UNASSESSABLE" and rass <= -4 else b(f3),
                     "f4": b(f4), "cam_result": res})
    a = pd.DataFrame(rows)

    # 환자별 기준 시각 = 마지막 ICU 퇴실 → 상대 시간(시간)
    last_out = stays.groupby("subject_id")["outtime"].max()
    first_in = stays.groupby("subject_id")["intime"].min()
    a["rel_hours"] = [round((t - last_out[s]).total_seconds() / 3600, 3) for s, t in zip(a["subject_id"], a["charttime"])]

    # 진정제 (ICU 투여 기록)
    sed_items = items[items["label"].str.contains(SEDATIVE_LABEL, na=False) & (items["linksto"] == "inputevents")]
    ie = pd.read_csv(rd(src, "icu", "inputevents"), usecols=["subject_id", "itemid"])
    sed_subjects = set(ie.loc[ie["itemid"].isin(sed_items["itemid"]), "subject_id"])

    # 환자 테이블 (ICU 입실 이력이 있는 환자만)
    first_stay = stays.sort_values("intime").drop_duplicates("subject_id")
    prim = dx[dx["seq_num"] == 1].copy()
    prim["code"] = prim["icd_code"].str.replace(".", "", regex=False).str.strip().str.upper()
    prim["group"] = [classify(cd, v) for cd, v in zip(prim["code"], prim["icd_version"])]
    prim_by_hadm = prim.set_index("hadm_id")["group"].to_dict()

    rng = random.Random(2026)
    prow = []
    for i, st in enumerate(first_stay.sort_values("subject_id").itertuples()):
        p = pts[pts["subject_id"] == st.subject_id].iloc[0]
        age = int(min(91, p["anchor_age"] + (st.intime.year - p["anchor_year"])))
        prow.append({
            "subject_id": int(st.subject_id),
            "age": age, "sex": "M" if p["gender"] == "M" else "F",
            "diagnosis": prim_by_hadm.get(st.hadm_id, "기타"),
            "sedation": int(st.subject_id in sed_subjects),
            "ward": "ICU-A" if i % 2 == 0 else "ICU-B",
            "careunit": st.first_careunit,
            "first_in_rel_hours": round((first_in[st.subject_id] - last_out[st.subject_id]).total_seconds() / 3600, 3),
            # 앱 '현재' 기준으로 마지막 퇴실을 며칠 전에 둘지 (환자마다 다르게, 재현 가능)
            "end_days_ago": round(rng.uniform(2, 170), 2),
            "n_assessments": int((a["subject_id"] == st.subject_id).sum()),
        })
    P = pd.DataFrame(prow)
    P.to_csv(os.path.join(out, "demo_patients.csv"), index=False)
    a[["subject_id", "stay_id", "rel_hours", "final_rass", "f1", "f2", "f3", "f4", "cam_result"]] \
        .to_csv(os.path.join(out, "demo_assessments.csv"), index=False)

    summary = {
        "source": "MIMIC-IV Clinical Database Demo v2.2 (ODbL)",
        "patients": int(len(P)), "patients_with_assessments": int((P["n_assessments"] > 0).sum()),
        "assessments": int(len(a)),
        "cam_result_pct": {k: round(100 * v / len(a), 1) for k, v in a["cam_result"].value_counts().items()},
        "skipped_no_rass_within_2h": n_skip_rass, "skipped_insufficient_features": n_skip_feat,
        "agreement_with_charted_LOC_rule": f"{agree}/{compared} ({100 * agree / compared:.1f}%)" if compared else None,
    }
    with open(os.path.join(out, "demo_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
