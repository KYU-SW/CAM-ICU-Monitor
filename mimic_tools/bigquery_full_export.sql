-- ============================================================================
-- MIMIC-IV v3.1 → 앱 가져오기용 환자 단위 데이터 추출 (Google BigQuery)
--
-- ⚠️ 결과는 환자 단위 자격 증명 데이터다. 승인받은 본인 PC 에만 저장할 것.
--    GitHub·공개 서버·팀원·외부 AI(ChatGPT, Claude, Gemini 등)로 보내지 말 것.
--
-- 사용법 (쿼리 3개를 하나씩 실행):
--   [A] 환자 표      → 결과 저장 → "CSV(로컬 파일)"          (약 6.5만 행)
--   [B] 평가 기록    → part 0, 1, 2, 3 으로 4번 실행, 각각 CSV(로컬 파일) 저장
--                     (BigQuery 콘솔의 로컬 CSV 저장 한도 10MB 때문에 4개로 나눔)
--   [C] 요약(집계)   → 숫자만 나오는 검증용. 이 결과는 공유해도 됨
--   저장한 CSV 5개를 한 폴더(예: C:\MIMIC_v3.1\bq_export)에 모은 뒤
--   python build_full_import.py "C:\MIMIC_v3.1\bq_export" "C:\MIMIC_v3.1\app_import"
--
-- 판정 규칙은 앱(logic.py)과 같다:
--   최종 RASS = 같은 ICU 체류에서 CAM-ICU 시각 ±2시간 안의 가장 가까운 RASS
--   RASS -4/-5 → 평가 불가, F3 = (RASS ≠ 0), 양성 = F1 AND F2 AND (F3 OR F4)
-- ============================================================================


-- ============================== [A] 환자 표 ==============================
WITH st AS (
  SELECT subject_id, hadm_id, stay_id, intime, outtime
  FROM `physionet-data.mimiciv_3_1_icu.icustays`
),
first_stay AS (
  SELECT * EXCEPT(rn) FROM (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY subject_id ORDER BY intime) AS rn FROM st
  ) WHERE rn = 1
),
bounds AS (
  SELECT subject_id, MIN(intime) AS first_in, MAX(outtime) AS last_out FROM st GROUP BY subject_id
),
sed AS (
  SELECT DISTINCT ie.subject_id
  FROM `physionet-data.mimiciv_3_1_icu.inputevents` ie
  JOIN `physionet-data.mimiciv_3_1_icu.d_items` d USING (itemid)
  WHERE d.linksto = 'inputevents'
    AND REGEXP_CONTAINS(d.label, r'(?i)Propofol|Midazolam|Dexmedetomidine|Lorazepam|Ketamine')
),
dx AS (
  SELECT hadm_id, icd_code, icd_version
  FROM `physionet-data.mimiciv_3_1_hosp.diagnoses_icd` WHERE seq_num = 1
)
SELECT
  f.subject_id,
  LEAST(91, p.anchor_age + EXTRACT(YEAR FROM f.intime) - p.anchor_year) AS age,
  IF(p.gender = 'M', 'M', 'F') AS sex,
  dx.icd_code, dx.icd_version,
  IF(s.subject_id IS NULL, 0, 1) AS sedation,
  ROUND(DATETIME_DIFF(b.first_in, b.last_out, SECOND) / 3600, 3) AS first_in_rel_hours
FROM first_stay f
JOIN `physionet-data.mimiciv_3_1_hosp.patients` p USING (subject_id)
JOIN bounds b USING (subject_id)
LEFT JOIN dx ON dx.hadm_id = f.hadm_id
LEFT JOIN sed s ON s.subject_id = f.subject_id
ORDER BY f.subject_id;


-- ============================== [B] 평가 기록 ==============================
-- 아래 숫자(0)를 0 → 1 → 2 → 3 으로 바꿔 4번 실행하고, 매번 CSV 로 저장
DECLARE part INT64 DEFAULT 0;

