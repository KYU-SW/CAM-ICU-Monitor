"""Google Colab 실행 스크립트 — KY CAM-ICU/RASS v3.

노트북 셀에서:
    import colab_start; colab_start.main()

하는 일
1. Colab Secrets(🔑)에서 API 키·관리자 비밀번호를 읽어 환경변수로 설정
2. Google Drive 보존 모드: Drive 의 DB 를 로컬(/content)로 복사해 사용하고,
   주기적으로 SQLite backup API 로 Drive 에 되돌려 저장
   (SQLite 파일을 Drive FUSE 위에서 직접 쓰면 잠금 오류·손상 위험이 있음)
3. Flask 서버를 백그라운드 스레드로 실행 (사용 중인 포트는 자동 회피)
4. Cloudflare Quick Tunnel 공개 링크 생성, 실패 시 Colab 프록시 링크로 대체
5. 셀을 중지(■)하면 Drive 에 마지막으로 저장하고 종료
"""
from __future__ import annotations

import atexit
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

LOCAL_DIR = "/content/cam_icu_data" if os.path.isdir("/content") else os.path.join(HERE, "data")
DB_NAME = "cam_icu_v3.db"
CLOUDFLARED = "/content/cloudflared" if os.path.isdir("/content") else os.path.join(HERE, "cloudflared")
CLOUDFLARED_URL = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
SECRET_NAMES = ["GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AI_PROVIDER", "AI_MODEL",
                "CAM_ICU_ADMIN_PASSWORD", "CAM_ICU_NURSE_PASSWORD", "SECRET_KEY"]

_state = {"drive_db": None, "local_db": None, "proc": None, "server": None, "stop": None}


def log(msg):
    print(f"[ICU_CAM v3] {msg}", flush=True)


def in_colab() -> bool:
    try:
        import google.colab  # noqa: F401
        return True
    except ImportError:
        return False


def load_colab_secrets():
    try:
        from google.colab import userdata
    except ImportError:
        return
    found = []
    for name in SECRET_NAMES:
        if os.environ.get(name):
            continue
        try:
            v = userdata.get(name)
        except Exception:  # 없거나 노트북 접근 미허용
            v = None
        if v:
            os.environ[name] = v
            found.append(name)
    if found:
        log("Colab Secrets 적용: " + ", ".join(found))


# ---------------- Drive 보존 ----------------

def backup_sqlite(src: str, dst: str):
    tmp = dst + ".tmp"
    s = sqlite3.connect(src, timeout=30)
    d = sqlite3.connect(tmp)
    with d:
        s.backup(d)
    s.close()
    d.close()
    os.replace(tmp, dst)


def setup_storage(drive_dir: str | None):
    os.makedirs(LOCAL_DIR, exist_ok=True)
    local_db = os.path.join(LOCAL_DIR, DB_NAME)
    # 이전 버전 방식으로 CAM_ICU_DB_PATH 를 Drive 경로로 준 경우도 동기화 모드로 전환
    env_path = os.environ.get("CAM_ICU_DB_PATH", "")
    if not drive_dir and env_path.startswith("/content/drive/"):
        drive_dir = os.path.dirname(env_path)
    if drive_dir:
        if not os.path.isdir("/content/drive/MyDrive") and in_colab():
            from google.colab import drive
            drive.mount("/content/drive")
        os.makedirs(drive_dir, exist_ok=True)
        drive_db = os.path.join(drive_dir, DB_NAME)
        if os.path.exists(drive_db):
            backup_sqlite(drive_db, local_db)
            log(f"Drive DB 불러옴: {drive_db}")
        else:
            log(f"Drive 에 DB 가 없어 새로 생성 후 저장합니다: {drive_db}")
        _state["drive_db"] = drive_db
    else:
        log("Drive 보존 미사용 — 런타임이 끝나면 데이터가 사라집니다.")
    os.environ["CAM_ICU_DB_PATH"] = local_db
    _state["local_db"] = local_db


def sync_to_drive(reason=""):
    if _state["drive_db"] and _state["local_db"] and os.path.exists(_state["local_db"]):
        try:
            backup_sqlite(_state["local_db"], _state["drive_db"])
            log(f"Drive 저장 완료{(' (' + reason + ')') if reason else ''} · {time.strftime('%H:%M:%S')}")
        except Exception as e:  # noqa: BLE001
            log(f"Drive 저장 실패: {e}")


def _sync_loop(interval, stop):
    # stop 이벤트가 설정되면 종료 (셀 중지 후 스레드가 남지 않도록)
    while not stop.wait(interval):
        sync_to_drive()


# ---------------- 서버 ----------------

def vendor_chartjs():
    """Chart.js 를 static/vendor 에 받아 두어 접속자 네트워크가 CDN 을 막아도 차트가 보이게 함."""
    dst = os.path.join(HERE, "static", "vendor", "chart.umd.min.js")
    if os.path.exists(dst):
        return
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        urllib.request.urlretrieve("https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js", dst)
    except Exception as e:  # noqa: BLE001
        log(f"Chart.js 로컬 저장 실패(CDN 으로 대체): {e}")


