"""RASS / CAM-ICU 평가 로직 (서버 측 단일 진실 원천).

교육·시연용 구현이며 실제 임상 판단을 대체하지 않는다.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

APP_VERSION = "v3"

RASS_LABELS = {
    4: "폭력적 (Combative)",
    3: "매우 흥분 (Very agitated)",
    2: "흥분 (Agitated)",
    1: "불안 (Restless)",
    0: "깨어 있고 차분함 (Alert and calm)",
    -1: "졸림 (Drowsy)",
    -2: "가벼운 진정 (Light sedation)",
    -3: "중등도 진정 (Moderate sedation)",
    -4: "깊은 진정 (Deep sedation)",
    -5: "각성 불가 (Unarousable)",
}

RASS_DEFINITIONS = {
    4: "명백히 공격적이거나 폭력적이며 의료진에게 즉각적인 위험이 됨",
    3: "튜브나 카테터를 당기거나 제거함, 공격적임",
    2: "목적 없는 잦은 움직임, 인공호흡기와 비동조(fighting)",
    1: "불안하거나 걱정스러워 보이나 움직임이 공격적이거나 격렬하지 않음",
    0: "깨어 있고 차분함",
    -1: "완전히 깨어 있지는 않으나 음성에 10초 이상 눈을 뜨고 눈맞춤을 유지함",
    -2: "음성에 잠깐(10초 미만) 깨어나 눈을 맞춤",
    -3: "음성에 움직임이나 눈뜸은 있으나 눈맞춤은 없음",
    -4: "음성에는 반응이 없으나 신체 자극에 움직임이나 눈뜸이 있음",
    -5: "음성이나 신체 자극에 반응이 없음",
}

# STEP 2 표준 절차: (단계, 선택지 코드) -> RASS. None 은 다음 단계로 진행.
PROCEDURE = {
    "observe": [
        ("combative", "공격적·폭력적, 의료진에게 위험", 4),
        ("very_agitated", "튜브/카테터를 당기거나 제거, 공격적", 3),
        ("agitated", "목적 없는 잦은 움직임, 인공호흡기 비동조", 2),
        ("restless", "불안해하지만 격렬한 움직임은 없음", 1),
        ("alert_calm", "깨어 있고 차분함", 0),
        ("not_alert", "깨어 있지 않음 → 음성 자극 단계로", None),
    ],
    "voice": [
        ("eye_contact_long", "이름을 부르면 눈을 뜨고 10초 이상 눈맞춤", -1),
        ("eye_contact_short", "눈을 뜨고 눈맞춤하지만 10초 미만", -2),
        ("movement_no_contact", "움직임·눈뜸은 있으나 눈맞춤 없음", -3),
        ("no_response", "음성에 반응 없음 → 신체 자극 단계로", None),
    ],
    "physical": [
        ("movement", "어깨 흔들기/흉골 문지르기에 움직임·눈뜸", -4),
        ("no_response", "신체 자극에도 반응 없음", -5),
    ],
}

F2_THRESHOLD = 2   # SAVEAHAART 10글자 중 오류 > 2 이면 양성
F4_THRESHOLD = 1   # 질문 4개 + 지시 1개 중 오류 > 1 이면 양성

REASSESS_HOURS = {"POSITIVE": 4, "NEGATIVE": 8}


class ValidationError(ValueError):
    pass


def rass_from_procedure(observe: str | None, voice: str | None = None,
                        physical: str | None = None) -> int:
    """표준 절차 관찰 결과에서 RASS 를 계산한다. 단계 누락 시 ValidationError."""
    def lookup(stage, code):
        for c, _label, score in PROCEDURE[stage]:
            if c == code:
                return score, True
        return None, False

    score, ok = lookup("observe", observe)
    if not ok:
        raise ValidationError("무자극 관찰 항목을 선택하세요.")
    if score is not None:
        return score
    score, ok = lookup("voice", voice)
    if not ok:
        raise ValidationError("음성 자극 반응 항목을 선택하세요.")
    if score is not None:
        return score
    score, ok = lookup("physical", physical)
    if not ok:
        raise ValidationError("신체 자극 반응 항목을 선택하세요.")
    return score


def parse_rass(value) -> int:
    try:
        v = int(value)
    except (TypeError, ValueError):
        raise ValidationError("최종 RASS 값이 올바르지 않습니다.")
    if v < -5 or v > 4:
        raise ValidationError("RASS 는 -5 ~ +4 범위여야 합니다.")
    return v


def parse_count(value, lo: int, hi: int, name: str) -> int:
    try:
        v = int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} 값이 올바르지 않습니다.")
    if v < lo or v > hi:
        raise ValidationError(f"{name} 은(는) {lo}~{hi} 범위여야 합니다.")
    return v


def compute_cam_icu(final_rass: int, f1: bool | None, f2_errors: int | None,
                    f4_errors: int | None) -> dict:
    """CAM-ICU 판정. POSITIVE = F1 AND F2 AND (F3 OR F4).

    RASS -4/-5 는 평가 불가(UNASSESSABLE). F3 는 RASS != 0 으로 자동 계산.
    """
    final_rass = parse_rass(final_rass)
    if final_rass <= -4:
        return {"result": "UNASSESSABLE", "f1": None, "f2": None,
                "f3": None, "f4": None}
    if f1 is None:
        raise ValidationError("F1(급성 변화/변동)을 선택하세요.")
    if f2_errors is None:
        raise ValidationError("F2 오류 개수를 입력하세요.")
    f2 = f2_errors > F2_THRESHOLD
    f3 = final_rass != 0
    # F4 는 F1·F2 가 양성이고 F3 가 음성일 때만 판정에 필요하다.
    f4 = None
    if f4_errors is not None:
        f4 = f4_errors > F4_THRESHOLD
    if f1 and f2 and not f3 and f4 is None:
        raise ValidationError("RASS 0 이고 F1·F2 양성이면 F4 평가가 필요합니다.")
    positive = bool(f1 and f2 and (f3 or bool(f4)))
    return {"result": "POSITIVE" if positive else "NEGATIVE",
            "f1": bool(f1), "f2": f2, "f3": f3, "f4": f4}


# ---------------- 시간 ----------------

def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def to_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def from_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def kst(s: str | None, fmt: str = "%Y-%m-%d %H:%M") -> str:
    dt = from_iso(s)
    return dt.astimezone(KST).strftime(fmt) if dt else "-"


def reassess_due(result: str | None, assessed_at: str | None) -> str | None:
    """재평가 마감 시각(ISO, UTC). UNASSESSABLE/미평가는 None."""
    if not result or result not in REASSESS_HOURS:
        return None
    return to_iso(from_iso(assessed_at) + timedelta(hours=REASSESS_HOURS[result]))


def reassess_status(result: str | None, assessed_at: str | None,
                    now: datetime | None = None) -> dict:
    now = now or utcnow()
    if not result:
        return {"code": "never", "label": "첫 평가 필요", "due": None,
                "seconds_left": None, "priority": 1}
    if result == "UNASSESSABLE":
        return {"code": "state", "label": "상태 변화 시 재평가", "due": None,
                "seconds_left": None, "priority": 3}
    due = reassess_due(result, assessed_at)
    left = int((from_iso(due) - now).total_seconds())
    if left < 0:
        return {"code": "overdue", "label": "재평가 시간 경과", "due": due,
                "seconds_left": left, "priority": 0}
    if left <= 3600:
        return {"code": "soon", "label": "재평가 임박", "due": due,
                "seconds_left": left, "priority": 2}
    return {"code": "ok", "label": "예정", "due": due, "seconds_left": left,
            "priority": 4}


RISK_ORDER = {"POSITIVE": 0, "UNASSESSABLE": 1, None: 2, "NEGATIVE": 3}
