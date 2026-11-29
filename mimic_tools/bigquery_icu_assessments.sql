-- ============================================================================
-- MIMIC-IV v3.1 icu 모듈: RASS · CAM-ICU · ICU 진정제 분포 집계 (Google BigQuery)
-- extract_icu_assessments.py 와 같은 규칙. 결과는 건수(집계값)만 나오며 환자 단위 행은 없다.
-- 사용법: BigQuery 콘솔(PhysioNet 에 등록한 Google 계정)에 붙여넣고 실행 → 결과 표(section, name, value) 저장
-- 2026-11-29 실행 결과는 db.py 의 P_UNASSESSABLE / P_POSITIVE / RASS_W_* 에 반영됨.
-- ============================================================================
WITH
items AS (
  SELECT itemid, label, linksto FROM `physionet-data.mimiciv_3_1_icu.d_items`
),
rass_items AS (
  SELECT itemid, label FROM items
  WHERE linksto = 'chartevents'
    AND REGEXP_CONTAINS(label, r'(?i)Richmond|\bRASS\b')
    AND NOT REGEXP_CONTAINS(label, r'(?i)CAM-?ICU')
    AND NOT REGEXP_CONTAINS(label, r'(?i)^\s*Goal')
),
cam_items AS (
  SELECT itemid, label,
    CASE
      WHEN REGEXP_CONTAINS(label, r'(?i)MS Change|Mental Status|Acute|Fluctuat') THEN 'F1'
      WHEN REGEXP_CONTAINS(label, r'(?i)Inattention|Attention') THEN 'F2'
      WHEN REGEXP_CONTAINS(label, r'(?i)Disorganized|Thinking') THEN 'F4'
      WHEN REGEXP_CONTAINS(label, r'(?i)LOC|Level of Consciousness|Altered') THEN 'F3'
    END AS feature
  FROM items
  WHERE linksto = 'chartevents' AND REGEXP_CONTAINS(label, r'(?i)CAM-?ICU')
),
stays AS (
  SELECT COUNT(DISTINCT stay_id) AS n_stays, COUNT(DISTINCT subject_id) AS n_pts
  FROM `physionet-data.mimiciv_3_1_icu.icustays`
),
r AS (
  SELECT ce.stay_id,
    CAST(COALESCE(ce.valuenum, SAFE_CAST(REGEXP_EXTRACT(ce.value, r'^\s*([+-]?\d)') AS FLOAT64)) AS INT64) AS rass
  FROM `physionet-data.mimiciv_3_1_icu.chartevents` ce
  JOIN rass_items USING (itemid)
),
r_ok AS (SELECT * FROM r WHERE rass BETWEEN -5 AND 4),
c AS (
  SELECT ce.stay_id, ce.charttime, ci.feature,
    CASE
      WHEN REGEXP_CONTAINS(CAST(ce.value AS STRING), r"(?i)unable|UTA|not assess|cannot|can't|dementia|language barrier") THEN 'UTA'
      WHEN REGEXP_CONTAINS(CAST(ce.value AS STRING), r'(?i)^\s*(yes|y|positive|pos|present|true|1)\b') THEN 'Y'
      WHEN REGEXP_CONTAINS(CAST(ce.value AS STRING), r'(?i)^\s*(no|n|negative|neg|absent|false|0)\b') THEN 'N'
    END AS flag
  FROM `physionet-data.mimiciv_3_1_icu.chartevents` ce
  JOIN cam_items ci USING (itemid)
  WHERE ci.feature IS NOT NULL
),
p AS (
  SELECT stay_id, charttime,
    CASE WHEN COUNTIF(feature='F1' AND flag='UTA')>0 THEN 'UTA' WHEN COUNTIF(feature='F1' AND flag='Y')>0 THEN 'Y' WHEN COUNTIF(feature='F1' AND flag='N')>0 THEN 'N' END AS f1,
    CASE WHEN COUNTIF(feature='F2' AND flag='UTA')>0 THEN 'UTA' WHEN COUNTIF(feature='F2' AND flag='Y')>0 THEN 'Y' WHEN COUNTIF(feature='F2' AND flag='N')>0 THEN 'N' END AS f2,
    CASE WHEN COUNTIF(feature='F3' AND flag='UTA')>0 THEN 'UTA' WHEN COUNTIF(feature='F3' AND flag='Y')>0 THEN 'Y' WHEN COUNTIF(feature='F3' AND flag='N')>0 THEN 'N' END AS f3,
    CASE WHEN COUNTIF(feature='F4' AND flag='UTA')>0 THEN 'UTA' WHEN COUNTIF(feature='F4' AND flag='Y')>0 THEN 'Y' WHEN COUNTIF(feature='F4' AND flag='N')>0 THEN 'N' END AS f4
  FROM c GROUP BY stay_id, charttime
),
j AS (
  SELECT stay_id,
    CASE
      WHEN f1='UTA' OR f2='UTA' THEN 'UNASSESSABLE'
      WHEN f1='N' OR f2='N' THEN 'NEGATIVE'
      WHEN f1='Y' AND f2='Y' AND (f3='Y' OR f4='Y') THEN 'POSITIVE'
      WHEN f1='Y' AND f2='Y' AND f3='N' AND f4='N' THEN 'NEGATIVE'
      WHEN f1='Y' AND f2='Y' AND f3='N' AND f4='UTA' THEN 'UNASSESSABLE'
    END AS result
  FROM p
),
sed AS (
  SELECT itemid, label FROM items
  WHERE linksto = 'inputevents'
    AND REGEXP_CONTAINS(label, r'(?i)Propofol|Midazolam|Dexmedetomidine|Lorazepam|Ketamine')
),
ie AS (
  SELECT ie.stay_id, sed.label
  FROM `physionet-data.mimiciv_3_1_icu.inputevents` ie JOIN sed USING (itemid)
)

