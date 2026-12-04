"""Máy chủ MCP (stdio) cho Youtube Suite AI — bản của Trương Thế Anh.

MCP (Model Context Protocol — giao thức để Claude gọi một chương trình như công cụ gốc).
Máy chủ này rất mỏng: mỗi công cụ là một lần gọi HTTP vào API cục bộ của app
(`app/local_api.py`, mặc định http://127.0.0.1:8772). Không cần cài thư viện nào ngoài Python.

Chạy:  python mcp_server.py           (Claude tự chạy theo .mcp.json)
Biến môi trường tuỳ chọn:
    YTS_API_PORT   cổng API của app (mặc định 8772)
    YTS_API_KEY    khoá API (mặc định: đọc từ data/api_key.txt của app)
    YTS_PYTHON     pythonw.exe dùng để mở app (mặc định: venv C:\\Users\\Admin\\yts-venv nếu có)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent
API_PORT = int(os.environ.get("YTS_API_PORT") or 8772)
API_BASE = f"http://127.0.0.1:{API_PORT}"
PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "youtube-suite", "version": "0.1.0"}

_PATH = {"type": "string", "description": "Đường dẫn tuyệt đối trên máy."}
_SERVICE = {"type": "string", "enum": ["muse", "meta"], "description": "Dịch vụ tạo video."}


def _schema(properties: dict[str, Any] | None = None, required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": properties or {}, "required": required or [], "additionalProperties": False}


# tên công cụ -> (mô tả, schema đầu vào, phương thức HTTP, đường dẫn API)
TOOLS: dict[str, tuple[str, dict[str, Any], str, str]] = {
    "yts_trang_thai": (
        "Tình trạng app Youtube Suite: đang tìm/tải/tạo video hay rảnh, CSV đang nạp, tiến độ, "
        "đăng nhập Envato/Muse/Meta, cài đặt chính. Gọi đầu tiên; nếu báo app chưa chạy thì gọi yts_mo_app.",
        _schema(), "GET", "/trang-thai",
    ),
    "yts_nap_csv": (
        "Nạp CSV yêu cầu footage/ảnh (cột asset_id,item_type,visual_query,min_media_length,max_media_length,"
        "avoid,provider,path). Dòng đã có path sẽ được bỏ qua. Tệp tải về nằm ở thư mục footage/ cạnh CSV "
        "trừ khi truyền export_dir.",
        _schema({"path": _PATH, "export_dir": {**_PATH, "description": "Thư mục lưu tệp tải về (tuỳ chọn)."}}, ["path"]),
        "POST", "/nap-csv",
    ),
    "yts_tim": (
        "Bắt đầu tìm và chọn 1 kết quả cho mỗi dòng CSV đã nạp (Envato/Pexels/Pixabay theo cột provider). "
        "che_do='tiep' chạy tiếp từ kết quả đã lưu, 'lai' chạy lại từ đầu. Chạy nền: theo dõi bằng yts_trang_thai / yts_hang.",
        _schema({"che_do": {"type": "string", "enum": ["tiep", "lai"], "default": "tiep"}}), "POST", "/tim",
    ),
    "yts_tai": (
        "Tải về mọi kết quả đã chọn (Envato cần đã đăng nhập). Khi xong, cột provider/path được ghi ngược vào chính CSV.",
        _schema(), "POST", "/tai",
    ),
    "yts_dung": ("Dừng việc tìm/tải footage đang chạy.", _schema(), "POST", "/dung"),
    "yts_hang": (
        "Từng dòng CSV footage: trạng thái, lỗi, kết quả đã chọn (tiêu đề, link, trạng thái tải) và đường dẫn tệp đã tải.",
        _schema(), "GET", "/hang",
    ),
    "yts_log": (
        "Các dòng log gần nhất của app (mặc định 100).",
        _schema({"n": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 100}}), "GET", "/log",
    ),
    "yts_cai_dat": (
        "Đổi cài đặt không bí mật: auto_download_results, save_downloads_to_database, top_results_per_query, "
        "video_size_limit_enabled, video_max_size_mb, ai_scoring_enabled, ai_thumbnail_scoring_enabled. "
        "API key, proxy, mật khẩu chỉ đổi được trong trang Cài đặt của app.",
        _schema({
            "auto_download_results": {"type": "boolean"},
            "save_downloads_to_database": {"type": "boolean"},
            "top_results_per_query": {"type": "integer"},
            "video_size_limit_enabled": {"type": "boolean"},
            "video_max_size_mb": {"type": "integer"},
            "ai_scoring_enabled": {"type": "boolean"},
            "ai_thumbnail_scoring_enabled": {"type": "boolean"},
        }),
        "POST", "/cai-dat",
    ),
    "yts_video_nap_csv": (
        "Nạp CSV cho khối tạo video AI: các dòng item_type=veo3, visual_query là prompt. Video lưu ở footage/<asset_id>.mp4 cạnh CSV.",
        _schema({"path": _PATH}, ["path"]), "POST", "/video/nap-csv",
    ),
    "yts_video_them_prompt": (
        "Thêm prompt tạo video thẳng vào hàng chờ của trang Meta Muse (không cần CSV; app tự ghi CSV trong thư mục lưu). "
        "chay=true thì chạy luôn. Video ra ở <thư mục lưu>/Task-.../footage/<mã>.mp4; xem bằng yts_video_hang.",
        _schema({
            "prompts": {"type": "array", "items": {"type": "string"}, "minItems": 1},
            "chay": {"type": "boolean", "default": False},
        }, ["prompts"]),
        "POST", "/video/them-prompt",
    ),
    "yts_video_tao": (
        "Bắt đầu tạo video AI cho mọi dòng veo3 chưa có tệp, qua chat muse.ai và/hoặc meta.ai (tự xoay vòng tài khoản). "
        "dich_vu: 'muse', 'meta' hoặc 'ca-hai' (song song); moi_tin: số prompt gộp trong một tin nhắn. "
        "Chạy nền: theo dõi bằng yts_video_hang.",
        _schema({
            "dich_vu": {"type": "string", "enum": ["muse", "meta", "ca-hai"]},
            "moi_tin": {"type": "integer", "minimum": 1},
        }),
        "POST", "/video/tao",
    ),
    "yts_video_dung": ("Dừng tạo video AI.", _schema(), "POST", "/video/dung"),
    "yts_video_hang": (
        "Từng việc tạo video AI: prompt, trạng thái (pending/generating/downloading/done/error), lỗi, đường dẫn tệp.",
        _schema(), "GET", "/video/hang",
    ),
    "yts_tai_khoan": (
        "Danh sách tài khoản Muse và Meta AI (trạng thái, hạn mức, tài khoản đang dùng) và phiên Envato. Không trả cookie.",
        _schema(), "GET", "/tai-khoan",
    ),
    "yts_tai_khoan_them": (
        "Thêm tài khoản. Không truyền tep_cookie: tạo hồ sơ trình duyệt mới, hiện cửa sổ app và mở trang đăng nhập "
        "để NGƯỜI DÙNG tự gõ tài khoản/mật khẩu (không bao giờ tự điền hộ). Có tep_cookie: nạp từ MỘT TỆP cookie trên máy "
        "do người dùng tự xuất (JSON của Cookie-Editor, cookies.txt). "
        "Với dich_vu='envato' thì thay phiên Envato hiện tại. Chỉ truyền đường dẫn tệp — không đọc, không dán nội dung cookie.",
        _schema({
            "dich_vu": {"type": "string", "enum": ["muse", "meta", "envato"]},
            "ten": {"type": "string", "description": "Tên gợi nhớ của tài khoản."},
            "tep_cookie": _PATH,
        }, ["dich_vu"]),
        "POST", "/tai-khoan/them",
    ),
    "yts_tai_khoan_dang_nhap": (
        "Hiện cửa sổ app và mở trang đăng nhập của một tài khoản Muse/Meta đã có để NGƯỜI DÙNG tự đăng nhập "
        "(không bao giờ tự điền hộ). Đăng nhập xong app tự cập nhật trạng thái và quay về trang Tài khoản.",
        _schema({"dich_vu": _SERVICE, "id": {"type": "string"}}, ["dich_vu", "id"]), "POST", "/tai-khoan/dang-nhap",
    ),
    "yts_tai_khoan_chon": (
        "Chuyển sang dùng một tài khoản Muse/Meta theo id (lấy từ yts_tai_khoan).",
        _schema({"dich_vu": _SERVICE, "id": {"type": "string"}}, ["dich_vu", "id"]), "POST", "/tai-khoan/chon",
    ),
    "yts_tai_khoan_kiem_tra": (
        "Đọc lại hạn mức của mọi tài khoản Muse hoặc Meta (mất vài phút; xem kết quả bằng yts_tai_khoan).",
        _schema({"dich_vu": _SERVICE}, ["dich_vu"]), "POST", "/tai-khoan/kiem-tra",
    ),
    "yts_cua_so": (
        "Hiện cửa sổ app (hien=true, khi người dùng cần đăng nhập tay hoặc xem) hoặc cho chạy ngầm (hien=false). "
        "trang='tai-khoan' mở thẳng trang Tài khoản để người dùng thêm / đăng nhập tài khoản.",
        _schema({
            "hien": {"type": "boolean"},
            "trang": {"type": "string", "enum": ["tai-khoan", "api", "tim", "video", "cai-dat"]},
        }, ["hien"]), "POST", "/cua-so",
    ),
    "yts_thoat": ("Đóng app Youtube Suite (bị từ chối nếu app đang tìm/tải/tạo video).", _schema(), "POST", "/thoat"),
}

LOCAL_TOOLS = {
    "yts_mo_app": (
        "Mở app Youtube Suite ở chế độ chạy ngầm (không cửa sổ, có biểu tượng ở khay hệ thống) nếu chưa chạy, "
        "rồi chờ API sẵn sàng. hien=true để mở kèm cửa sổ.",
        _schema({"hien": {"type": "boolean", "default": False}}),
    ),
}


def api_key() -> str:
    """Khoá API của app: đọc lại mỗi lần gọi vì người dùng có thể đổi khoá trong app."""
    key = (os.environ.get("YTS_API_KEY") or "").strip()
    if key:
        return key
    try:
        return (APP_DIR / "data" / "api_key.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def call_api(method: str, path: str, arguments: dict[str, Any], timeout: float = 150.0) -> dict[str, Any]:
    url = API_BASE + path
    data = None
    headers = {"X-API-Key": api_key()}
    if method == "GET":
        if arguments:
            url += "?" + "&".join(f"{key}={value}" for key, value in arguments.items())
    else:
        data = json.dumps(arguments, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    # Bỏ qua proxy hệ thống: đây là cổng trên chính máy này.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode("utf-8"))
        except ValueError:
            return {"ok": False, "loi": f"HTTP {exc.code}"}
    except (urllib.error.URLError, OSError) as exc:
        return {
            "ok": False,
            "app_chua_chay": True,
            "loi": f"Không gọi được app ở {API_BASE} ({exc}). Hãy gọi yts_mo_app để mở app.",
        }


def api_alive() -> bool:
    return bool(call_api("GET", "/trang-thai", {}, timeout=3.0).get("ok"))


def _python_for_app() -> str:
    candidates = [
        os.environ.get("YTS_PYTHON") or "",
        str(APP_DIR / ".venv" / "Scripts" / "pythonw.exe"),
        r"C:\Users\Admin\yts-venv\Scripts\pythonw.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return sys.executable


def open_app(arguments: dict[str, Any]) -> dict[str, Any]:
    show = bool(arguments.get("hien"))
    if api_alive():
        if show:
            return call_api("POST", "/cua-so", {"hien": True})
        return {"ok": True, "ghi_chu": "App đã chạy sẵn.", **call_api("GET", "/trang-thai", {})}
    packaged = APP_DIR / "YoutubeSuiteAI.exe"
    if packaged.is_file():
        command = f'"{packaged}" --api-port {API_PORT}' + ("" if show else " --ngam")
    else:
        command = f'"{_python_for_app()}" "{APP_DIR / "main.py"}" --api-port {API_PORT}' + ("" if show else " --ngam")
    # Tạo tiến trình qua WMI để app không là con của Claude: Claude tắt/khởi động lại thì app vẫn sống.
    script = (
        "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
        "@{ CommandLine = $env:YTS_CMD; CurrentDirectory = $env:YTS_CWD }; "
        "Write-Output \"$($r.ReturnValue) $($r.ProcessId)\""
    )
    env = {**os.environ, "YTS_CMD": command, "YTS_CWD": str(APP_DIR)}
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=60, env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "loi": f"Không mở được app: {exc}"}
    parts = done.stdout.split()
    if done.returncode != 0 or not parts or parts[0] != "0":
        return {"ok": False, "loi": f"Không mở được app: {(done.stderr or done.stdout).strip()[:400]}"}
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        time.sleep(2)
        if api_alive():
            return {"ok": True, "ghi_chu": "Đã mở app.", "pid": parts[1] if len(parts) > 1 else "",
                    **call_api("GET", "/trang-thai", {})}
    return {"ok": False, "loi": "Đã chạy lệnh mở app nhưng API chưa trả lời sau 90 giây (xem data/logs/crash)."}


def handle(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    request_id = message.get("id")
    if request_id is None:
        return None  # thông báo (notifications/*) không cần trả lời

    def ok(result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    if method == "initialize":
        return ok({
            "protocolVersion": (message.get("params") or {}).get("protocolVersion") or PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
            "instructions": (
                "Điều khiển app Youtube Suite AI đang chạy trên máy: tìm/tải footage theo CSV (Envato, Pexels, Pixabay), "
                "tạo video AI qua Muse/Meta AI với nhiều tài khoản. Bắt đầu bằng yts_trang_thai; app chưa chạy thì yts_mo_app. "
                "Các lệnh tìm/tải/tạo chạy nền — hỏi lại trạng thái thay vì chờ."
            ),
        })
    if method == "ping":
        return ok({})
    if method == "tools/list":
        tools = [
            {"name": name, "description": spec[0], "inputSchema": spec[1]}
            for name, spec in {**LOCAL_TOOLS, **TOOLS}.items()
        ]
        return ok({"tools": tools})
    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name == "yts_mo_app":
            result = open_app(arguments)
        elif name in TOOLS:
            _, _, http_method, path = TOOLS[name]
            result = call_api(http_method, path, arguments)
        else:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": f"Không có công cụ {name}"}}
        return ok({
            "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=1)}],
            "isError": not result.get("ok", False),
        })
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": f"Không hỗ trợ {method}"}}


def main() -> int:
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    for raw in stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            message = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            continue
        if not isinstance(message, dict):
            continue
        try:
            response = handle(message)
        except Exception as exc:  # noqa: BLE001 - không để máy chủ chết vì một lệnh lỗi
            response = {"jsonrpc": "2.0", "id": message.get("id"), "error": {"code": -32603, "message": str(exc)}}
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False).encode("utf-8") + b"\n")
            stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
