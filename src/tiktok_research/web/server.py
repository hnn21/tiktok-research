import socket
import threading
import time
import webbrowser
from pathlib import Path

import httpx
import uvicorn

from tiktok_research.web.app import APP_ID, create_app
from tiktok_research.web.auto import watch

HOST, PORT = "127.0.0.1", 8000


def is_ours(port: int) -> bool:
    try:
        response = httpx.get(f"http://{HOST}:{port}/suc-khoe", timeout=2, trust_env=False)
        return response.json().get("app") == APP_ID
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


def is_busy(port: int) -> bool:
    try:
        socket.create_connection((HOST, port), timeout=1).close()
        return True
    except OSError:
        return False


def _open_when_ready(url: str, port: int) -> None:
    for _ in range(60):
        if is_ours(port):
            webbrowser.open(url)
            return
        time.sleep(0.5)


def serve(root: Path, port: int = PORT, open_browser: bool = True) -> int:
    url = f"http://{HOST}:{port}"  # Tên localhost chậm vài giây trên máy ưu tiên IPv6.
    if is_busy(port):
        if not is_ours(port):
            raise RuntimeError(f"Cổng {port} đang được phần mềm khác dùng. Hãy đóng phần mềm đó")
        print(f"App đang chạy sẵn tại {url}")
        if open_browser:
            webbrowser.open(url)
        return 0
    app = create_app(root)
    threading.Thread(target=watch, args=(app,), daemon=True).start()
    if open_browser:
        threading.Thread(target=_open_when_ready, args=(url, port), daemon=True).start()
    print(f"TikTok Research đang mở tại {url}")
    print("Giữ cửa sổ này mở khi dùng app. Đóng cửa sổ sẽ ngắt lượt quét đang chạy.")
    uvicorn.run(app, host=HOST, port=port, log_level="warning", access_log=False)
    return 0