SELECT '1_항목' AS section, CONCAT('RASS ', CAST(itemid AS STRING)) AS name, label AS value FROM rass_items
UNION ALL SELECT '1_항목', CONCAT('CAM ', feature, ' ', CAST(itemid AS STRING)), label FROM cam_items
UNION ALL SELECT '2_규모', 'icu_stays', CAST(n_stays AS STRING) FROM stays
UNION ALL SELECT '2_규모', 'icu_patients', CAST(n_pts AS STRING) FROM stays
UNION ALL SELECT '3_RASS', CONCAT('rass ', FORMAT('%+d', rass)), CAST(COUNT(*) AS STRING) FROM r_ok GROUP BY rass
UNION ALL SELECT '3_RASS', 'stays_with_rass', CAST(COUNT(DISTINCT stay_id) AS STRING) FROM r_ok
UNION ALL SELECT '4_CAM', 'assessments', CAST(COUNTIF(result IS NOT NULL) AS STRING) FROM j
UNION ALL SELECT '4_CAM', 'positive', CAST(COUNTIF(result='POSITIVE') AS STRING) FROM j
UNION ALL SELECT '4_CAM', 'negative', CAST(COUNTIF(result='NEGATIVE') AS STRING) FROM j
UNION ALL SELECT '4_CAM', 'unassessable', CAST(COUNTIF(result='UNASSESSABLE') AS STRING) FROM j
UNION ALL SELECT '4_CAM', 'stays_with_cam', CAST(COUNT(DISTINCT IF(result IS NOT NULL, stay_id, NULL)) AS STRING) FROM j
UNION ALL SELECT '4_CAM', 'stays_ever_positive', CAST(COUNT(DISTINCT IF(result='POSITIVE', stay_id, NULL)) AS STRING) FROM j
UNION ALL SELECT '5_진정제', 'stays_any_sedative', CAST(COUNT(DISTINCT stay_id) AS STRING) FROM ie
UNION ALL SELECT '5_진정제', 'propofol', CAST(COUNT(DISTINCT IF(REGEXP_CONTAINS(label, r'(?i)Propofol'), stay_id, NULL)) AS STRING) FROM ie
UNION ALL SELECT '5_진정제', 'midazolam', CAST(COUNT(DISTINCT IF(REGEXP_CONTAINS(label, r'(?i)Midazolam'), stay_id, NULL)) AS STRING) FROM ie
UNION ALL SELECT '5_진정제', 'dexmedetomidine', CAST(COUNT(DISTINCT IF(REGEXP_CONTAINS(label, r'(?i)Dexmedetomidine'), stay_id, NULL)) AS STRING) FROM ie
UNION ALL SELECT '5_진정제', 'lorazepam', CAST(COUNT(DISTINCT IF(REGEXP_CONTAINS(label, r'(?i)Lorazepam'), stay_id, NULL)) AS STRING) FROM ie
UNION ALL SELECT '5_진정제', 'ketamine', CAST(COUNT(DISTINCT IF(REGEXP_CONTAINS(label, r'(?i)Ketamine'), stay_id, NULL)) AS STRING) FROM ie
ORDER BY section, name;
