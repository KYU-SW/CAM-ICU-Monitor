# 🏥 KY CAM-ICU/RASS v3

**AI 보조 기반 디지털 섬망 평가 및 환자 모니터링 시스템** — 중환자실 섬망 평가를 디지털로 기록하고, AI(Gemini 3.5 Flash-Lite)가 참고 RASS 점수를 제안하는 교육용 웹 시스템

[![tests](https://github.com/KYU-SW/CAM-ICU-Monitor/actions/workflows/tests.yml/badge.svg)](https://github.com/KYU-SW/CAM-ICU-Monitor/actions/workflows/tests.yml)

`Python` `Flask` `SQLite` `Gemini 3.5 Flash-Lite` `Google Colab` `MIMIC-IV v3.1` `Version 3`

### 👉 바로 체험하기: **https://mie2425.pythonanywhere.com/login**

설치 없이 브라우저에서 바로 써 볼 수 있습니다. 로그인 계정은 [시연 계정](#시연-계정)을 참고하세요.

> ⚠️ 대학 교육·시연용 프로젝트입니다. 실제 환자 진단이나 치료 결정에 사용할 수 없으며, 실제 환자 정보를 입력하면 안 됩니다.

---

## 📌 한눈에 보기

| 질문 | 답 |
|---|---|
| 무엇을 하나요? | 간호사가 중환자실 환자의 **진정 수준(RASS)** 과 **섬망 여부(CAM-ICU)** 를 화면에서 단계별로 평가하고 기록합니다. |
| AI는 무엇을 하나요? | 간호사가 쓴 관찰 문장을 읽고 **참고용 RASS 점수**와 근거 문장을 제안합니다. 최종 점수는 간호사가 정합니다. |
| 섬망 판정은 누가 하나요? | 정해진 공식에 따라 **서버가 자동 계산**합니다. 사용자가 결과를 직접 고를 수 없습니다. |
| 데이터는 진짜인가요? | **MIMIC-IV v3.1 (Full)의 실제(비식별) ICU 환자 65,366명** 기록을 씁니다. 사용 계약상 승인받은 사용자 PC의 로컬 실행에서만 보이며, 공개 사이트에는 평가 시연용 **가상 환자 10명**(간호사마다 5명)만 있습니다. |
| 어떻게 써 보나요? | [공개 시연 사이트](https://mie2425.pythonanywhere.com/login)에 바로 접속하거나, Google Colab·내 컴퓨터에서 직접 실행합니다. ([실행 방법](#-6-실행-방법)) |

---

## 🎯 왜 필요한가

| 문제 | 근거 |
|---|---|
| 중환자실 섬망은 **흔하다** | 성인 ICU 섬망 통합 유병률 **31%** (메타분석, Krewulak 2018). MIMIC-IV v3.1에서도 CAM-ICU 평가가 있는 ICU 체류의 **31.3%**(22,574 / 72,084)가 한 번 이상 양성 |
| 섬망은 **예후를 나쁘게 한다** | 인공호흡 환자에서 섬망은 6개월 사망 위험과 독립적으로 연관(보정 위험비 **3.2**), 입원 기간도 길어짐 (Ely 2004, *JAMA*) |
| 도구 없이 보면 **놓친다** | 표준 도구 없이 일상 진료에서 판단했을 때, 섬망이 있었던 ICU 일수 중 병상 간호사가 알아챈 비율은 **35%** (Spronk 2009) |
| 그래서 **표준 도구로 반복 평가**가 권고된다 | 국제 진료지침(PADIS 2018)은 CAM-ICU 같은 타당화된 도구로 정기적인 섬망 평가를 권고 |
| 하지만 현장 기록은 **번거롭고 흩어진다** | RASS 확인 → CAM-ICU 4개 특징 판정 → 재평가 시점 관리 → 교대 시 인계가 각각 따로 이뤄짐 |

**이 시스템의 목표:** RASS·CAM-ICU를 표준 절차대로 한 화면에서 평가하고(판정은 서버 자동 계산), 재평가 시점과 근무 인계까지 이어지게 하며, AI가 간호사의 관찰 문장을 읽고 RASS 판단을 **보조**하도록 하는 것.

## 🖼️ 화면 미리보기

> 공개 시연 버전과 같은 조건(평가 시연용 **가상 환자 10명**, 실제 환자 아님)에서 평가를 1건 입력해 찍은 화면입니다. "MIMIC-IV 분포"의 숫자는 MIMIC-IV v3.1의 **실제 집계값**입니다. MIMIC 환자 기록 화면은 사용 계약상 공개하지 않습니다.

| 담당 환자 대시보드 | 평가 결과 (CAM-ICU 양성 예시) |
|---|---|
| ![대시보드](docs/screenshots/02_dashboard.png) | ![평가 결과](docs/screenshots/04_result.png) |
| **6단계 평가 화면** | **근무 인계 요약** |
| ![평가](docs/screenshots/03_assess.png) | ![인계](docs/screenshots/05_handoff.png) |
| **MIMIC-IV v3.1 전체 분포 (집계값)** | **관리자 페이지** |
| ![MIMIC 분포](docs/screenshots/07_mimic_overview.png) | ![관리자](docs/screenshots/08_admin.png) |

---|---|
| ![대시보드](docs/screenshots/02_dashboard.png) | ![평가](docs/screenshots/03_assess.png) |
| **근무 인계 요약** | **MIMIC-IV v3.1 전체 분포 (집계값)** |
| ![인계](docs/screenshots/05_handoff.png) | ![MIMIC 분포](docs/screenshots/07_mimic_overview.png) |
| **통계** | **관리자 페이지** |
| ![통계](docs/screenshots/06_stats.png) | ![관리자](docs/screenshots/08_admin.png) |

---

## 🧠 1. 먼저 알아두면 좋은 용어

**섬망(Delirium)** 은 갑자기 생기는 혼란 상태입니다. 집중을 못 하고, 생각이 뒤죽박죽이 되며, 하루 중에도 상태가 오락가락합니다. 중환자실 환자에게 흔하고, 놓치기 쉬워서 정해진 도구로 반복 평가합니다.

### RASS — 환자가 얼마나 깨어 있는가

환자의 각성·진정 정도를 **-5점(전혀 반응 없음) ~ +4점(폭력적)** 으로 매깁니다.

| 점수 | 상태 | 쉽게 말하면 |
|---|---|---|
| +4 | 폭력적 | 의료진에게 위험할 정도로 공격적 |
| +3 | 매우 흥분 | 튜브·카테터를 잡아당김 |
| +2 | 흥분 | 목적 없이 계속 움직임, 인공호흡기와 싸움 |
| +1 | 불안 | 불안해 보이지만 격하지 않음 |
| 0 | 깨어 있고 차분함 | 정상 |
| -1 | 졸림 | 부르면 눈 뜨고 10초 이상 눈을 맞춤 |
| -2 | 가벼운 진정 | 부르면 눈 맞추지만 10초 미만 |
| -3 | 중등도 진정 | 부르면 움직이지만 눈은 안 맞춤 |
| -4 | 깊은 진정 | 불러도 반응 없고, 흔들어야 반응 |
| -5 | 각성 불가 | 흔들어도 반응 없음 |

> Sessler CN et al. *Am J Respir Crit Care Med.* 2002;166(10):1338–1344.

### CAM-ICU — 섬망이 있는가

네 가지 특징(F1~F4)을 확인합니다.

| 항목 | 확인 내용 | 이 시스템에서의 판정 |
|---|---|---|
| F1 | 정신 상태가 갑자기 변했거나 오락가락하는가 | 간호사가 있음/없음 선택 |
| F2 | 주의력이 떨어졌는가 | "SAVEAHAART" 10글자 검사에서 **오류 3개 이상**이면 양성 |
| F3 | 의식 수준이 정상이 아닌가 | 최종 RASS가 **0이 아니면 자동으로 양성** |
| F4 | 생각이 체계적이지 않은가 | 질문 4개 + 지시 1개 중 **오류 2개 이상**이면 양성 |

**판정 공식**

```text
섬망 양성(POSITIVE) = F1 그리고 F2 그리고 (F3 또는 F4)
```

단, RASS가 **-4 또는 -5**면 환자가 대화를 할 수 없으므로 CAM-ICU를 하지 않고 **평가 불가(UNASSESSABLE)** 로 기록합니다. 이 환자를 "섬망 없음"으로 잘못 기록하지 않기 위한 장치입니다.

> Ely EW et al. *JAMA.* 2001;286(21):2703–2710.

---

## 📝 2. 평가는 이렇게 진행됩니다 (6단계)

```text
① 관찰 문장 쓰기 ──▶ (선택) AI 참고 점수 받기
② 표준 절차 체크 ──▶ 그냥 보기 → 이름 부르기 → 어깨 흔들기 순서
③ 최종 RASS 확정 ──▶ ②의 결과가 자동 입력, 간호사가 확인·수정
④ CAM-ICU 평가  ──▶ F1·F2·F4 입력, F3는 자동 (RASS -4/-5면 건너뜀)
⑤ 메모 (선택)    ──▶ 진정제 변경 등 특이 사항
⑥ 저장          ──▶ 서버가 판정을 계산해 기록
```

- **AI 점수는 최종 RASS에 자동으로 들어가지 않습니다.** AI 제안과 간호사 점수가 다르면 경고만 띄웁니다.
- AI를 실행해도 이미 써 둔 관찰 문장과 메모는 지워지지 않습니다.
- 관찰 문장 칸에는 "개인정보 입력 금지" 안내가 표시됩니다.

---

## 🤖 3. AI 참고 RASS 기능

간호사가 "이름을 부르자 눈을 떴지만 5초 정도 후 다시 감음" 같은 문장을 쓰면, AI가 RASS 공식 정의와 비교해 점수를 제안합니다.

**AI의 역할 — 보조**

AI는 평가 과정의 첫 단계에서 간호사의 RASS 판단을 돕습니다. RASS는 CAM-ICU의 F3(의식 수준)와 평가 가능 여부를 결정하므로, AI 참고 점수는 섬망 평가 전체의 출발점을 보조합니다. 다만 최종 RASS는 간호사가 확정하고, 섬망 판정은 CAM-ICU 공식으로 서버가 계산합니다.

**작동 방식**

| 항목 | 내용 |
|---|---|
| 기본 모델 | Google **Gemini 3.5 Flash-Lite** (`gemini-3.5-flash-lite`). OpenAI·Anthropic으로 바꿔 쓸 수 있음 |
| 입력 | 간호사의 관찰 문장 (최대 1,000자) |
| 지시 | RASS 공식 정의 10단계(+4 ~ -5)를 시스템 프롬프트로 제공, temperature 0 |
| 출력 | 참고 RASS 점수, 해당 정의 문장, 원문 인용 1~3개, 이유 (JSON) |

**안전장치**

- AI는 근거로 **간호사가 쓴 문장을 그대로 인용**해야 합니다. 원문에 없는 인용을 내놓으면 결과를 버립니다.
- 정보가 부족하면(예: 눈맞춤 시간이 없음) 억지로 점수를 내지 않고 **판단을 보류**합니다.
- 주민등록번호·휴대전화·전화번호·이메일 형식이 보이면 **외부 AI로 보내지 않고 차단**합니다.
- AI 키가 없거나 서버 오류가 나도 평가는 정상적으로 진행할 수 있습니다.
- 일시적 오류(429, 5xx)는 자동으로 다시 시도하고, 오류 종류별 안내 문구를 보여 줍니다.

**AI 결과 상태**

| 상태 | 의미 |
|---|---|
| `SCORED` | 참고 점수를 제안함 |
| `ABSTAIN` | 근거가 부족해 판단을 보류함 |
| `UNAVAILABLE` | AI를 쓸 수 없음 (키 없음, 할당량 초과, 통신 오류 등) |
| `NOT_RUN` | AI를 실행하지 않음 (가상 데이터와 MIMIC 기록은 모두 이 상태) |

> 인용이 원문에 있다는 것만으로 AI 판단이 임상적으로 맞다는 뜻은 아닙니다. AI는 참고용이고, 최종 판단은 간호사가 합니다.

---

## ⚙️ 4. 화면별 기능

### 🔐 로그인과 권한

- 간호사·관리자 공용 로그인. 로그인 후 간호사는 **담당 환자 대시보드**, 관리자는 **관리자 페이지**로 이동
- 담당이 아닌 환자 화면에 들어가려 하면 **차단(HTTP 403)**
- 비밀번호는 암호화(해시)해서 저장 (`pbkdf2:sha256`)
- **5번 연속 로그인 실패 시 5분 잠금** — 공개 링크에서의 무작위 대입 방지
- 모든 입력 폼에 **CSRF 토큰** 검사, 세션은 12시간 유지

### 📋 담당 환자 대시보드 (간호사)

- 담당 환자 목록, 이름·병실 실시간 검색
- 정렬 5가지: 병실 / 위험 / 재평가 필요 / 이름 / 최근 검사 순
- **재평가 카운트다운** (30초마다 갱신, 임박·경과 시 색으로 강조)

| 최근 결과 | 다음 평가 |
|---|---|
| 섬망 양성 | 4시간 이내 |
| 섬망 음성 | 8시간 이내 |
| 평가 불가 | 진정 수준 등 상태가 바뀔 때 |
| 평가 기록 없음 | 바로 첫 평가 필요 |

> 이 간격은 시연용으로 정한 값입니다. 실제로는 각 병원의 프로토콜을 따라야 합니다.

### 📈 환자 상세

- 기본 정보(나이, 성별, 병실, 진단명, 입원일, 진정제 사용 여부)
- RASS 변화 그래프 (CAM-ICU 결과별로 점 색이 다름)
- 평가 기록 최신순 목록
- MIMIC 환자는 데이터 출처 안내가 함께 표시됨

### 📋 평가 결과 화면

판정 결과, 확정 RASS, F1~F4 값, 평가자·시각, 표준 절차 체크 내용, 관찰 문장, AI 점수와 일치 여부, AI 인용 근거를 한 화면에서 확인합니다.

### 🤝 근무 인계 요약

교대할 때 먼저 봐야 할 환자부터 보여 줍니다.

- 재평가 시간이 지난 환자
- 섬망 양성으로 **새로 바뀐** 환자 / 양성에서 **벗어난** 환자
- 이전보다 RASS가 **2점 이상** 바뀐 환자
- 아직 한 번도 평가하지 않은 환자

각 환자의 병실·이름, 최근 결과와 RASS, 마지막 평가 시각, 재평가 마감 시각, 메모를 함께 표시합니다.

### 👤 마이페이지

- 내 정보(이름, 사번, 병동)와 내 평가 통계(전체 / 양성 / 음성 / 평가 불가)
- 담당 환자 목록에서 **드롭다운으로 상태 변경 → 자동 저장**
- 퇴원 환자는 흐리게 표시되고 평가 버튼이 사라짐

### 👩‍⚕️ 관리자 페이지

- **간호사 관리**: 목록, 등록, 삭제(삭제 시 해당 간호사의 아이디·비밀번호를 다시 입력하는 확인 절차)
- **환자 관리**: 병동별 목록(전체 / ICU A / ICU B), 이름·코드·병실 검색, 50명씩 페이지 나누기, 등록·수정·삭제, 담당 간호사 지정, **데이터 출처(가상 / MIMIC) 필터**
- **감사 로그**: 로그인, 평가 저장, 상태 변경, 등록·수정·삭제 기록 조회

### 🌐 MIMIC-IV 분포 (모든 사용자)

- MIMIC-IV v3.1 전체(ICU 환자 65,366명, CAM-ICU 평가 506,510건, RASS 측정 1,656,001건)의 **집계값** 화면
- CAM-ICU 결과 분포, RASS 분포, 주진단 질환군, 환자 특성(나이·성별·재원 기간·진정제), 체류 단위 섬망 발생률(31.3%)
- 숫자만 담은 `aggregates/mimic_iv_v31.json`을 읽어 표시 → **공개 사이트와 팀원 PC에서도** 볼 수 있음 (환자 단위 기록 없음)

### 📊 통계

- 전체 환자 수, 전체 평가 수, 섬망 양성률, 최근 7일 평가 수, 병동별 현황, 양성 횟수 Top 10 환자
- 차트 4종: 결과 분포(도넛), RASS 분포(막대), 최근 12주 양성 추이(꺾은선), 병동별 비교(막대)
- **데이터 선택: 전체 / 가상 / MIMIC-IV** — MIMIC 실제 기록과 시연용 가상 환자를 나눠 볼 수 있음
- 양성률 = 양성 ÷ (양성 + 음성). 평가 불가는 분모에서 뺍니다.

| 사용자 | 볼 수 있는 범위 |
|---|---|
| 관리자 | 모든 병동 |
| 간호사 | 내 병동만. Top 10 목록에서 내 담당이 아닌 환자는 이름을 가림 |

---

## 🗃️ 5. 데이터는 어디서 왔나요?

이 시스템은 **MIMIC-IV v3.1 (Full)** 의 실제 ICU 기록을 데이터셋으로 사용합니다.

> **MIMIC-IV란?** 미국 MIT와 Beth Israel Deaconess Medical Center가 공개한 비식별 중환자 전자의무기록 데이터베이스입니다. PhysioNet 자격 증명(교육 이수·심사)과 사용 계약(DUA)을 거친 **승인 사용자 본인만** 사용할 수 있습니다.

### 데이터 구성

| 구분 | 내용 |
|---|---|
| MIMIC-IV v3.1 실제 환자 | ICU 입실 환자 **65,366명** 전원 (ICU 체류 94,458건) |
| MIMIC-IV v3.1 실제 평가 기록 | 간호사가 차팅한 CAM-ICU 평가 시점 526,889건 중 ±2시간 안에 RASS 측정이 있는 **505,006건** (퇴실 시각 결측 등으로 앱에는 504,905건) |
| 시연용 가상 환자 | **10명** (간호사 2명에게 5명씩, 모두 입원 중) + 입원 기간의 평가 기록. 나이·성별·진정제·주진단과 RASS·CAM-ICU 비율은 MIMIC-IV v3.1 집계값을 따름 (난수 시드 42, 매번 같은 데이터). 끄려면 `CAM_ICU_SEED_PATIENTS=0` |
| 저장 | SQLite. MIMIC 데이터와 DB는 **저장소 밖**(`C:\MIMIC_v3.1\…`)에 둠 |

### MIMIC 기록을 앱에 넣는 방법

| 단계 | 내용 | 파일 |
|---|---|---|
| ① 추출 | Google BigQuery(PhysioNet 공식 경로)에서 환자 표·평가 기록을 추출해 본인 PC에 CSV로 저장 | `mimic_tools/bigquery_full_export.sql` |
| ② 변환 | 주진단을 13개 질환군으로 분류, 날짜를 시연용으로 재배치, 앱 형식으로 변환 | `mimic_tools/build_full_import.py` |
| ③ 실행 | 저장소 밖 폴더를 지정해 로컬 서버 실행 → 처음 한 번 자동으로 불러옴 | `run_local_full.bat` |

| 항목 | 처리 방식 |
|---|---|
| 환자 표시 | 코드 `M` + 원자료 ID. 원자료에 이름이 없어 `MIMIC 식별번호`로 표시 |
| 나이·성별·주진단 | hosp `patients`, `diagnoses_icd`(seq_num=1, 첫 ICU 입원) |
| 진정제 | icu `inputevents` (프로포폴·미다졸람·덱스메데토미딘·로라제팜·케타민 투여 기록) |
| RASS | 각 CAM-ICU 평가 시각 **±2시간 안에서 가장 가까운** 실제 RASS 측정값 (icu `chartevents`) |
| 판정 | 앱과 같은 규칙으로 계산 (RASS -4/-5 → 평가 불가, F3 = RASS ≠ 0) → 양성 22.6%, 음성 70.8%, 평가 불가 6.6% (평가 가능분 중 양성 24.2%) |
| F3 자동 판정 검증 | 같은 평가를 ① 앱 방식(F3를 RASS로 자동 계산)과 ② 간호사가 실제 차팅한 F3(LOC) 값으로 각각 판정해 비교 → **99.6% (499,647 / 501,621) 일치**. F1·F2·F4는 두 방식이 같은 값이므로, 이 수치는 **F3 자동 계산 방식의 타당성**을 보여 주며 섬망 진단 정확도나 AI 성능을 뜻하지 않습니다. |
| 수정 가능 여부 | **읽기 전용**. 모두 퇴원 상태이며 새 평가·상태 변경·정보 수정 불가 (원자료 보존) |
| 담당 배정 | 환자 수가 많아 간호사에게 배정하지 않음. 관리자 화면·통계에서 조회 |
| 날짜 | 환자 안에서의 시간 간격은 그대로, 날짜만 시연용으로 최근 6개월 안으로 옮김 |

### MIMIC-IV v3.1 전체 분포 (집계값)

| 항목 | 값 | 근거 |
|---|---|---|
| RASS 분포 | 0: 47.6%, -1: 16.9%, -2: 7.5%, +1: 7.3%, -3: 6.5%, -4: 5.8%, -5: 5.5%, +2: 2.0%, +3: 0.8%, +4: 0.1% | RASS 측정 1,656,001건 (체류 83,575건) |
| CAM-ICU | 양성 23.3%, 음성 70.9%, 평가 불가 5.9% (평가 가능분 중 양성 24.7%) | 차팅된 CAM-ICU 평가 506,510건 |
| 체류 단위 양성 | 31.3% (22,574 / 72,084) — 메타분석(Krewulak 2018) 통합 유병률 31%와 비슷 | |
| 환자 특성 | 평균 64.5세(SD 17.2), 남성 56.7%, 진정제 처방 62.0% | ICU 성인 입원 85,248건 |
| 주진단 | 패혈증 10.6%, 관상동맥질환·심근경색 10.4%, 외상 7.6%, 종양 6.5%, 뇌졸중·두개내출혈 5.9%, 판막질환 4.5%, 심부전 3.7%, 호흡부전 2.4%, 폐렴 2.4%, 부정맥 2.1%, 위장관 출혈 2.1%, 급성 신손상 1.0%, 기타 40.7% | 주진단 85,222건 |

> 앱 통계 화면의 MIMIC 수치는 ±2시간 RASS 짝짓기를 거친 기록 기준이라 위 표와 조금 다를 수 있습니다.

### ⚠️ 데이터 사용 원칙 (PhysioNet 사용 계약)

- MIMIC 원자료, BigQuery 추출 CSV, MIMIC이 들어간 DB는 **승인받은 사용자 본인 PC에서만** 다룹니다.
- **공개 시연 사이트(PythonAnywhere), Colab 공개 링크, GitHub, 팀원 PC에는 MIMIC 환자 기록이 없습니다.** 대신 **MIMIC-IV 분포** 화면에서 전체 집계값(숫자)을 볼 수 있습니다.
- 팀원이 MIMIC 데이터를 직접 쓰려면 각자 PhysioNet 승인을 받아야 합니다.
- AI 참고 기능은 **간호사가 직접 쓴 관찰 문장만** 외부 AI로 보냅니다. MIMIC 환자 기록은 AI로 전송되지 않습니다(MIMIC 환자는 평가 화면 자체가 막혀 있음).
- 저장소에는 추출·변환 **코드와 집계값만** 들어 있습니다. `.gitignore`가 `*.db`, `*.csv.gz`, `data/`를 막습니다.

> 통계 화면의 수치는 MIMIC-IV 기록을 보여 주는 것이며, 이 시스템의 임상 성능을 뜻하지 않습니다.

---

## 🚀 6. 실행 방법

### 방법 A. 공개 시연 사이트 (설치 없음)

**https://mie2425.pythonanywhere.com/login** 에 접속해 [시연 계정](#시연-계정)으로 로그인합니다.

- PythonAnywhere에 배포된 v3 서버입니다. **MIMIC 환자 기록은 없고**, 평가 시연용 가상 환자 10명이 있습니다.
- 여러 사람이 같은 계정을 함께 쓰므로, 다른 사람이 평가를 추가하거나 환자 정보를 바꿨을 수 있습니다.
- 내 데이터로 따로 시험해 보려면 아래 방법 B나 C를 쓰세요.
- 화면의 모든 시간은 한국시간(KST) 기준입니다.

### 방법 B. Google Colab

1. [Colab](https://colab.research.google.com)에서 **파일 → 노트북 업로드** → `ICU_CAM_v3_Colab.ipynb` 열기
2. 왼쪽 📁 파일 패널에 `ICU_CAM_YNS.zip` 업로드
3. (선택) 왼쪽 🔑 **Secrets**에 아래 값을 등록하고 **노트북 액세스**를 켭니다.

   | 이름 | 용도 |
   |---|---|
   | `GEMINI_API_KEY` (또는 `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`) | AI 참고 기능. 하나만 있으면 됨. 없으면 AI 없이 동작 |
   | `CAM_ICU_ADMIN_PASSWORD` | 관리자 비밀번호 변경 — **링크를 남에게 보여 줄 때는 꼭 설정** |
   | `CAM_ICU_NURSE_PASSWORD` | 새 DB를 만들 때 간호사 비밀번호 (선택) |

4. 셀을 위에서부터 실행합니다.

   | 셀 | 하는 일 |
   |---|---|
   | ① 설정 | Drive 저장 폴더, AI 모델, DB 초기화 여부 지정 |
   | ② 코드 준비 | ZIP 압축 해제, v3인지 확인 |
   | ③ 패키지 설치 | `requirements.txt` 설치 |
   | ④ 서버 실행 | 출력된 `https://….trycloudflare.com` 링크로 접속 |
   | ⑤ 테스트 (선택) | 서버를 멈춘 뒤 실행, `28 passed`면 정상 |

5. 끝낼 때는 셀 ④를 중지(■)합니다. 중지하면 Drive에 저장한 뒤 종료합니다.

**Drive 저장은 이렇게 동작합니다**

- SQLite 파일을 Drive 위에서 바로 쓰면 잠금 오류나 손상이 생길 수 있어서, 시작할 때 Drive의 DB를 Colab 내부로 **복사해서** 씁니다.
- **2분마다** 그리고 **중지할 때** Drive에 다시 저장합니다.
- 런타임이 갑자기 끊기면 마지막 저장 이후 **최대 2분 치 데이터**가 사라질 수 있습니다.
- 런타임이 끊겼다면 ZIP을 다시 올리고 ①부터 다시 실행하세요. Drive의 DB는 남아 있습니다.

### 방법 C. 내 컴퓨터

```bash
python -m pip install -r requirements.txt
python app.py              # 브라우저에서 http://127.0.0.1:5000 (MIMIC 없이 실행)
python -m pytest -q        # 테스트 (28 passed)
```

### 방법 D. MIMIC-IV Full 로컬 실행 (승인 사용자 PC 전용)

1. BigQuery에서 `mimic_tools/bigquery_full_export.sql`의 [A] 1번, [B] 4번(part 0~3) 실행 → CSV 5개를 `C:\MIMIC_v3.1\bq_export`에 저장
2. 변환: `python mimic_tools/build_full_import.py "C:\MIMIC_v3.1\bq_export" "C:\MIMIC_v3.1\app_import"`
3. `run_local_full.bat` 실행 → 브라우저에서 http://127.0.0.1:5000
4. 처음 실행할 때 MIMIC 기록을 불러오느라 1~3분 걸립니다. 이후에는 바로 열립니다.

이 PC 밖에서는 접속되지 않습니다(`HOST=127.0.0.1`). 시연은 이 PC 화면으로 합니다.

### 시연 계정

| 구분 | 아이디 | 비밀번호 | 권한 |
|---|---|---|---|
| 관리자 | admin | admin1234 | 전체 관리 |
| 간호사 A | nurse01 | 1234 | 중환자실 A |
| 간호사 B | nurse02 | 1234 | 중환자실 B |

> 누구나 쓸 수 있도록 공개한 시연용 계정입니다. 공개 시연 사이트에서도 같은 계정으로 로그인합니다. 데이터를 지우거나 계정을 삭제하지 말아 주세요.
>
> 직접 서버를 띄워 남에게 링크를 공유할 때는 `CAM_ICU_ADMIN_PASSWORD`로 관리자 비밀번호를 바꾸는 것을 권장합니다.

### AI 설정

| 서비스 | 키 이름 | 기본 모델 |
|---|---|---|
| Google Gemini | `GEMINI_API_KEY` | `gemini-3.5-flash-lite` |
| OpenAI | `OPENAI_API_KEY` | `gpt-4.1-mini` |
| Anthropic | `ANTHROPIC_API_KEY` | `claude-haiku-4-5` |

- `AI_PROVIDER`로 서비스를, `AI_MODEL`로 모델을 고를 수 있습니다. Colab ① 설정 셀의 `AI_MODEL`이 Secrets보다 우선합니다.
- **API 키는 GitHub에 절대 올리지 마세요.** 환경변수나 Colab Secrets로만 관리합니다.

### 자주 생기는 문제

| 증상 | 해결 |
|---|---|
| 링크가 `Colab 프록시`로 나옴 | 터널 생성 실패. 이 링크는 본인 브라우저에서만 열립니다. 셀 ④를 다시 실행하세요. |
| `포트 5000 사용 중 → 5001` | 이전 실행이 남아 있음. **런타임 → 세션 다시 시작** 후 실행 |
| 로그인하자마자 로그아웃됨 | `http://`로 접속한 경우. 반드시 `https://` 링크로 접속 |
| 로그인이 잠김 | 5번 실패하면 5분 잠금. 5분 뒤 다시 시도 |
| AI가 `UNAVAILABLE` | 키 미등록, Secrets 노트북 액세스 꺼짐, 모델명 오류, 할당량 초과 중 하나. 화면에 오류 코드가 표시됨 |
| 가상 데이터를 새로 만들고 싶음 | ① 설정에서 `RESET_DB` 체크 후 다시 실행 (**Drive의 DB도 삭제됨**) |

---

## 🛠️ 7. 기술 구성

### 시스템 구조

```mermaid
flowchart LR
  N[간호사 브라우저] -->|관찰 문장·체크| F[Flask 서버 app.py]
  F --> L[logic.py<br/>RASS 게이트 · CAM-ICU 공식<br/>재평가 일정]
  F --> A[ai.py<br/>개인정보 차단 → Gemini 3.5 Flash-Lite<br/>인용 검증 · 판단 보류]
  A -->|관찰 문장만| G[(Google Gemini API)]
  F --> D[(SQLite<br/>환자·평가·감사 로그)]
  M[MIMIC-IV v3.1<br/>BigQuery] -->|추출·변환<br/>승인자 PC 전용| D
  M -->|집계값만| J[aggregates/*.json] --> F
```

### 평가 한 건이 저장되기까지

```mermaid
sequenceDiagram
  participant N as 간호사
  participant S as 서버
  participant AI as Gemini
  N->>S: 관찰 문장 (선택: AI 해석)
  S->>S: 개인정보 패턴 검사
  S->>AI: 관찰 문장 + RASS 정의
  AI-->>S: 점수 · 인용 · 이유 (JSON)
  S->>S: 인용이 원문에 있는지 검증 (없으면 폐기)
  S-->>N: 참고 RASS (자동 반영 안 함)
  N->>S: 최종 RASS · F1 · F2 · F4
  S->>S: F3 = RASS ≠ 0, 판정 = F1∧F2∧(F3∨F4)
  S-->>N: 결과 · 재평가 마감 · 인계 반영
```

### 기존 방식과 비교

| 기능 | 종이 평가표 | 일반 전자기록 서식 | **KY CAM-ICU/RASS** |
|---|---|---|---|
| RASS 표준 절차 안내(관찰→음성→신체 자극) | 별도 교육 의존 | 점수 입력만 | ✅ 단계별 화면 |
| CAM-ICU 판정 | 수기 계산 | 항목 입력, 판정은 사람 | ✅ 서버 자동 계산, 사용자 임의 변경 불가 |
| RASS -4/-5 평가 불가 처리 | 누락 가능 | 서식에 따라 다름 | ✅ 자동 게이트 |
| 재평가 시점 관리 | 개인 메모 | 일반적으로 없음 | ✅ 결과별 카운트다운 |
| 교대 인계 요약 | 구두·수기 | 별도 작성 | ✅ 변화 환자 자동 정렬 |
| AI 보조 | 없음 | 없음 | ✅ 관찰 문장 → 참고 RASS + 원문 인용, 근거 부족 시 보류 |
| 감사 로그·권한 | 없음 | 기관 시스템 의존 | ✅ 역할별 접근, 모든 저장·변경 기록 |
| 데이터 기반 설명 | 없음 | 없음 | ✅ MIMIC-IV v3.1 실제 분포와 비교 화면 |

> 위 비교는 기능 범위의 비교입니다. 사용 시간 단축이나 판정 정확도 향상 같은 **효과는 아직 측정하지 않았고**, [사용성 평가 계획](docs/usability_test.md)으로 확인할 예정입니다.

### 사용 기술

| 구분 | 사용 기술 |
|---|---|
| 언어 / 서버 | Python, Flask |
| 데이터베이스 | SQLite |
| 로그인·보안 | Flask Session, Werkzeug 비밀번호 해시, CSRF 토큰, 로그인 잠금 |
| 화면 | HTML, CSS, JavaScript, Chart.js |
| AI | Google Gemini / OpenAI / Anthropic API |
| 공개 배포 | PythonAnywhere (https://mie2425.pythonanywhere.com) |
| 실행 환경 | PythonAnywhere, Google Colab, 내 컴퓨터 |
| 외부 접속 | Cloudflare Tunnel (Colab 실행 시) |
| 데이터 보존 | Google Drive 2분 주기 백업 (Colab 실행 시) |

### 파일 구성

```text
ICU_CAM_v3/
├── app.py                  # 화면 주소(라우트), 권한 검사, 통계
├── logic.py                # RASS 계산, CAM-ICU 판정, 재평가 일정 ← 판정 규칙은 모두 여기
├── ai.py                   # AI 호출, 인용 검증, 키워드 기반 비교 방식
├── db.py                   # DB 구조, 감사 로그, MIMIC 기록 불러오기, (선택) 가상 데이터 생성
├── colab_start.py          # Colab 실행 (Drive 백업, Cloudflare 터널)
├── eval_ai.py              # AI 정확도 평가 스크립트
├── ICU_CAM_v3_Colab.ipynb  # Colab 실행 노트북
├── templates/  static/     # 화면(HTML)과 스타일·스크립트
├── tests/                  # 자동 테스트 (28개)
├── run_local_full.bat      # MIMIC-IV Full 로컬 실행 (승인 사용자 PC 전용)
├── aggregates/             # MIMIC-IV v3.1 집계값(JSON, 숫자만) → MIMIC-IV 분포 화면
└── mimic_tools/            # MIMIC 집계·변환 스크립트
```

---

## 🧪 8. 테스트와 AI 평가

### 자동 테스트

```bash
python -m pytest -q        # 28 passed
```

RASS 게이트, CAM-ICU 공식, 서버 측 판정, 담당 환자 접근 차단, AI 결과 상태 처리 등을 확인합니다.

### AI 정확도 평가

```bash
python eval_ai.py tests/ai_cases.csv           # 키워드 방식 + (키가 있으면) AI
python eval_ai.py tests/ai_cases.csv --no-ai   # 키워드 방식만
```

정답 RASS가 붙은 사례로 **응답률(AI가 점수를 낸 비율), 정확히 일치한 비율, 평균 오차(MAE)** 를 계산하고, 키워드 기반 방식과 비교합니다.

> `tests/ai_cases.csv`는 형식 예시(12건)일 뿐입니다. 의미 있는 성능 평가를 하려면 개발에 쓰지 않은 별도의 사례와, 여러 전문가가 매긴 정답 점수가 필요합니다. 현재 공식 성능 수치는 없습니다.

### 검증 현황

| 검증 | 상태 |
|---|---|
| 기능 테스트 (공식, 게이트, 권한) | ✅ 자동 테스트 28개 통과 · GitHub Actions에서 커밋마다 자동 실행 (위 배지) |
| F3 자동 판정 검증 (MIMIC-IV v3.1) | ✅ 간호사 차팅 LOC 기준 판정과 99.6% (499,647 / 501,621) 일치 |
| AI 성능 평가 | 🔧 스크립트만 구현, 독립 사례 미확보 |
| 의료진 검토 | ⏳ 예정 |
| 실제 임상 데이터 검증 | ❌ 미실시 |
| 외부 보안 점검 | ⏳ 예정 |
| 종이 평가표와 사용성 비교 | ⏳ 예정 — [사용성 평가 계획(SUS)](docs/usability_test.md) |

### 근거의 종류를 구분합니다

| 근거 | 무엇을 보여 주나 | 출처 | 이 프로젝트가 직접 확인? |
|---|---|---|---|
| 도구의 임상 타당도 | CAM-ICU·RASS가 섬망·진정을 정확히 평가한다 | Ely 2001, Sessler 2002 (문헌) | ❌ 문헌 인용 |
| 판정 규칙의 구현 정확성 | 앱이 CAM-ICU 공식을 그대로 계산한다 | 자동 테스트 28개 | ✅ |
| F3 자동 계산의 타당성 | RASS로 F3를 자동 계산해도 간호사 차팅 LOC와 같은 결론 | MIMIC-IV v3.1 실제 기록 501,621건, 99.6% 일치 | ✅ (후향적 데이터) |
| AI 보조의 정확도 | Gemini 참고 RASS가 정답과 얼마나 맞나 | `eval_ai.py` (스크립트) | 🔧 독립 사례 미확보 |
| 사용성·업무 효과 | 기록 시간, 누락 감소 | 사용성 평가(SUS) | ⏳ 예정 |
| 임상 성과 | 환자 예후 개선 | — | ❌ 범위 밖 |

> "공식대로 정확히 계산된다"는 것과 "실제 환자에게 정확하다"는 것은 다른 이야기입니다. 이 프로젝트는 앞의 것만 확인했습니다.

---

## 🔒 9. 개인정보와 보안

**구현된 것**

- 역할(간호사/관리자)별 접근 제한, 담당 환자 외 차단
- 비밀번호 해시 저장, CSRF 방어, 로그인 5회 실패 시 잠금
- HttpOnly·SameSite 쿠키. Secure 쿠키는 Colab 실행 시 자동 적용, 다른 환경에서는 `CAM_ICU_SECURE_COOKIE=1`로 켬
- 주요 활동 감사 로그
- 섬망 판정은 서버에서만 계산
- API 키는 환경변수·Secrets로만 관리

**주의할 것**

- AI 기능을 쓰면 관찰 문장이 **외부 AI 서비스로 전송**됩니다. 이름, 주민번호, 등록번호, 연락처 등은 절대 입력하지 마세요. 주민등록번호·휴대전화·전화번호·이메일 형식은 자동으로 차단하지만, **이름·등록번호 등은 걸러내지 못합니다.**
- 공개 시연 사이트는 기본 시연 계정을 그대로 쓰므로 누구나 관리자 기능을 쓸 수 있습니다. 시연 데이터만 들어 있다는 전제로 운영합니다.
- 이 시스템은 실제 의료기관의 보안·개인정보 보호 기준을 충족한다고 보장하지 않습니다.

**앞으로 할 것**: 개인정보 탐지 범위 확대(이름·등록번호), 마스킹, DB 암호화, 외부 AI 서비스의 데이터 보존 정책 검토, 외부 보안 점검

---

## ⚠️ 10. 사용 범위

- 교육·시연용이며, **인증받은 의료기기가 아닙니다.**
- AI 점수는 참고용이고, 최종 RASS는 간호사가 정합니다.
- 재평가 간격은 시연용 기준입니다.
- 통계 수치는 실제 임상 성능을 뜻하지 않습니다.
- 평가 결과를 실제 환자의 진단·치료에 사용하면 안 됩니다.

---

## 📄 11. 버전 기록

### v3 (현재)

- **MIMIC-IV 분포** 화면 추가: Full 전체 집계값을 모든 사용자·공개 사이트에서 표시
- 데이터셋을 **MIMIC-IV v3.1 (Full)** 실제 ICU 환자 65,366명으로 전환 (BigQuery 추출 → 로컬 변환 → 로컬 실행, 읽기 전용, 통계 출처 필터)
- Demo 데이터와 가상 환자 1만 명 제거 → 평가 시연용 가상 환자 10명(간호사마다 5명)만 생성
- 통계 집계를 SQL로 옮겨 수십만 건에서도 2초 이내로 표시
- README에 AI 역할·작동 방식, 데이터 사용 원칙 추가
- 기본 AI 모델을 `gemini-3.5-flash-lite`로 변경 (응답 시간 비교 결과 반영)
- AI 일시 오류 자동 재시도, 오류별 안내 문구, 추론형 모델 응답 형식 대응
- **CSRF 방어, 로그인 실패 잠금, Secure 쿠키** 적용
- Colab Drive 저장 방식 변경 (로컬 복사 + 2분 주기 백업)
- 파일·DB·Drive 폴더 이름을 v3로 분리해 이전 버전과 섞이지 않게 함
- MIMIC 추출·변환·집계 스크립트(`mimic_tools/`) 추가

### 이전 버전에서 이어지는 기능

6단계 디지털 평가, AI 참고 RASS와 인용 검증, RASS 게이트, 재평가 카운트다운, 근무 인계 요약, 병동별 통계 권한, 감사 로그, AI 정확도 평가 스크립트

---

## 👥 팀원 및 역할 분담

### 박세빈 — 업무 화면·보안·관리자
- 로그인 및 사용자 인증·접근 권한 관리
- CSRF 보호 및 보안 기능 구현
- 간호사 대시보드 및 환자 상세 화면 구현
- 근무 인계 및 마이페이지 구현
- 관리자 페이지 및 사용자·환자 관리 기능 구현
- SQLite 데이터베이스 스키마 설계
- UI/UX 구성

### 김예나 — 평가 엔진·AI
- RASS 표준 평가 절차 및 점수 계산 로직 구현
- CAM-ICU 자동 판정 알고리즘 구현
- RASS 기반 평가 게이트 및 재평가 시점 관리
- 6단계 디지털 평가 화면 구현
- Gemini API 기반 참고 RASS 기능 구현
- AI 응답 검증 및 원문 인용 대조
- AI 판단 보류·개인정보 차단·재시도 기능 구현
- AI 참고 RASS 사례 평가 도구 개발

### 윤나빈 (팀장) — 데이터·통계·배포
- MIMIC-IV v3.1 데이터 추출·변환·적재
- Google BigQuery 기반 임상 데이터 처리
- CAM-ICU F3 자동 판정 일치도 검증
- 가상 환자 데이터 생성
- 병동별 통계 및 임상 데이터 분포 시각화
- Google Colab 및 PythonAnywhere 실행 환경 구축
- GitHub Actions 기반 CI 환경 구축

### 공통 역할
- 시스템 설계 및 기능 기획
- Flask 웹 서버 및 프론트엔드 공동 개발
- 담당 기능별 테스트 및 통합 테스트
- 오류 수정 및 시스템 안정화
- 최종 보고서 작성
- 발표 자료 및 성과 전시회 패널 제작

---

## 📚 12. 참고문헌

1. Ely EW, Inouye SK, Bernard GR, et al. Delirium in mechanically ventilated patients: Validity and reliability of the Confusion Assessment Method for the Intensive Care Unit (CAM-ICU). *JAMA.* 2001;286(21):2703–2710.
2. Sessler CN, Gosnell MS, Grap MJ, et al. The Richmond Agitation-Sedation Scale: Validity and reliability in adult intensive care unit patients. *Am J Respir Crit Care Med.* 2002;166(10):1338–1344.
3. Krewulak KD, Stelfox HT, Leigh JP, et al. Incidence and prevalence of delirium subtypes in an adult ICU: A systematic review and meta-analysis. *Crit Care Med.* 2018;46(12):2029–2035.
4. Ely EW, Shintani A, Truman B, et al. Delirium as a predictor of mortality in mechanically ventilated patients in the intensive care unit. *JAMA.* 2004;291(14):1753–1762.
5. Spronk PE, Riekerk B, Hofhuis J, Rommes JH. Occurrence of delirium is severely underestimated in the ICU during daily care. *Intensive Care Med.* 2009;35(7):1276–1280.
6. Devlin JW, Skrobik Y, Gélinas C, et al. Clinical practice guidelines for the prevention and management of pain, agitation/sedation, delirium, immobility, and sleep disruption in adult patients in the ICU (PADIS). *Crit Care Med.* 2018;46(9):e825–e873.
7. Johnson A, Bulgarelli L, Pollard T, Gow B, Moody B, Horng S, Celi LA, Mark R. MIMIC-IV (version 3.1). PhysioNet. 2024. https://doi.org/10.13026/kpb9-mt58
8. Johnson AEW, Bulgarelli L, Shen L, et al. MIMIC-IV, a freely accessible electronic health record dataset. *Sci Data.* 2023;10:1. https://doi.org/10.1038/s41597-022-01899-x
9. Pollard T, Moody BE, Lehman L, Gow B, Fernandes C, Xie C, Johnson A, Mark RG, Heldt T. PhysioNet as a global platform for biomedical research. *Nature Health.* 2026. https://doi.org/10.1038/s44360-026-00096-z

### 데이터 라이선스

MIMIC-IV는 **PhysioNet Credentialed Health Data License 1.5.0**을 따릅니다. 이 저장소에는 MIMIC 환자 단위 데이터가 없으며, 추출·변환 코드와 집계값만 포함합니다. `tests/fixtures/mimic_sample/`은 가져오기 형식 검증용으로, 공개 데이터인 MIMIC-IV Clinical Database Demo v2.2(ODbL)에서 파생했습니다.

---

**KY CAM-ICU/RASS — 판단은 의료진이, AI는 옆에서 돕는 디지털 섬망 평가 시스템**
