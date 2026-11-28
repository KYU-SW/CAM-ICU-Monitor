"""LLM 기반 RASS 참고 점수 + 키워드 기준선.

AI 결과는 참고용이며 최종 RASS 에 자동 적용되지 않는다.
"""
from __future__ import annotations

import json
import os
import re

import requests

import logic

DEFAULT_MODELS = {
    "gemini": "gemini-3.5-flash-lite",
    "openai": "gpt-4.1-mini",
    "anthropic": "claude-haiku-4-5",
}
KEY_ENV = {"gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY",
           "anthropic": "ANTHROPIC_API_KEY"}
TIMEOUT = float(os.environ.get("AI_TIMEOUT", 25))
MAX_NARRATIVE = 1000

# 개인정보로 보이는 패턴이 있으면 외부 API 로 전송하지 않는다.
PII_PATTERNS = [
    (re.compile(r"\d{6}\s*-\s*[1-4]\d{6}"), "주민등록번호"),
    (re.compile(r"01[016789]\s*-?\s*\d{3,4}\s*-?\s*\d{4}"), "휴대전화 번호"),
    (re.compile(r"\b\d{2,3}-\d{3,4}-\d{4}\b"), "전화번호"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "이메일"),
]


def _definitions_text():
    return "\n".join(f"{s:+d}: {logic.RASS_LABELS[s]} — {logic.RASS_DEFINITIONS[s]}"
                     for s in range(4, -6, -1))


SYSTEM_PROMPT = f"""당신은 중환자실 간호사의 RASS(Richmond Agitation-Sedation Scale) 평가를 돕는 보조 도구입니다.
간호사의 관찰 서술만을 근거로, 아래 RASS 공식 정의 중 가장 부합하는 점수를 '참고용'으로 제안합니다.

RASS 공식 정의:
{_definitions_text()}

규칙:
1. 반드시 관찰 서술에 실제로 쓰인 문장/구절만 근거로 사용한다. 추측하지 않는다.
2. quotes 에는 관찰 서술 원문에서 글자 그대로 복사한 구절(각 60자 이내)을 1~3개 넣는다.
3. 음성 자극 반응(눈맞춤 여부, 10초 기준)이나 신체 자극 반응 정보가 없어 점수를 구분할 수 없으면 status 를 "ABSTAIN" 으로 한다.
4. 출력은 JSON 객체 하나만: {{"status": "SCORED"|"ABSTAIN", "rass": 정수 또는 null, "criterion": "해당 정의 문장", "quotes": ["..."], "reason": "한두 문장 한국어 설명"}}
"""


def configured_provider() -> tuple[str | None, str | None]:
    prov = (os.environ.get("AI_PROVIDER") or "").strip().lower()
    if prov and prov not in KEY_ENV:
        return None, None
    if not prov:
        for p in ("gemini", "openai", "anthropic"):
            if os.environ.get(KEY_ENV[p]):
                prov = p
                break
    if not prov or not os.environ.get(KEY_ENV[prov]):
        return None, None
    return prov, os.environ.get("AI_MODEL") or DEFAULT_MODELS[prov]


def detect_pii(text: str) -> list[str]:
    return [name for pat, name in PII_PATTERNS if pat.search(text or "")]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().strip("\"'“”‘’.,").strip()


def _call(provider, model, narrative):
    key = os.environ[KEY_ENV[provider]]
    user = f"관찰 서술:\n<<<\n{narrative}\n>>>"
    if provider == "gemini":
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": key},
            json={"systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                  "contents": [{"role": "user", "parts": [{"text": user}]}],
                  "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}},
            timeout=TIMEOUT)
        r.raise_for_status()
        # 추론형 모델은 parts 에 thought 조각이 섞여 올 수 있으므로 답변 텍스트만 모은다
        parts = r.json()["candidates"][0]["content"].get("parts", [])
        return "".join(pt.get("text", "") for pt in parts if not pt.get("thought"))
    if provider == "openai":
        r = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "temperature": 0,
                  "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                               {"role": "user", "content": user}]},
            timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
        json={"model": model, "max_tokens": 600, "temperature": 0,
              "system": SYSTEM_PROMPT,
              "messages": [{"role": "user", "content": user}]},
        timeout=TIMEOUT)
    r.raise_for_status()
    return "".join(b.get("text", "") for b in r.json()["content"])


RETRY_CODES = {429, 500, 502, 503, 504}
RETRY_WAITS = [1.5, 4.0]  # 최대 2회 재시도 (일시적 과부하 대응)


def _call_with_retry(provider, model, narrative):
    import time
    for i in range(len(RETRY_WAITS) + 1):
        try:
            return _call(provider, model, narrative)
        except requests.RequestException as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            retryable = code in RETRY_CODES or isinstance(e, (requests.Timeout, requests.ConnectionError))
            if not retryable or i == len(RETRY_WAITS):
                raise
            time.sleep(RETRY_WAITS[i])