WITH items AS (
  SELECT itemid, label, linksto FROM `physionet-data.mimiciv_3_1_icu.d_items`
),
rass_items AS (
  SELECT itemid FROM items
  WHERE linksto = 'chartevents'
    AND REGEXP_CONTAINS(label, r'(?i)Richmond|\bRASS\b')
    AND NOT REGEXP_CONTAINS(label, r'(?i)CAM-?ICU')
    AND NOT REGEXP_CONTAINS(label, r'(?i)^\s*Goal')
),
cam_items AS (
  SELECT itemid,
    CASE
      WHEN REGEXP_CONTAINS(label, r'(?i)MS Change|Mental Status|Acute|Fluctuat') THEN 'F1'
      WHEN REGEXP_CONTAINS(label, r'(?i)Inattention|Attention') THEN 'F2'
      WHEN REGEXP_CONTAINS(label, r'(?i)Disorganized|Thinking') THEN 'F4'
      WHEN REGEXP_CONTAINS(label, r'(?i)LOC|Level of Consciousness|Altered') THEN 'F3'
    END AS feature
  FROM items
  WHERE linksto = 'chartevents' AND REGEXP_CONTAINS(label, r'(?i)CAM-?ICU')
),
r AS (
  SELECT ce.stay_id, ce.charttime,
    CAST(COALESCE(ce.valuenum, SAFE_CAST(REGEXP_EXTRACT(ce.value, r'^\s*([+-]?\d)') AS FLOAT64)) AS INT64) AS rass
  FROM `physionet-data.mimiciv_3_1_icu.chartevents` ce
  JOIN rass_items USING (itemid)
  WHERE MOD(ce.stay_id, 4) = part
),
r_ok AS (SELECT * FROM r WHERE rass BETWEEN -5 AND 4),
c AS (
  SELECT ce.subject_id, ce.stay_id, ce.charttime, ci.feature,
    CASE
      WHEN REGEXP_CONTAINS(CAST(ce.value AS STRING), r"(?i)unable|UTA|not assess|cannot|can't|dementia|language barrier") THEN 'UTA'
      WHEN REGEXP_CONTAINS(CAST(ce.value AS STRING), r'(?i)^\s*(yes|y|positive|pos|present|true|1)\b') THEN 'Y'
      WHEN REGEXP_CONTAINS(CAST(ce.value AS STRING), r'(?i)^\s*(no|n|negative|neg|absent|false|0)\b') THEN 'N'
    END AS flag
  FROM `physionet-data.mimiciv_3_1_icu.chartevents` ce
  JOIN cam_items ci USING (itemid)
  WHERE ci.feature IS NOT NULL AND MOD(ce.stay_id, 4) = part
),
p AS (
  SELECT subject_id, stay_id, charttime,
    CASE WHEN COUNTIF(feature='F1' AND flag='UTA')>0 THEN 'UTA' WHEN COUNTIF(feature='F1' AND flag='Y')>0 THEN 'Y' WHEN COUNTIF(feature='F1' AND flag='N')>0 THEN 'N' END AS f1,
    CASE WHEN COUNTIF(feature='F2' AND flag='UTA')>0 THEN 'UTA' WHEN COUNTIF(feature='F2' AND flag='Y')>0 THEN 'Y' WHEN COUNTIF(feature='F2' AND flag='N')>0 THEN 'N' END AS f2,
    CASE WHEN COUNTIF(feature='F4' AND flag='UTA')>0 THEN 'UTA' WHEN COUNTIF(feature='F4' AND flag='Y')>0 THEN 'Y' WHEN COUNTIF(feature='F4' AND flag='N')>0 THEN 'N' END AS f4
  FROM c GROUP BY subject_id, stay_id, charttime
),
paired AS (  -- 같은 체류에서 ±2시간 안의 가장 가까운 RASS
  SELECT * EXCEPT(rn) FROM (
    SELECT p.*, r_ok.rass,
      ROW_NUMBER() OVER (PARTITION BY p.stay_id, p.charttime
                         ORDER BY ABS(DATETIME_DIFF(r_ok.charttime, p.charttime, SECOND))) AS rn
    FROM p JOIN r_ok
      ON r_ok.stay_id = p.stay_id
     AND ABS(DATETIME_DIFF(r_ok.charttime, p.charttime, SECOND)) <= 7200
  ) WHERE rn = 1
),
judged AS (
  SELECT *,
    CASE
      WHEN rass <= -4 THEN 'UNASSESSABLE'
      WHEN f1 = 'UTA' OR f2 = 'UTA' THEN 'UNASSESSABLE'
      WHEN f1 = 'N' OR f2 = 'N' THEN 'NEGATIVE'
      WHEN f1 = 'Y' AND f2 = 'Y' AND (rass != 0 OR f4 = 'Y') THEN 'POSITIVE'
      WHEN f1 = 'Y' AND f2 = 'Y' AND f4 = 'N' THEN 'NEGATIVE'
      WHEN f1 = 'Y' AND f2 = 'Y' AND f4 = 'UTA' THEN 'UNASSESSABLE'
    END AS cam_result
  FROM paired
),
last_out AS (
  SELECT subject_id, MAX(outtime) AS last_out
  FROM `physionet-data.mimiciv_3_1_icu.icustays` GROUP BY subject_id
)
SELECT
  j.subject_id, j.stay_id,
  ROUND(DATETIME_DIFF(j.charttime, l.last_out, SECOND) / 3600, 3) AS rel_hours,
  j.rass AS final_rass,
  CASE j.f1 WHEN 'Y' THEN 1 WHEN 'N' THEN 0 END AS f1,
  CASE j.f2 WHEN 'Y' THEN 1 WHEN 'N' THEN 0 END AS f2,
  IF(j.rass <= -4 OR j.f1 = 'UTA' OR j.f2 = 'UTA', NULL, IF(j.rass != 0, 1, 0)) AS f3,
  CASE j.f4 WHEN 'Y' THEN 1 WHEN 'N' THEN 0 END AS f4,
  j.cam_result
