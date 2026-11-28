"""AI RASS 참고 기능 정확도 평가.

사용법:
    python eval_ai.py tests/ai_cases.csv            # 키워드 기준선 + (키가 있으면) LLM
    python eval_ai.py tests/ai_cases.csv --no-ai    # 키워드 기준선만
    python eval_ai.py cases.csv --out results.csv

CSV 컬럼: id, narrative, gold_rass  (gold_rass: -5 ~ 4 정수)

주의: tests/ai_cases.csv 는 형식 예시이며 성능 근거가 아니다.
실제 평가에는 AI 프롬프트 작성자와 독립된 2인 이상의 간호사가 라벨링한 사례를 쓰고,
라벨러 간 일치도(가중 kappa)를 함께 보고해야 한다.
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from collections import Counter

import ai


def summarize(name, golds, preds):
    n = len(golds)
    answered = [(g, p) for g, p in zip(golds, preds) if p is not None]
    exact = sum(g == p for g, p in answered)
    within1 = sum(abs(g - p) <= 1 for g, p in answered)
    mae = (sum(abs(g - p) for g, p in answered) / len(answered)) if answered else float("nan")
    # 임상적으로 중요한 오류: CAM-ICU 평가 가능(≥-3) ↔ 불가(≤-4) 경계를 잘못 넘는 경우
    gate_err = sum((g <= -4) != (p <= -4) for g, p in answered)
    print(f"\n[{name}]  n={n}")
    print(f"  응답률(coverage)        {len(answered)}/{n} = {len(answered) / n:.1%}")
    if answered:
        print(f"  정확 일치 (응답 기준)    {exact}/{len(answered)} = {exact / len(answered):.1%}")
        print(f"  ±1 이내 (응답 기준)      {within1}/{len(answered)} = {within1 / len(answered):.1%}")
        print(f"  MAE                     {mae:.2f}")
        print(f"  게이트 오분류(-4/-5 경계) {gate_err}")
    print(f"  정확 일치 (전체 기준)    {exact}/{n} = {exact / n:.1%}   ← 보류를 오답으로 칠 때")
    return {"coverage": len(answered) / n, "exact": exact / n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--no-ai", action="store_true")
    ap.add_argument("--out", default="eval_results.csv")
    ap.add_argument("--sleep", type=float, default=0.5, help="API 호출 간 대기(초)")
    args = ap.parse_args()

    with open(args.csv, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r.get("narrative")]
    # gold_rass 가 비어 있는 행 = 근거 부족으로 '보류'가 정답인 사례
    cases = [r for r in rows if (r.get("gold_rass") or "").strip()]
    abstain_cases = [r for r in rows if not (r.get("gold_rass") or "").strip()]
    golds = [int(r["gold_rass"]) for r in cases]

    kw = [ai.keyword_rass(r["narrative"]) for r in cases]
    summarize("키워드 기준선", golds, kw)
    if abstain_cases:
        ok = sum(ai.keyword_rass(r["narrative"]) is None for r in abstain_cases)
        print(f"  보류 기대 사례 올바르게 보류 {ok}/{len(abstain_cases)}")

    use_ai = not args.no_ai and ai.configured_provider()[0]
    llm, statuses = [None] * len(cases), [""] * len(cases)
    if use_ai:
        prov, model = ai.configured_provider()
        print(f"\nLLM 평가 중: {prov} · {model}")
        for i, r in enumerate(cases):
            res = ai.suggest_rass(r["narrative"])
            statuses[i] = res["status"]
            llm[i] = res["rass"] if res["status"] == "SCORED" else None
            print(f"  {i + 1}/{len(cases)} {res['status']} {res['rass']}", end="\r")
            time.sleep(args.sleep)
        print()
        summarize(f"LLM ({prov})", golds, llm)
        print("  상태 분포:", dict(Counter(statuses)))
        if abstain_cases:
            ok = sum(ai.suggest_rass(r["narrative"])["status"] != "SCORED" for r in abstain_cases)
            print(f"  보류 기대 사례 올바르게 보류 {ok}/{len(abstain_cases)}")
    elif not args.no_ai:
        print("\n(API 키가 없어 LLM 평가는 건너뜀)")

    with open(args.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "gold_rass", "keyword_rass", "llm_status", "llm_rass", "narrative"])
        for r, g, k, s, l in zip(cases, golds, kw, statuses, llm):
            w.writerow([r.get("id"), g, k, s, l, r["narrative"]])
    print(f"\n사례별 결과 저장: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