def port_free(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def start_server(port):
    from werkzeug.serving import make_server
    import importlib
    import app as appmod
    importlib.reload(appmod)
    flask_app = appmod.create_app()
    server = make_server("127.0.0.1", port, flask_app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _state["server"] = server
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1)
            return
        except Exception:  # noqa: BLE001
            time.sleep(0.2)
    raise RuntimeError("Flask 서버가 시작되지 않았습니다.")


def start_cloudflared(port, timeout=40):
    if not os.path.exists(CLOUDFLARED):
        log("cloudflared 다운로드 중…")
        urllib.request.urlretrieve(CLOUDFLARED_URL, CLOUDFLARED)
        os.chmod(CLOUDFLARED, 0o755)
    proc = subprocess.Popen([CLOUDFLARED, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    _state["proc"] = proc
    url = None
    t0 = time.time()
    pat = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
    while time.time() - t0 < timeout:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                break
            continue
        m = pat.search(line)
        if m:
            url = m.group(0)
            break
    # 버퍼가 차서 cloudflared 가 멈추지 않도록 계속 비움
    threading.Thread(target=lambda: [None for _ in proc.stdout], daemon=True).start()
    return url


def colab_proxy_url(port):
    try:
        from google.colab.output import eval_js
        return eval_js(f"google.colab.kernel.proxyPort({port})")
    except Exception:  # noqa: BLE001
        return None


def shutdown():
    if _state["stop"]:
        _state["stop"].set()
        _state["stop"] = None
    elif _state["server"] is None:
        return  # 이미 종료됨 (atexit 중복 호출 방지)
    sync_to_drive("종료")
    if _state["proc"] and _state["proc"].poll() is None:
        _state["proc"].terminate()
    if _state["server"]:
        _state["server"].shutdown()
        _state["server"] = None


def main(drive_dir: str | None = None, use_tunnel: bool = True, port: int = 5000,
         sync_minutes: float = 2, block: bool = True):
    """drive_dir 예: '/content/drive/MyDrive/KY_CAM_ICU'"""
    os.chdir(HERE)
    load_colab_secrets()
    drive_dir = drive_dir or os.environ.get("CAM_ICU_DRIVE_DIR")
    setup_storage(drive_dir)
    if in_colab():  # 터널·프록시 모두 HTTPS 이므로 Secure 쿠키 사용
        os.environ.setdefault("CAM_ICU_SECURE_COOKIE", "1")

    import ai
    prov, model = ai.configured_provider()
    log(f"AI: {prov} · {model}" if prov else "AI 키 없음 — AI 참고 기능 없이 기본 평가만 동작합니다.")

    while not port_free(port):
        log(f"포트 {port} 사용 중(이전 실행이 남아 있을 수 있음) → {port + 1} 시도")
        port += 1
    vendor_chartjs()
    t0 = time.time()
    log("DB 준비 및 서버 시작 (최초 실행 시 가상 데이터 생성) …")
    start_server(port)
    log(f"서버 시작 완료 ({time.time() - t0:.1f}s) · 내부 주소 http://127.0.0.1:{port}")
    if _state["drive_db"]:
        sync_to_drive("초기")
        _state["stop"] = threading.Event()
        threading.Thread(target=_sync_loop, args=(sync_minutes * 60, _state["stop"]), daemon=True).start()
    atexit.register(shutdown)

    url = None
    if use_tunnel:
        try:
            url = start_cloudflared(port)
        except Exception as e:  # noqa: BLE001
            log(f"cloudflared 실패: {e}")
    if url:
        print("\n" + "=" * 64)
        print(f"  🌐 접속 링크 (Cloudflare): {url}")
        print("=" * 64)
        if not os.environ.get("CAM_ICU_ADMIN_PASSWORD"):
            print("  ⚠ 공개 링크입니다. 기본 관리자 비밀번호(admin1234)를 쓰고 있습니다.\n"
                  "    Colab Secrets 에 CAM_ICU_ADMIN_PASSWORD 를 등록하면 자동 교체됩니다.")
    else:
        purl = colab_proxy_url(port)
        print("\n" + "=" * 64)
        print(f"  🌐 접속 링크 (Colab 프록시): {purl or '생성 실패'}")
        print("  (Colab 에 로그인한 본인 브라우저에서만 열립니다)")
        print("=" * 64)
    print("  시연 계정: admin / nurse01 / nurse02 — 셀을 중지(■)하면 서버가 종료됩니다.\n")

    if not block:
        return url
    try:
        while True:
            time.sleep(1)
            if _state["proc"] and _state["proc"].poll() is not None and url:
                log("Cloudflare 터널이 종료되었습니다. 셀을 다시 실행하세요.")
                break
    except KeyboardInterrupt:
        log("중지 요청")
    finally:
        shutdown()
        log("종료 완료")


if __name__ == "__main__":
    main()