FROM judged j JOIN last_out l USING (subject_id)
WHERE j.cam_result IS NOT NULL
ORDER BY j.subject_id, rel_hours;


-- ============================== [C] 요약 (집계값, 검증용) ==============================
-- F3 자동 판정(RASS≠0)과 간호사 차팅 LOC 기반 판정의 일치율도 함께 계산
WITH items AS (
  SELECT itemid, label, linksto FROM `physionet-data.mimiciv_3_1_icu.d_items`
),
rass_items AS (
  SELECT itemid FROM items
  WHERE linksto = 'chartevents' AND REGEXP_CONTAINS(label, r'(?i)Richmond|\bRASS\b')
    AND NOT REGEXP_CONTAINS(label, r'(?i)CAM-?ICU') AND NOT REGEXP_CONTAINS(label, r'(?i)^\s*Goal')
),
cam_items AS (
  SELECT itemid,
    CASE
      WHEN REGEXP_CONTAINS(label, r'(?i)MS Change|Mental Status|Acute|Fluctuat') THEN 'F1'
      WHEN REGEXP_CONTAINS(label, r'(?i)Inattention|Attention') THEN 'F2'
      WHEN REGEXP_CONTAINS(label, r'(?i)Disorganized|Thinking') THEN 'F4'
      WHEN REGEXP_CONTAINS(label, r'(?i)LOC|Level of Consciousness|Altered') THEN 'F3'
    END AS feature
  FROM items WHERE linksto = 'chartevents' AND REGEXP_CONTAINS(label, r'(?i)CAM-?ICU')
),
r_ok AS (
  SELECT * FROM (
    SELECT ce.stay_id, ce.charttime,
      CAST(COALESCE(ce.valuenum, SAFE_CAST(REGEXP_EXTRACT(ce.value, r'^\s*([+-]?\d)') AS FLOAT64)) AS INT64) AS rass
    FROM `physionet-data.mimiciv_3_1_icu.chartevents` ce JOIN rass_items USING (itemid)
  ) WHERE rass BETWEEN -5 AND 4
),
c AS (
  SELECT ce.stay_id, ce.charttime, ci.feature,
    CASE
      WHEN REGEXP_CONTAINS(CAST(ce.value AS STRING), r"(?i)unable|UTA|not assess|cannot|can't|dementia|language barrier") THEN 'UTA'
      WHEN REGEXP_CONTAINS(CAST(ce.value AS STRING), r'(?i)^\s*(yes|y|positive|pos|present|true|1)\b') THEN 'Y'
      WHEN REGEXP_CONTAINS(CAST(ce.value AS STRING), r'(?i)^\s*(no|n|negative|neg|absent|false|0)\b') THEN 'N'
    END AS flag
  FROM `physionet-data.mimiciv_3_1_icu.chartevents` ce JOIN cam_items ci USING (itemid)
  WHERE ci.feature IS NOT NULL
),
p AS (
  SELECT stay_id, charttime,
    CASE WHEN COUNTIF(feature='F1' AND flag='UTA')>0 THEN 'UTA' WHEN COUNTIF(feature='F1' AND flag='Y')>0 THEN 'Y' WHEN COUNTIF(feature='F1' AND flag='N')>0 THEN 'N' END AS f1,
    CASE WHEN COUNTIF(feature='F2' AND flag='UTA')>0 THEN 'UTA' WHEN COUNTIF(feature='F2' AND flag='Y')>0 THEN 'Y' WHEN COUNTIF(feature='F2' AND flag='N')>0 THEN 'N' END AS f2,
    CASE WHEN COUNTIF(feature='F3' AND flag='UTA')>0 THEN 'UTA' WHEN COUNTIF(feature='F3' AND flag='Y')>0 THEN 'Y' WHEN COUNTIF(feature='F3' AND flag='N')>0 THEN 'N' END AS f3c,
    CASE WHEN COUNTIF(feature='F4' AND flag='UTA')>0 THEN 'UTA' WHEN COUNTIF(feature='F4' AND flag='Y')>0 THEN 'Y' WHEN COUNTIF(feature='F4' AND flag='N')>0 THEN 'N' END AS f4
  FROM c GROUP BY stay_id, charttime
),
paired AS (
  SELECT * EXCEPT(rn) FROM (
    SELECT p.*, r_ok.rass,
      ROW_NUMBER() OVER (PARTITION BY p.stay_id, p.charttime
                         ORDER BY ABS(DATETIME_DIFF(r_ok.charttime, p.charttime, SECOND))) AS rn
    FROM p JOIN r_ok ON r_ok.stay_id = p.stay_id
     AND ABS(DATETIME_DIFF(r_ok.charttime, p.charttime, SECOND)) <= 7200
  ) WHERE rn = 1
),
judged AS (
  SELECT *,
    CASE
      WHEN rass <= -4 THEN 'UNASSESSABLE'
      WHEN f1 = 'UTA' OR f2 = 'UTA' THEN 'UNASSESSABLE'
      WHEN f1 = 'N' OR f2 = 'N' THEN 'NEGATIVE'
      WHEN f1 = 'Y' AND f2 = 'Y' AND (rass != 0 OR f4 = 'Y') THEN 'POSITIVE'
      WHEN f1 = 'Y' AND f2 = 'Y' AND f4 = 'N' THEN 'NEGATIVE'
      WHEN f1 = 'Y' AND f2 = 'Y' AND f4 = 'UTA' THEN 'UNASSESSABLE'
    END AS app_result,
    CASE
      WHEN f1 = 'UTA' OR f2 = 'UTA' THEN 'UNASSESSABLE'
      WHEN f1 = 'N' OR f2 = 'N' THEN 'NEGATIVE'
      WHEN f1 = 'Y' AND f2 = 'Y' AND (f3c = 'Y' OR f4 = 'Y') THEN 'POSITIVE'
      WHEN f1 = 'Y' AND f2 = 'Y' AND f3c = 'N' AND f4 = 'N' THEN 'NEGATIVE'
    END AS charted_result
  FROM paired
)
SELECT
  (SELECT COUNT(*) FROM p) AS cam_timepoints,
  COUNTIF(app_result IS NOT NULL) AS exported_assessments,
  COUNT(DISTINCT IF(app_result IS NOT NULL, stay_id, NULL)) AS stays,
  COUNTIF(app_result = 'POSITIVE') AS positive,
  COUNTIF(app_result = 'NEGATIVE') AS negative,
  COUNTIF(app_result = 'UNASSESSABLE') AS unassessable,
  COUNTIF(app_result IS NOT NULL AND charted_result IS NOT NULL) AS compared_with_charted_loc,
  COUNTIF(app_result IS NOT NULL AND charted_result IS NOT NULL AND app_result = charted_result) AS agree_with_charted_loc
FROM judged;
