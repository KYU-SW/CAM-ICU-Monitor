@echo off
REM ================================================================
REM  KY CAM-ICU - MIMIC-IV Full local run (credentialed user's PC only)
REM  Data and DB stay outside this folder (C:\MIMIC_v3.1\...)
REM  Browser: http://127.0.0.1:5000  (this PC only)
REM ================================================================
set CAM_ICU_MIMIC_DIR=C:\MIMIC_v3.1\app_import
set CAM_ICU_DB_PATH=C:\MIMIC_v3.1\app_db\cam_icu_full.db
set CAM_ICU_MIMIC_LABEL=MIMIC-IV v3.1
set HOST=127.0.0.1
set AI_MODEL=gemini-3.5-flash-lite
REM Optional AI key: remove REM below and put your key
REM set GEMINI_API_KEY=YOUR_KEY

cd /d "%~dp0"
if not exist "%CAM_ICU_MIMIC_DIR%\mimic_patients.csv" (
  echo [ERROR] %CAM_ICU_MIMIC_DIR%\mimic_patients.csv not found. Run mimic_tools\build_full_import.py first.
  pause
  exit /b 1
)
echo First run imports MIMIC records - please wait 1-3 minutes...
echo (If Flask is missing: python -m pip install -r requirements.txt)
python app.py
echo.
echo Server stopped. If you see an error above, copy it.
pause