def _extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    m = re.search(r"\{.*\}", text, flags=re.S)
    return json.loads(m.group(0) if m else text)


def validate(raw: dict, narrative: str) -> dict:
    """LLM 응답 검증: 범위·인용 원문 존재 여부. 실패 시 ABSTAIN."""
    out = {"status": "ABSTAIN", "rass": None, "criterion": None, "quotes": [],
           "reason": None}
    status = str(raw.get("status", "")).upper()
    quotes = [q for q in (raw.get("quotes") or []) if isinstance(q, str) and _norm(q)]
    out["reason"] = (raw.get("reason") or "")[:400] or None
    if status != "SCORED":
        out["reason"] = out["reason"] or "관찰 서술의 근거가 부족하여 판단을 보류했습니다."
        return out
    try:
        rass = int(raw.get("rass"))
    except (TypeError, ValueError):
        out["reason"] = "AI 응답의 RASS 값이 올바르지 않아 보류했습니다."
        return out
    if not -5 <= rass <= 4:
        out["reason"] = "AI 응답의 RASS 값이 범위를 벗어나 보류했습니다."
        return out
    hay = _norm(narrative)
    if not quotes:
        out["reason"] = "AI 가 원문 인용을 제시하지 않아 보류했습니다."
        return out
    bad = [q for q in quotes if _norm(q) not in hay]
    if bad:
        out["reason"] = "AI 가 원문에 없는 인용을 사용하여 결과를 차단했습니다."
        out["quotes"] = []
        return out
    out.update(status="SCORED", rass=rass, quotes=[_norm(q) for q in quotes][:3],
               criterion=logic.RASS_DEFINITIONS[rass])
    return out


def suggest_rass(narrative: str) -> dict:
    """반환: {status, rass, criterion, quotes, reason, provider, model}"""
    narrative = (narrative or "").strip()
    base = {"status": "UNAVAILABLE", "rass": None, "criterion": None, "quotes": [],
            "reason": None, "provider": None, "model": None}
    if not narrative:
        return {**base, "status": "ABSTAIN", "reason": "관찰 서술이 비어 있습니다."}
    if len(narrative) > MAX_NARRATIVE:
        return {**base, "status": "ABSTAIN", "reason": f"관찰 서술은 {MAX_NARRATIVE}자 이내로 입력하세요."}
    pii = detect_pii(narrative)
    if pii:
        return {**base, "status": "ABSTAIN",
                "reason": f"개인정보로 보이는 내용({', '.join(pii)})이 있어 외부 AI 로 전송하지 않았습니다."}
    provider, model = configured_provider()
    if not provider:
        return {**base, "reason": "AI API 키가 설정되지 않았습니다. 기본 평가는 계속 진행할 수 있습니다."}
    base.update(provider=provider, model=model)
    try:
        raw = _extract_json(_call_with_retry(provider, model, narrative))
    except requests.RequestException as e:
        code = getattr(getattr(e, "response", None), "status_code", None)
        hint = {503: " AI 서버가 일시적으로 혼잡합니다. 잠시 후 다시 시도하세요.",
                429: " 요청 한도를 초과했습니다. 1분쯤 뒤 다시 시도하세요.",
                404: " 모델 이름을 확인하세요(AI_MODEL).",
                400: " API 키 또는 요청 형식을 확인하세요.",
                403: " API 키 권한을 확인하세요."}.get(code, "")
        return {**base, "reason": f"AI 서비스 호출 실패{f' (HTTP {code})' if code else ''}.{hint}"}
    except (ValueError, KeyError, IndexError, TypeError):
        return {**base, "reason": "AI 응답을 해석할 수 없습니다."}
    return {**base, **validate(raw, narrative)}


# ---------------- 키워드 기준선 (eval_ai.py 비교용) ----------------

KEYWORD_RULES = [
    (-5, ["반응 없", "반응없", "무반응"], ["흉골", "신체 자극", "통증 자극", "어깨"]),
    (-4, ["어깨를 흔들", "흉골", "통증 자극", "신체 자극"], ["눈을 뜸", "눈을 떴", "움직"]),
    (4, ["폭력", "때리", "공격적", "발로 차"], []),
    (3, ["잡아당", "뽑", "제거하려", "발관"], []),
    (2, ["비동조", "fighting", "잦은 움직", "계속 움직", "목적 없"], []),
    (1, ["불안", "초조", "두리번"], []),
    (-1, ["10초 이상", "눈맞춤 유지", "눈을 맞춤 유지"], []),
    (-2, ["잠깐", "10초 미만", "곧 다시 눈을 감"], []),
    (-3, ["눈을 맞추지 않", "눈맞춤 없", "눈맞춤은 없"], []),
    (0, ["차분", "평온", "깨어 있"], []),
]


def keyword_rass(narrative: str) -> int | None:
    t = narrative or ""
    for score, must_any, also_any in KEYWORD_RULES:
        if any(k in t for k in must_any) and (not also_any or any(k in t for k in also_any)):
            return score
    return None
