# Google Colab 실행 가이드 (v3)

## 가장 빠른 방법

1. [colab.research.google.com](https://colab.research.google.com) → **파일 → 노트북 업로드** → `ICU_CAM_v3_Colab.ipynb`
2. (선택) 왼쪽 🔑 **Secrets** 에 등록하고 *노트북 액세스* 켜기
   | 이름 | 용도 |
   |---|---|
   | `GEMINI_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` | AI 참고 RASS (하나만 있어도 됨) |
   | `AI_PROVIDER`, `AI_MODEL` | 공급자·모델 지정 (선택) |
   | `CAM_ICU_ADMIN_PASSWORD` | 관리자 비밀번호 교체 — **공개 링크 시연 시 필수** |
   | `CAM_ICU_NURSE_PASSWORD` | 새 DB 생성 시 간호사 계정 비밀번호 (선택) |
3. 셀 ①~⑤를 순서대로 실행. ②에서 `ICU_CAM_YNS.zip` 업로드 창이 뜹니다.
4. ⑤ 출력의 `https://….trycloudflare.com` 링크로 접속

## Drive 보존 방식 (이전 버전과 다름)

이전 버전처럼 `CAM_ICU_DB_PATH`를 Drive 경로로 직접 지정하면 SQLite가 Drive 파일 시스템 위에서 동작해 **잠금 오류나 DB 손상**이 생길 수 있습니다.

이번 버전은 이렇게 처리합니다.

- 시작할 때 Drive의 `cam_icu_v3.db`를 `/content/cam_icu_data/`로 복사해서 사용합니다.
- 2분마다 SQLite backup API로 Drive에 다시 저장하고, 셀을 중지(■)할 때도 한 번 더 저장합니다.
- 런타임이 강제로 끊기면 **마지막 동기화 이후 최대 2분치 데이터**를 잃을 수 있습니다.
- `CAM_ICU_DB_PATH`에 Drive 경로를 넣어도 위 동기화 방식으로 자동 전환됩니다.

## 자주 생기는 문제

| 증상 | 해결 |
|---|---|
| 링크가 `Colab 프록시`로 나옴 | cloudflared 다운로드나 터널 생성에 실패한 경우입니다. 프록시 링크는 본인 브라우저에서만 열리므로 다른 사람에게 시연하려면 셀을 다시 실행하세요. |
| `포트 5000 사용 중 → 5001` | 이전 실행이 남아 있는 상태입니다. **런타임 → 세션 다시 시작** 후 실행하면 깔끔합니다. |
| 로그인 후 바로 로그아웃됨 | `http://`로 접속하면 Secure 쿠키가 거부됩니다. 반드시 출력된 `https://` 링크로 접속하세요. |
| 로그인 5회 실패 후 잠김 | 5분 후 다시 시도하세요. 공개 링크에서의 무작위 대입을 막기 위한 장치입니다. |
| AI가 `UNAVAILABLE` | 키 미등록, Secrets 노트북 액세스 꺼짐, 모델명 오류 또는 할당량 초과입니다. 오류 HTTP 코드가 함께 표시됩니다. |
| 가상 데이터를 다시 만들고 싶음 | ① 설정에서 `RESET_DB` 체크 후 ⑤ 재실행 (Drive의 DB도 삭제됨) |

## 로컬 실행

```bash
python -m pip install -r requirements.txt
python app.py                 # http://127.0.0.1:5000
python -m pytest -q           # 테스트
```
