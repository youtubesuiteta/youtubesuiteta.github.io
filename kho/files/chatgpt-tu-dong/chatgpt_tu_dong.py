# -*- coding: utf-8 -*-
"""ChatGPT tự động cho Youtube Suite.

Điều khiển một Chrome RIÊNG (hồ sơ data/chrome_rieng) qua cổng gỡ lỗi trên chính máy này:
gõ prompt vào chatgpt.com, chờ trả lời, lưu chữ + tải ảnh về, và (tuỳ chọn) đẩy câu trả lời
thành prompt vào hàng chờ Meta Muse của Youtube Suite.

- Chrome chạy NGẦM (ẩn cửa sổ) khi làm việc; bấm "Hiện Chrome" khi cần đăng nhập tay.
- Công cụ KHÔNG bao giờ tự gõ tài khoản/mật khẩu và không vượt bước xác minh: người dùng tự làm.
- Trang điều khiển: http://127.0.0.1:8773 (được nhúng thành thẻ "ChatGPT" trong Youtube Suite Web).

Cần: Python 3.10+, gói `websocket-client` và `requests`.
"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from ctypes import wintypes
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests
import websocket

THU_MUC = Path(__file__).resolve().parent
APP_DIR = THU_MUC.parent
HO_SO = APP_DIR / "data" / "chrome_rieng"
CONG_CDP = 9333
CONG_WEB = 8773
APP_API = "http://127.0.0.1:8772"
NGUON_DUOC_PHEP = {f"http://127.0.0.1:{CONG_WEB}", f"http://localhost:{CONG_WEB}"}
URL_CHATGPT = "https://chatgpt.com/"
KHONG_PROXY = {"http": None, "https": None}

CHROME_UNG_VIEN = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]


def thu_muc_luu_mac_dinh() -> Path:
    return Path.home() / "Documents" / "Youtube Suite" / "output" / "chatgpt"


# --------------------------------------------------------------------------- nhật ký
_log: list[str] = []
_log_khoa = threading.Lock()


def ghi(dong: str) -> None:
    dong = f"{datetime.now():%H:%M:%S}  {dong}"
    with _log_khoa:
        _log.append(dong)
        del _log[:-400]
    try:
        print(dong, flush=True)
    except Exception:
        pass


# --------------------------------------------------------------------------- Chrome
def cdp_song(cong: int = CONG_CDP) -> bool:
    try:
        requests.get(f"http://127.0.0.1:{cong}/json/version", timeout=2, proxies=KHONG_PROXY)
        return True
    except requests.RequestException:
        return False


def mo_chrome(hien: bool, ho_so: Path | None = None, cong: int = CONG_CDP, url: str = URL_CHATGPT) -> None:
    """Mở Chrome riêng (hồ sơ `ho_so`, cổng `cong`) nếu chưa chạy; rồi hiện/ẩn cửa sổ theo `hien`."""
    ho_so = ho_so or HO_SO
    if not cdp_song(cong):
        chrome = next((p for p in CHROME_UNG_VIEN if os.path.exists(p)), None)
        if not chrome:
            raise RuntimeError("Không tìm thấy Google Chrome trên máy.")
        ho_so.mkdir(parents=True, exist_ok=True)
        lenh = [
            chrome,
            f"--user-data-dir={ho_so}",
            f"--remote-debugging-port={cong}",
            "--remote-allow-origins=http://127.0.0.1",
            "--no-first-run",
            "--no-default-browser-check",
            # Cho trang vẫn chạy khi cửa sổ bị ẩn.
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            "--disable-background-timer-throttling",
            "--disable-features=CalculateNativeWinOcclusion",
            "--window-size=1280,900",
        ]
        if not hien:
            lenh.append("--window-position=-32000,-32000")
        lenh.append(url)
        subprocess.Popen(lenh, close_fds=True)
        for _ in range(60):
            if cdp_song(cong):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError(
                "Chrome riêng không mở được cổng điều khiển. Nếu Chrome riêng đang mở sẵn (mở bằng cách khác), "
                "hãy đóng nó rồi bấm chạy lại."
            )
        time.sleep(2)
        ghi(f"Đã mở Chrome riêng (cổng {cong}).")
    dat_cua_so(hien, cong)


class TrinhDuyet:
    """Kết nối CDP tới trình duyệt (không phải tới một thẻ)."""

    def __init__(self, cong: int = CONG_CDP) -> None:
        ver = requests.get(f"http://127.0.0.1:{cong}/json/version", timeout=5, proxies=KHONG_PROXY).json()
        self.ws = websocket.create_connection(ver["webSocketDebuggerUrl"], timeout=30, origin="http://127.0.0.1")
        self._id = 0

    def goi(self, method: str, params: dict | None = None, timeout: float = 30) -> dict:
        self._id += 1
        mid = self._id
        self.ws.settimeout(timeout)
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            tin = json.loads(self.ws.recv())
            if tin.get("id") == mid:
                if "error" in tin:
                    raise RuntimeError(f"{method}: {tin['error'].get('message')}")
                return tin.get("result", {})

    def dong(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


def pid_trinh_duyet(cong: int = CONG_CDP) -> int | None:
    try:
        td = TrinhDuyet(cong)
        try:
            info = td.goi("SystemInfo.getProcessInfo")
        finally:
            td.dong()
        for p in info.get("processInfo", []):
            if p.get("type") == "browser":
                return int(p["id"])
    except Exception:
        return None
    return None


_user32 = ctypes.windll.user32 if os.name == "nt" else None
_cua_so_da_an: set[int] = set()


def _cua_so_cua(pid: int, ca_an: bool) -> list[int]:
    ket: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _moi(hwnd, _l):
        p = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value != pid:
            return True
        lop = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(hwnd, lop, 64)
        if lop.value != "Chrome_WidgetWin_1" or _user32.GetWindowTextLengthW(hwnd) == 0:
            return True
        ten = ctypes.create_unicode_buffer(512)
        _user32.GetWindowTextW(hwnd, ten, 512)
        # Cửa sổ trình duyệt thật luôn có tên kết thúc bằng "Google Chrome" (kể cả khi đang bị ẩn).
        if _user32.IsWindowVisible(hwnd) or (ca_an and (hwnd in _cua_so_da_an or ten.value.endswith("Google Chrome"))):
            ket.append(hwnd)
        return True

    _user32.EnumWindows(_moi, 0)
    return ket


def _ra_truoc(hwnd: int) -> None:
    """Đưa cửa sổ lên TRÊN CÙNG. Công cụ chạy ngầm nên Windows không cho tự giành cửa sổ phía trước:
    chỉ SetForegroundWindow thì cửa sổ hiện ra nhưng nằm SAU cửa sổ app (người dùng tưởng là không hiện).
    Ép nó nổi lên trên cùng rồi trả về bình thường, kèm nhấn-nhả ALT để mở khoá quyền giành phía trước."""
    h = wintypes.HWND(hwnd)
    co = 0x0001 | 0x0002 | 0x0040  # SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW
    _user32.SetWindowPos(h, wintypes.HWND(-1), 0, 0, 0, 0, co)  # HWND_TOPMOST
    _user32.SetWindowPos(h, wintypes.HWND(-2), 0, 0, 0, 0, co)  # HWND_NOTOPMOST
    _user32.keybd_event(0x12, 0, 0, 0)
    _user32.keybd_event(0x12, 0, 2, 0)
    _user32.SetForegroundWindow(h)


def dat_cua_so(hien: bool, cong: int = CONG_CDP) -> None:
    """Hiện (đưa ra giữa màn hình) hoặc ẩn hẳn mọi cửa sổ của Chrome riêng."""
    if not _user32:
        return
    pid = pid_trinh_duyet(cong)
    if not pid:
        return
    if hien:
        for hwnd in _cua_so_cua(pid, ca_an=True):
            _user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            _user32.SetWindowPos(hwnd, 0, 80, 60, 1280, 900, 0x0040)  # SWP_SHOWWINDOW
            _ra_truoc(hwnd)
        _cua_so_da_an.difference_update(_cua_so_cua(pid, ca_an=True))
    else:
        for hwnd in _cua_so_cua(pid, ca_an=False):
            _user32.ShowWindow(hwnd, 0)  # SW_HIDE
            _cua_so_da_an.add(hwnd)


# --------------------------------------------------------------------------- thẻ ChatGPT
class The:
    """Một thẻ Chrome điều khiển qua CDP."""

    def __init__(self, cong: int = CONG_CDP) -> None:
        ds = requests.get(f"http://127.0.0.1:{cong}/json/list", timeout=5, proxies=KHONG_PROXY).json()
        the = next((t for t in ds if t.get("type") == "page" and "chatgpt.com" in t.get("url", "")), None)
        if not the:
            the = requests.put(
                f"http://127.0.0.1:{cong}/json/new?{URL_CHATGPT}", timeout=10, proxies=KHONG_PROXY
            ).json()
        self.ws = websocket.create_connection(the["webSocketDebuggerUrl"], timeout=60, origin="http://127.0.0.1")
        self._id = 0
        self.goi("Page.enable")
        self.goi("Runtime.enable")
        self.goi("DOM.enable")
        # Trang vẫn coi mình đang được nhìn dù cửa sổ ẩn.
        try:
            self.goi("Emulation.setFocusEmulationEnabled", {"enabled": True})
        except Exception:
            pass

    def goi(self, method: str, params: dict | None = None, timeout: float = 60) -> dict:
        self._id += 1
        mid = self._id
        self.ws.settimeout(timeout)
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            tin = json.loads(self.ws.recv())
            if tin.get("id") == mid:
                if "error" in tin:
                    raise RuntimeError(f"{method}: {tin['error'].get('message')}")
                return tin.get("result", {})

    def js(self, bieu_thuc: str, timeout: float = 60):
        r = self.goi(
            "Runtime.evaluate",
            {"expression": bieu_thuc, "returnByValue": True, "awaitPromise": True},
            timeout=timeout,
        )
        if r.get("exceptionDetails"):
            raise RuntimeError("Lỗi JS: " + str(r["exceptionDetails"].get("text")))
        return r.get("result", {}).get("value")

    def dong(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


JS_TRANG_THAI = r"""
(() => {
  const o = document.querySelector('#prompt-textarea, div.ProseMirror[contenteditable="true"]');
  const chuaDangNhap = () => !!document.querySelector('[data-testid="login-button"]')
      || [...document.querySelectorAll('button, a')].some(b => /^(log in|đăng nhập)$/i.test((b.innerText || '').trim()));
  // Giao diện ChatGPT từ 12/2026: lượt = [data-talvt-turn-state], câu trả lời = [data-chatgpt-assistant-response].
  const luotMoi = [...document.querySelectorAll('[data-talvt-turn-state]')];
  if (luotMoi.length || document.querySelector('[data-user-message-bubble]')) {
    const hoi = [...document.querySelectorAll('[data-user-message-bubble]')];
    const dap = [...document.querySelectorAll('[data-chatgpt-assistant-response]')];
    const hoiCuoi = hoi[hoi.length - 1] || null;
    const dapCuoi = dap[dap.length - 1] || null;
    const v = dapCuoi && (!hoiCuoi || (hoiCuoi.compareDocumentPosition(dapCuoi) & Node.DOCUMENT_POSITION_FOLLOWING))
        ? dapCuoi : null;
    const than = v ? [...v.querySelectorAll('[data-response-body]')] : [];
    const a = v ? [...v.querySelectorAll('img')]
        .filter(i => i.complete && i.naturalWidth >= 256 && /^https?:|^blob:/.test(i.src)).map(i => i.src) : [];
    const tt = luotMoi.length ? luotMoi[luotMoi.length - 1].getAttribute('data-talvt-turn-state') : '';
    return {
      o: !!o,
      so_luot: hoi.length + dap.length,
      chu: (than.length ? than.map(e => e.innerText).join('\n\n') : '').trim(),
      anh: [...new Set(a)],
      dang: !v || (!!tt && tt !== 'complete'),
      chua_dang_nhap: chuaDangNhap(),
      url: location.href,
      tieu_de: document.title,
    };
  }
  let luot = [...document.querySelectorAll('article')];
  if (!luot.length) luot = [...document.querySelectorAll('[data-message-author-role]')];
  const cuoi = luot[luot.length - 1] || null;
  const tl = [...document.querySelectorAll('[data-message-author-role="assistant"]')];
  const tlCuoi = tl[tl.length - 1] || null;
  const cuaTroLy = !!(cuoi && (cuoi.matches('[data-message-author-role="assistant"]')
      || cuoi.querySelector('[data-message-author-role="assistant"]')
      || cuoi.getAttribute('data-turn') === 'assistant'
      || !cuoi.querySelector('[data-message-author-role="user"]')));
  const vung = cuaTroLy ? cuoi : null;
  const anh = vung ? [...vung.querySelectorAll('img')]
      .filter(i => i.complete && i.naturalWidth >= 256 && /^https?:|^blob:/.test(i.src))
      .map(i => i.src) : [];
  let chu = '';
  if (vung) {
    const trong = [...vung.querySelectorAll('[data-message-author-role="assistant"]')];
    chu = (trong.length ? trong.map(e => e.innerText).join('\n\n')
        : (tlCuoi && vung.contains(tlCuoi) ? tlCuoi.innerText : vung.innerText)) || '';
  }
  return {
    o: !!o,
    so_luot: luot.length,
    chu: chu.trim(),
    anh: [...new Set(anh)],
    dang: !!document.querySelector('[data-testid="stop-button"], button[aria-label*="Stop"]'),
    chua_dang_nhap: !!document.querySelector('[data-testid="login-button"]')
        || [...document.querySelectorAll('button, a')].some(b => /^(log in|đăng nhập)$/i.test((b.innerText || '').trim())),
    url: location.href,
    tieu_de: document.title,
  };
})()
"""

JS_BAM_GUI = r"""
(() => {
  const n = document.querySelector('[data-testid="send-button"], #composer-submit-button, button[aria-label="Send prompt"], form button[aria-label="Send"], form button[aria-label="Gửi"]');
  if (n && !n.disabled) { n.click(); return true; }
  return false;
})()
"""

JS_TAI_ANH = r"""
(async (src) => {
  const r = await fetch(src, {credentials: 'include'});
  if (!r.ok) throw new Error('HTTP ' + r.status);
  const b = await r.blob();
  return await new Promise((ok, loi) => {
    const f = new FileReader();
    f.onload = () => ok(f.result); f.onerror = () => loi(f.error);
    f.readAsDataURL(b);
  });
})
"""


class Dung(Exception):
    pass


class ChatGPT:
    def __init__(self, co_dung: threading.Event, cong: int = CONG_CDP) -> None:
        self.the = The(cong)
        self.co_dung = co_dung

    def _ngu(self, giay: float) -> None:
        het = time.time() + giay
        while time.time() < het:
            if self.co_dung.is_set():
                raise Dung()
            time.sleep(0.2)

    def trang_thai(self) -> dict:
        return self.the.js(JS_TRANG_THAI) or {}

    def cho_o_nhap(self, giay: float = 45) -> dict:
        het = time.time() + giay
        tt: dict = {}
        while time.time() < het:
            try:
                tt = self.trang_thai()
            except Exception:
                tt = {}
            if tt.get("chua_dang_nhap"):
                raise RuntimeError(
                    "ChatGPT trong Chrome riêng CHƯA ĐĂNG NHẬP. Bấm 'Hiện Chrome', anh tự đăng nhập ChatGPT một lần, "
                    "rồi bấm chạy lại (lần sau không phải đăng nhập nữa)."
                )
            if tt.get("o"):
                return tt
            self._ngu(1)
        raise RuntimeError(
            "Không thấy ô nhập của ChatGPT (trang: %s). Có thể ChatGPT đang đòi đăng nhập hoặc xác minh: "
            "bấm 'Hiện Chrome' rồi tự xử lý tay, xong bấm chạy lại." % (tt.get("tieu_de") or tt.get("url") or "?")
        )

    def chat_moi(self) -> None:
        self.the.goi("Page.navigate", {"url": URL_CHATGPT})
        self._ngu(2.5)
        self.cho_o_nhap()

    def _go(self, chu: str) -> None:
        self.the.js("document.querySelector('#prompt-textarea, div.ProseMirror[contenteditable=true]').focus()")
        cac_dong = chu.replace("\r\n", "\n").split("\n")
        for i, dong in enumerate(cac_dong):
            if i:
                phim = {"key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, "modifiers": 8}
                self.the.goi("Input.dispatchKeyEvent", {"type": "rawKeyDown", **phim})
                self.the.goi("Input.dispatchKeyEvent", {"type": "keyUp", **phim})
            if dong:
                self.the.goi("Input.insertText", {"text": dong})

    def _dinh_tep(self, cac_tep: list[str]) -> None:
        goc = self.the.goi("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
        nut = self.the.goi("DOM.querySelector", {"nodeId": goc, "selector": "input[type=file]"}).get("nodeId")
        if not nut:
            raise RuntimeError("Không thấy chỗ đính tệp của ChatGPT (tài khoản chưa đăng nhập?).")
        self.the.goi("DOM.setFileInputFiles", {"nodeId": nut, "files": cac_tep})
        self._ngu(3)

    def hoi(self, prompt: str, cac_tep: list[str] | None, can_anh: bool, cho_toi_da: float) -> dict:
        truoc = self.cho_o_nhap()
        if cac_tep:
            self._dinh_tep(cac_tep)
        self._go(prompt)
        self._ngu(0.6)
        # Chờ nút gửi sáng (tệp đang tải lên thì nút còn mờ).
        het = time.time() + 120
        while not self.the.js(JS_BAM_GUI):
            if time.time() > het:
                raise RuntimeError("Nút gửi của ChatGPT không bấm được (tệp tải lên lỗi hoặc hết hạn mức?).")
            self._ngu(1)

        het = time.time() + cho_toi_da
        dau_cu, luc_doi = None, time.time()
        on_dinh = 10 if can_anh else 5
        tt: dict = {}
        while time.time() < het:
            self._ngu(1.5)
            try:
                tt = self.trang_thai()
            except Exception:
                continue
            moi = tt.get("so_luot", 0) > truoc.get("so_luot", 0)
            dau = (tt.get("chu"), tuple(tt.get("anh") or []), tt.get("dang"))
            if dau != dau_cu:
                dau_cu, luc_doi = dau, time.time()
                continue
            co_noi_dung = bool(tt.get("chu")) or bool(tt.get("anh"))
            du = bool(tt.get("anh")) if can_anh else co_noi_dung
            # Có chữ mà chưa có ảnh: cho thêm thời gian trước khi coi là ChatGPT từ chối vẽ.
            if can_anh and not du and tt.get("chu") and not tt.get("dang") and time.time() - luc_doi > 60:
                du = True
            if moi and du and not tt.get("dang") and time.time() - luc_doi >= on_dinh:
                return tt
        if tt.get("chu") or tt.get("anh"):
            tt["canh_bao"] = "Hết thời gian chờ, lấy phần đã có."
            return tt
        raise RuntimeError("Hết thời gian chờ mà ChatGPT chưa trả lời.")

    def tai_anh(self, src: str, dich: Path) -> Path:
        du_lieu = self.the.js(f"({JS_TAI_ANH})({json.dumps(src)})", timeout=120)
        dau, _, b64 = str(du_lieu).partition(",")
        duoi = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(
            dau.split(";")[0].replace("data:", ""), ".png"
        )
        tep = dich.with_suffix(duoi)
        tep.write_bytes(base64.b64decode(b64))
        return tep

    def dong(self) -> None:
        self.the.dong()


# --------------------------------------------------------------------------- Youtube Suite (hàng chờ Muse)
def day_muse(prompts: list[str], chay: bool) -> dict:
    try:
        khoa = (APP_DIR / "data" / "api_key.txt").read_text(encoding="utf-8").strip()
    except OSError:
        khoa = ""
    try:
        r = requests.post(
            APP_API + "/video/them-prompt",
            json={"prompts": prompts, "chay": chay},
            headers={"X-API-Key": khoa},
            timeout=150,
            proxies=KHONG_PROXY,
        )
        return r.json()
    except (requests.RequestException, ValueError) as exc:
        return {"ok": False, "loi": f"Không gọi được Youtube Suite ({exc}). App đã mở chưa?"}


def tach_prompt(chu: str) -> list[str]:
    ket = []
    for dong in chu.splitlines():
        dong = re.sub(r"^\s*(?:[-*•]|\d+[.)\]:]|(?:prompt|scene|cảnh)\s*\d+\s*[:.\-])\s*", "", dong.strip(), flags=re.I)
        dong = dong.strip().strip('"“”').strip()
        if len(dong) >= 15 and not dong.startswith(("#", "```")):
            ket.append(dong)
    return ket


# --------------------------------------------------------------------------- chạy việc
class May:
    def __init__(self) -> None:
        self.khoa = threading.Lock()
        self.dang_chay = False
        self.co_dung = threading.Event()
        self.viec: list[dict] = []
        self.thu_muc = ""
        self.loi = ""

    def trang_thai(self) -> dict:
        with _log_khoa:
            log = list(_log[-150:])
        return {
            "ok": True,
            "dang_chay": self.dang_chay,
            "chrome": cdp_song(),
            "viec": self.viec,
            "thu_muc": self.thu_muc,
            "loi": self.loi,
            "log": log,
            "thu_muc_mac_dinh": str(thu_muc_luu_mac_dinh()),
        }

    def bat_dau(self, tham: dict) -> dict:
        prompts = [p.strip() for p in tham.get("prompts") or [] if str(p).strip()]
        if not prompts:
            return {"ok": False, "loi": "Chưa có prompt nào."}
        cac_tep = [t for t in tham.get("tep") or [] if t]
        for t in cac_tep:
            if not os.path.isfile(t):
                return {"ok": False, "loi": f"Không thấy tệp: {t}"}
        with self.khoa:
            if self.dang_chay:
                return {"ok": False, "loi": "Đang chạy một lượt khác."}
            self.dang_chay = True
        self.co_dung.clear()
        self.loi = ""
        self.viec = [{"so": i + 1, "prompt": p, "trang_thai": "chờ", "chu": "", "anh": [], "loi": ""} for i, p in enumerate(prompts)]
        goc = Path(tham.get("thu_muc") or thu_muc_luu_mac_dinh())
        dich = goc / f"Task-{datetime.now():%Y%m%d-%H%M%S}"
        self.thu_muc = str(dich)
        threading.Thread(target=self._chay, args=(tham, cac_tep, dich), daemon=True).start()
        return {"ok": True, "thu_muc": self.thu_muc, "so_viec": len(prompts)}

    def _chay(self, tham: dict, cac_tep: list[str], dich: Path) -> None:
        gpt = None
        try:
            dich.mkdir(parents=True, exist_ok=True)
            can_anh = tham.get("che_do") == "anh"
            cho = float(tham.get("cho_toi_da") or (480 if can_anh else 300))
            ho_so, cong = chrome_chatgpt()
            mo_chrome(bool(tham.get("hien")), ho_so, cong)
            gpt = ChatGPT(self.co_dung, cong)
            cho_muse: list[str] = []
            for i, v in enumerate(self.viec):
                if self.co_dung.is_set():
                    raise Dung()
                v["trang_thai"] = "đang chạy"
                ghi(f"[{v['so']}/{len(self.viec)}] Gửi: {v['prompt'][:80]}")
                try:
                    if i == 0 or tham.get("chat_moi", True):
                        gpt.chat_moi()
                    tt = gpt.hoi(v["prompt"], cac_tep, can_anh, cho)
                    v["chu"] = tt.get("chu", "")
                    ten = f"{v['so']:03d}"
                    if v["chu"]:
                        (dich / f"{ten}.txt").write_text(v["chu"], encoding="utf-8")
                    for k, src in enumerate(tt.get("anh") or [], 1):
                        try:
                            tep = gpt.tai_anh(src, dich / f"{ten}-{k}")
                            v["anh"].append(str(tep))
                        except Exception as exc:
                            ghi(f"   Không tải được ảnh {k}: {exc}")
                    if can_anh and not v["anh"]:
                        v["trang_thai"] = "lỗi"
                        v["loi"] = "ChatGPT không trả ảnh: " + (v["chu"][:200] or "không có nội dung")
                    else:
                        v["trang_thai"] = "xong"
                        if tt.get("canh_bao"):
                            v["loi"] = tt["canh_bao"]
                    ghi(f"   → {v['trang_thai']}: {len(v['chu'])} ký tự, {len(v['anh'])} ảnh. {v['loi']}")
                    if tham.get("day_muse") and v["chu"] and v["trang_thai"] == "xong":
                        cho_muse.extend(tach_prompt(v["chu"]))
                except Dung:
                    v["trang_thai"] = "dừng"
                    raise
                except Exception as exc:
                    v["trang_thai"] = "lỗi"
                    v["loi"] = str(exc)
                    ghi(f"   LỖI: {exc}")
                self._ghi_ket_qua(dich)
            if cho_muse:
                kq = day_muse(cho_muse, bool(tham.get("chay_muse")))
                if kq.get("ok", True) and not kq.get("loi"):
                    ghi(f"Đã đẩy {len(cho_muse)} prompt vào hàng chờ Meta Muse" + (" và bấm chạy." if tham.get("chay_muse") else "."))
                else:
                    ghi(f"Đẩy sang Muse lỗi: {kq.get('loi') or kq}")
                (dich / "prompt-muse.txt").write_text("\n".join(cho_muse), encoding="utf-8")
            ghi(f"Xong lượt. Kết quả ở: {dich}")
        except Dung:
            ghi("Đã dừng theo yêu cầu.")
            for v in self.viec:
                if v["trang_thai"] in ("chờ", "đang chạy"):
                    v["trang_thai"] = "dừng"
        except Exception as exc:
            self.loi = str(exc)
            ghi(f"LỖI: {exc}")
            ghi(traceback.format_exc(limit=3))
            for v in self.viec:
                if v["trang_thai"] in ("chờ", "đang chạy"):
                    v["trang_thai"] = "lỗi"
                    v["loi"] = v["loi"] or str(exc)
        finally:
            if gpt:
                gpt.dong()
            try:
                self._ghi_ket_qua(dich)
            except Exception:
                pass
            self.dang_chay = False

    def _ghi_ket_qua(self, dich: Path) -> None:
        (dich / "ket-qua.json").write_text(json.dumps(self.viec, ensure_ascii=False, indent=2), encoding="utf-8")


MAY = May()


# --------------------------------------------------------------------------- "Trang của anh": anh tự thêm trang/ứng dụng web
TEP_TRANG = THU_MUC / "trang-cua-anh.json"
TRANG_MAC_DINH = [
    {"ten": "ChatGPT", "url": "https://chatgpt.com/"},
    {"ten": "Meta AI (Muse)", "url": "https://www.meta.ai/"},
    {"ten": "AI84", "url": "https://ai84.pro/app"},
    {"ten": "Envato", "url": "https://elements.envato.com/sign-in"},
    {"ten": "Storyblocks", "url": "https://www.storyblocks.com/login"},
    {"ten": "Epidemic Sound", "url": "https://www.epidemicsound.com/login/"},
    {"ten": "GenSuite", "url": "https://gensuite.site/app/image-studio"},
]
_trang_khoa = threading.Lock()


def doc_trang() -> list[dict]:
    try:
        ds = json.loads(TEP_TRANG.read_text(encoding="utf-8"))
        return [t for t in ds if isinstance(t, dict) and t.get("url")]
    except (OSError, ValueError):
        return list(TRANG_MAC_DINH)


def ghi_trang(ds: list[dict]) -> None:
    TEP_TRANG.write_text(json.dumps(ds, ensure_ascii=False, indent=2), encoding="utf-8")


def chuan_url(url: str) -> str:
    url = (url or "").strip()
    if url and not re.match(r"^https?://", url, flags=re.I):
        url = "https://" + url
    if not re.match(r"^https?://[^\s/]+\.[^\s]+$", url, flags=re.I) and not re.match(r"^https?://(127\.0\.0\.1|localhost)(:\d+)?(/\S*)?$", url, flags=re.I):
        raise ValueError("Địa chỉ trang không hợp lệ.")
    return url


def them_trang(ten: str, url: str) -> list[dict]:
    url = chuan_url(url)
    with _trang_khoa:
        ds = [t for t in doc_trang() if t["url"] != url]
        ds.append({"ten": (ten or "").strip() or re.sub(r"^https?://(www\.)?", "", url).split("/")[0], "url": url})
        ghi_trang(ds)
        return ds


def xoa_trang(url: str) -> list[dict]:
    with _trang_khoa:
        ds = [t for t in doc_trang() if t["url"] != url]
        ghi_trang(ds)
        return ds


def mo_trang(url: str, hien: bool) -> None:
    """Mở trang trong Chrome riêng (đã mở sẵn thì chuyển tới thẻ đó), rồi hiện/ẩn cửa sổ."""
    url = chuan_url(url)
    mo_chrome(hien=hien)
    goc = f"http://127.0.0.1:{CONG_CDP}"
    may = re.sub(r"^https?://", "", url).split("/")[0].lower()
    ds = requests.get(goc + "/json/list", timeout=5, proxies=KHONG_PROXY).json()
    co = next((t for t in ds if t.get("type") == "page"
               and re.sub(r"^https?://", "", t.get("url", "")).split("/")[0].lower() == may), None)
    if co:
        requests.get(goc + "/json/activate/" + co["id"], timeout=5, proxies=KHONG_PROXY)
    else:
        requests.put(goc + "/json/new?" + url, timeout=10, proxies=KHONG_PROXY)
    ghi(("Hiện" if hien else "Mở ngầm") + f" trang: {url}")


def cac_the_dang_mo() -> list[dict]:
    try:
        ds = requests.get(f"http://127.0.0.1:{CONG_CDP}/json/list", timeout=2, proxies=KHONG_PROXY).json()
    except (requests.RequestException, ValueError):
        return []
    return [{"ten": t.get("title", ""), "url": t.get("url", "")} for t in ds
            if t.get("type") == "page" and t.get("url", "").startswith("http")]


# --------------------------------------------------------------------------- tài khoản nhiều hồ sơ (kiểu trang Muse)
# Mỗi tài khoản = một hồ sơ Chrome riêng (data/chrome_tk/<id>) + một cổng điều khiển riêng.
DICH_VU = {
    "ai84": {"ten": "AI84", "url": "https://ai84.pro/login"},
    "chatgpt": {"ten": "ChatGPT", "url": "https://chatgpt.com/"},
    "chrome": {"ten": "Chrome", "url": "https://accounts.google.com/"},
    # Trang kho cảnh/nhạc (04/12/2026): mỗi tài khoản một Chrome riêng, tự đăng nhập; kiểm bằng trang cần đăng nhập
    # ("kiem"): còn bị đẩy về trang đăng nhập (chữ trong "dang_nhap_chua") là chưa đăng nhập.
    "envato": {"ten": "Envato", "url": "https://elements.envato.com/sign-in",
               "kiem": "https://elements.envato.com/account", "dang_nhap_chua": ("sign-in", "sign_in", "login")},
    "storyblocks": {"ten": "Storyblocks", "url": "https://www.storyblocks.com/login",
                    "kiem": "https://www.storyblocks.com/member/profile", "dang_nhap_chua": ("login", "sign-in", "join")},
    "epidemic": {"ten": "Epidemic Sound", "url": "https://www.epidemicsound.com/login/",
                 "kiem": "https://www.epidemicsound.com/account/", "dang_nhap_chua": ("login", "sign-in", "signup")},
    # GenSuite (11/12/2026): AI tạo ảnh/video gensuite.site. Phiên đăng nhập nằm trong localStorage (Supabase),
    # không nằm trong cookie → kiểm bằng cách đọc ngay trong thẻ (xem _GS_DOC), không dò theo địa chỉ.
    # Trang image-studio xem được cả khi chưa đăng nhập, nên tài khoản chưa vào thì mở thẳng trang đăng nhập.
    "gensuite": {"ten": "GenSuite", "url": "https://gensuite.site/app/image-studio",
                 "url_dang_nhap": "https://gensuite.site/app/sign-in"},
}
TEP_TK = APP_DIR / "data" / "chrome_tk.json"
THU_MUC_TK = APP_DIR / "data" / "chrome_tk"
CONG_TK_DAU = 9340
_tk_khoa = threading.Lock()


def doc_tk() -> list[dict]:
    try:
        ds = json.loads(TEP_TK.read_text(encoding="utf-8"))
        return [t for t in ds if isinstance(t, dict) and t.get("id")]
    except (OSError, ValueError):
        return []


def ghi_tk(ds: list[dict]) -> None:
    TEP_TK.parent.mkdir(parents=True, exist_ok=True)
    TEP_TK.write_text(json.dumps(ds, ensure_ascii=False, indent=2), encoding="utf-8")


def tim_tk(ma: str) -> dict:
    tk = next((t for t in doc_tk() if t["id"] == ma), None)
    if not tk:
        raise ValueError("Không thấy tài khoản này.")
    return tk


def _cac_the(cong: int) -> list[dict]:
    try:
        ds = requests.get(f"http://127.0.0.1:{cong}/json/list", timeout=3, proxies=KHONG_PROXY).json()
    except (requests.RequestException, ValueError):
        return []
    return [x for x in ds if x.get("type") == "page"]


def _tao_the(cong: int, url: str, hien: bool) -> str:
    """Mở một cửa sổ mới ở `url`; không hiện thì đặt ngoài màn hình rồi ẩn hẳn."""
    td = TrinhDuyet(cong)
    try:
        tham = {"url": url, "newWindow": True, "width": 1280, "height": 900}
        if not hien:
            tham.update({"left": -32000, "top": -32000, "background": True})
        ma = td.goi("Target.createTarget", tham)["targetId"]
    finally:
        td.dong()
    time.sleep(0.8)
    dat_cua_so(hien, cong)
    return ma


def _js_the(the: dict, bieu_thuc: str, timeout: float = 20):
    ws = websocket.create_connection(the["webSocketDebuggerUrl"], timeout=timeout, origin="http://127.0.0.1")
    try:
        ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                            "params": {"expression": bieu_thuc, "returnByValue": True, "awaitPromise": True}}))
        while True:
            tin = json.loads(ws.recv())
            if tin.get("id") == 1:
                return tin.get("result", {}).get("result", {}).get("value")
    finally:
        ws.close()


def _sua_tk(ma: str, **truong) -> None:
    with _tk_khoa:
        ds = doc_tk()
        for x in ds:
            if x["id"] == ma:
                x.update(truong)
        ghi_tk(ds)


_dang_kiem: set[str] = set()
_tu_kiem_luc: dict[str, float] = {}  # tài khoản -> lúc tự kiểm gần nhất (chống kiểm dồn dập)


def _la_ai84(url: str) -> bool:
    """Thẻ này đang ở CHÍNH trang ai84.pro (xét tên miền, không xét cả địa chỉ: trang đăng nhập Google
    cũng mang chữ ai84.pro trong tham số chuyển hướng)."""
    may = re.sub(r"^https?://", "", url or "").split("/")[0].split("?")[0].split(":")[0].lower()
    return may == "ai84.pro" or may.endswith(".ai84.pro")


def _la_gensuite(url: str) -> bool:
    """Thẻ này đang ở CHÍNH trang gensuite.site (xét tên miền, như _la_ai84)."""
    may = re.sub(r"^https?://", "", url or "").split("/")[0].split("?")[0].split(":")[0].lower()
    return may == "gensuite.site" or may.endswith(".gensuite.site")


# Chạy trong thẻ gensuite.site: phiên Supabase ở localStorage (khoá sb-…-auth-token) → đã đăng nhập chưa + thư;
# số credit + hạng gói hỏi bằng chính hàm của trang (trang chạy dạng module rời nên import lại được đúng module đó).
# Không lấy mã truy cập ra ngoài thẻ.
_GS_DOC = r"""(async () => {
  let co = false, thu = "";
  for (const k of Object.keys(localStorage)) {
    if (!/^sb-.+-auth-token$/.test(k)) continue;
    try {
      const v = JSON.parse(localStorage.getItem(k));
      if (v && v.access_token) { co = true; thu = (v.user && (v.user.email || v.user.phone)) || ""; }
    } catch (e) {}
  }
  let credit = null, hang = "";
  if (co) {
    try {
      const m = await import("/services/billingService.ts");
      credit = await m.getMyCredits();
      hang = await m.getMyTier();
    } catch (e) {}
  }
  return JSON.stringify({co, thu, credit, hang, duong: location.pathname,
                         chu: (document.body.innerText || "").slice(0, 4000)});
})()"""


def _dang_hien(cong: int) -> bool:
    """Chrome ở cổng này có cửa sổ đang hiện trên màn hình không."""
    if not _user32:
        return False
    pid = pid_trinh_duyet(cong)
    return bool(pid and _cua_so_cua(pid, ca_an=False))


TEP_CD_TK = APP_DIR / "data" / "chrome_tk_cai_dat.json"


def doc_cd_tk(dich_vu: str) -> dict:
    try:
        tat_ca = json.loads(TEP_CD_TK.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        tat_ca = {}
    return {"tu_chuyen": True, "dang_dung": "", **(tat_ca.get(dich_vu) or {})}


def ghi_cd_tk(dich_vu: str, **truong) -> None:
    with _tk_khoa:
        try:
            tat_ca = json.loads(TEP_CD_TK.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            tat_ca = {}
        tat_ca[dich_vu] = {**(tat_ca.get(dich_vu) or {}), **truong}
        TEP_CD_TK.write_text(json.dumps(tat_ca, ensure_ascii=False, indent=2), encoding="utf-8")


def _dung_duoc(x: dict) -> bool:
    return bool(x.get("bat", True) and x.get("dang_nhap") == "HOẠT ĐỘNG" and (x.get("tin_dung") is None or x["tin_dung"] > 0))


def tu_chuyen_tk(dich_vu: str) -> None:
    """Chưa chọn tài khoản nào thì lấy tài khoản dùng được đầu tiên; bật tự chuyển thì bỏ tài khoản hết hạn mức."""
    cd = doc_cd_tk(dich_vu)
    ds = [x for x in doc_tk() if x.get("dich_vu") == dich_vu]
    hien_tai = next((x for x in ds if x["id"] == cd["dang_dung"]), None)
    if hien_tai and (_dung_duoc(hien_tai) or not cd["tu_chuyen"]):
        return
    moi = next((x for x in ds if _dung_duoc(x)), None)
    if moi and moi["id"] != cd["dang_dung"]:
        ghi_cd_tk(dich_vu, dang_dung=moi["id"])
        ghi(f"Chuyển sang dùng tài khoản {moi['ten']}" + (" (tài khoản trước hết hạn mức / mất đăng nhập)." if hien_tai else "."))


def chon_tk(ma: str) -> None:
    tk = tim_tk(ma)
    ghi_cd_tk(tk["dich_vu"], dang_dung=ma)
    ghi(f"Chọn dùng tài khoản {tk['ten']}.")
    kiem_tk(ma)


def kiem_tk(ma: str, tai_lai: bool = True, an_khi_xong: bool = False) -> dict:
    """Đọc lại trạng thái đăng nhập + hạn mức của một tài khoản (chạy ngầm), lưu vào danh sách."""
    if ma in _dang_kiem:
        return {}
    _dang_kiem.add(ma)
    try:
        tk = tim_tk(ma)
        dv, cong = tk["dich_vu"], tk["cong"]
        # Chrome đang chạy thì GIỮ NGUYÊN cửa sổ (đang hiện để đăng nhập thì không được ẩn đi);
        # chỉ khi chưa chạy mới bật lên ở chế độ ngầm.
        if not cdp_song(cong):
            mo_chrome(False, THU_MUC_TK / ma, cong, DICH_VU[dv]["url"])
        dang_hien = _dang_hien(cong)
        kq: dict = {"kiem_luc": datetime.now().strftime("%d/%m %H:%M")}
        if dv == "ai84":
            the = next((x for x in _cac_the(cong) if _la_ai84(x.get("url", ""))), None)
            if not the:
                if dang_hien:  # mở thêm một thẻ trong cửa sổ đang hiện, không đụng tới cửa sổ
                    requests.put(f"http://127.0.0.1:{cong}/json/new?https://ai84.pro/app", timeout=10, proxies=KHONG_PROXY)
                else:
                    _tao_the(cong, "https://ai84.pro/app", hien=False)
                time.sleep(8)
            elif tai_lai and "/login" not in the["url"]:
                _js_the(the, "location.reload()")
                time.sleep(7)
            the = next((x for x in _cac_the(cong) if _la_ai84(x.get("url", ""))), None)
            if not the or "/login" in the["url"] or "/register" in the["url"]:
                kq["dang_nhap"] = "CHƯA ĐĂNG NHẬP"
            else:
                chu = _js_the(the, "document.body.innerText.slice(0, 3000)") or ""
                dong = [d.strip() for d in chu.split("\n") if d.strip()]
                kq["dang_nhap"] = "HOẠT ĐỘNG"
                thu = next((d for d in dong[:6] if re.match(r"^[\w.+-]+@[\w.-]+\.\w+$", d)), "")
                if thu:
                    kq["tai_khoan"] = thu
                elif len(dong) > 1 and dong[0].lower().startswith("ai84"):
                    kq["tai_khoan"] = dong[1]
                for i, d in enumerate(dong[:-1]):
                    if d.lower() in ("tín dụng", "credits") and re.match(r"^[\d.,]+[KMkm]?$", dong[i + 1]):
                        kq["han_muc"] = "còn %s tín dụng" % dong[i + 1]
                        so = re.sub(r"\D", "", dong[i + 1])
                        if so and not re.search(r"[KMkm]$", dong[i + 1]):
                            kq["tin_dung"] = int(so)
                            hom_nay = datetime.now().strftime("%Y-%m-%d")
                            if tk.get("ngay") != hom_nay or tk.get("dau_ngay") is None or int(so) > tk["dau_ngay"]:
                                kq["ngay"], kq["dau_ngay"] = hom_nay, int(so)
                        break
                if not thu and "han_muc" not in kq:
                    # Không thấy thư đăng nhập lẫn số tín dụng: đây là trang công khai (trang chủ…), chưa vào tài khoản.
                    kq.pop("tai_khoan", None)
                    kq["dang_nhap"] = "CHƯA ĐĂNG NHẬP"
        elif dv == "gensuite":
            url_gs = DICH_VU[dv]["url"]
            the = next((x for x in _cac_the(cong) if _la_gensuite(x.get("url", ""))), None)
            if not the:
                if an_khi_xong:
                    return {}  # đang ở trang khác (vd đăng nhập bằng Google): lượt dò tự động không mở thêm thẻ
                if dang_hien:
                    requests.put(f"http://127.0.0.1:{cong}/json/new?{url_gs}", timeout=10, proxies=KHONG_PROXY)
                else:
                    _tao_the(cong, url_gs, hien=False)
                time.sleep(8)
            elif tai_lai and "/sign-in" not in the["url"]:
                _js_the(the, "location.reload()")
                time.sleep(7)
            the = next((x for x in _cac_the(cong) if _la_gensuite(x.get("url", ""))), None)
            try:
                doc = json.loads(_js_the(the, _GS_DOC, timeout=40) or "{}") if the else {}
            except (ValueError, OSError, websocket.WebSocketException):
                doc = {}
            if not doc.get("co"):
                kq["dang_nhap"] = "CHƯA ĐĂNG NHẬP"
            else:
                kq["dang_nhap"] = "HOẠT ĐỘNG"
                if doc.get("thu"):
                    kq["tai_khoan"] = str(doc["thu"])
                so = doc.get("credit")
                if not isinstance(so, (int, float)):  # trang đổi cách chạy: dò tạm số credit trong chữ trên trang
                    tim = re.search(r"(\d[\d.,]*)\s*(?:credits?|tín dụng)\b", doc.get("chu") or "", flags=re.I)
                    so = int(re.sub(r"\D", "", tim.group(1))) if tim and re.sub(r"\D", "", tim.group(1)) else None
                hang = f" · gói {doc['hang']}" if doc.get("hang") else ""
                if so is None:
                    kq["han_muc"] = "GenSuite: đã đăng nhập" + hang
                else:
                    so = int(so)
                    kq["han_muc"] = "còn {:,} credit".format(so).replace(",", ".") + hang
                    kq["tin_dung"] = so
                    hom_nay = datetime.now().strftime("%Y-%m-%d")
                    if tk.get("ngay") != hom_nay or tk.get("dau_ngay") is None or so > tk["dau_ngay"]:
                        kq["ngay"], kq["dau_ngay"] = hom_nay, so
        elif DICH_VU[dv].get("kiem"):
            dv_cd = DICH_VU[dv]
            mien = dv_cd["kiem"].split("/")[2].split(".", 1)[-1]
            the = next((x for x in _cac_the(cong) if mien in x.get("url", "")), None)
            if not the:
                if dang_hien:
                    requests.put(f"http://127.0.0.1:{cong}/json/new?{dv_cd['kiem']}", timeout=10, proxies=KHONG_PROXY)
                else:
                    _tao_the(cong, dv_cd["kiem"], hien=False)
            elif tai_lai or not dang_hien:
                _js_the(the, "location.href = %s" % json.dumps(dv_cd["kiem"]))
            time.sleep(8)
            the = next((x for x in _cac_the(cong) if mien in x.get("url", "")), None)
            url_cuoi = (the or {}).get("url", "").lower()
            if not the or any(k in url_cuoi for k in dv_cd["dang_nhap_chua"]):
                kq["dang_nhap"] = "CHƯA ĐĂNG NHẬP"
            else:
                kq["dang_nhap"] = "HOẠT ĐỘNG"
                kq["han_muc"] = dv_cd["ten"] + ": đã đăng nhập"
        elif dv == "chrome":
            td = TrinhDuyet(cong)
            try:
                ck = td.goi("Storage.getCookies").get("cookies", [])
            finally:
                td.dong()
            co = any(c.get("domain", "").endswith("google.com") and c.get("name") in ("SID", "__Secure-1PSID") for c in ck)
            kq["dang_nhap"] = "HOẠT ĐỘNG" if co else "CHƯA ĐĂNG NHẬP"
            kq["han_muc"] = "Google: " + ("đã đăng nhập" if co else "chưa đăng nhập")
        vua_xong = kq.get("dang_nhap") == "HOẠT ĐỘNG" and tk.get("dang_nhap") != "HOẠT ĐỘNG"
        if an_khi_xong:
            if kq.get("dang_nhap") != "HOẠT ĐỘNG":
                return {}  # người dùng còn đang đăng nhập: không ghi gì, không đụng cửa sổ
            if dv == "ai84" and not (kq.get("tai_khoan") or kq.get("han_muc")):
                return {}  # trang chưa tải xong / chưa chắc đã đăng nhập: lượt sau kiểm lại
        _sua_tk(ma, **kq)
        if an_khi_xong and vua_xong:
            time.sleep(2)
            dat_cua_so(False, cong)  # đăng nhập xong: tự cho chạy ngầm; nút 🌐 để hiện lại
            ghi(f"{tk['ten']} đăng nhập xong: cho chạy ngầm.")
        tu_chuyen_tk(dv)
        ghi(f"Kiểm tra {tk['ten']}: {kq.get('dang_nhap', '?')}" + (f", {kq['han_muc']}" if kq.get("han_muc") else ""))
        return kq
    finally:
        _dang_kiem.discard(ma)


def kiem_tat_ca(dich_vu: str) -> None:
    for x in doc_tk():
        if x.get("dich_vu") == dich_vu and x.get("bat", True):
            try:
                kiem_tk(x["id"])
            except Exception as exc:
                ghi(f"Kiểm tra {x.get('ten')} lỗi: {exc}")


def ds_tk(dich_vu: str) -> list[dict]:
    ket = []
    dang_dung = doc_cd_tk(dich_vu)["dang_dung"]
    for t in doc_tk():
        if t.get("dich_vu") != dich_vu:
            continue
        song = cdp_song(t["cong"])
        hien = False
        dang_nhap = t.get("dang_nhap", "CHƯA KIỂM TRA")
        if song:
            if _user32:
                pid = pid_trinh_duyet(t["cong"])
                hien = bool(pid and _cua_so_cua(pid, ca_an=False))
            if dich_vu == "ai84":
                the = next((x for x in _cac_the(t["cong"]) if _la_ai84(x.get("url", ""))), None)
                if the and ("/login" in the["url"] or "/register" in the["url"]):
                    dang_nhap = "CHƯA ĐĂNG NHẬP"
                elif the:
                    dang_nhap = "HOẠT ĐỘNG"
                    if (not t.get("tai_khoan") and t["id"] not in _dang_kiem
                            and time.time() - _tu_kiem_luc.get(t["id"], 0) > 8):
                        _tu_kiem_luc[t["id"]] = time.time()
                        # vừa đăng nhập xong: tự đọc tên + tín dụng một lần, không tải lại trang, xong thì cho chạy ngầm
                        threading.Thread(target=lambda m=t["id"]: kiem_tk(m, tai_lai=False, an_khi_xong=True), daemon=True).start()
                    if not t.get("tai_khoan"):
                        dang_nhap = t.get("dang_nhap", "CHƯA KIỂM TRA")  # chưa đọc được tên: chưa chắc đã vào
            elif ((DICH_VU[dich_vu].get("kiem") or dich_vu == "gensuite") and hien and t.get("dang_nhap") != "HOẠT ĐỘNG"
                    and t["id"] not in _dang_kiem and time.time() - _tu_kiem_luc.get(t["id"], 0) > 15):
                # cửa sổ đang hiện để đăng nhập: thỉnh thoảng dò, vào được rồi thì tự cho chạy ngầm
                _tu_kiem_luc[t["id"]] = time.time()
                threading.Thread(target=lambda m=t["id"]: kiem_tk(m, tai_lai=False, an_khi_xong=True), daemon=True).start()
            elif (dich_vu == "chrome" and hien and t.get("dang_nhap") != "HOẠT ĐỘNG" and t["id"] not in _dang_kiem
                    and time.time() - _tu_kiem_luc.get(t["id"], 0) > 5):
                # cửa sổ đang hiện để đăng nhập Google: dò cookie, vào được rồi thì tự cho chạy ngầm
                _tu_kiem_luc[t["id"]] = time.time()
                threading.Thread(target=lambda m=t["id"]: kiem_tk(m, tai_lai=False, an_khi_xong=True), daemon=True).start()
        ket.append({**t, "bat": t.get("bat", True), "dang_nhap": dang_nhap, "dang_chay": song, "dang_hien": hien,
                    "dang_kiem": t["id"] in _dang_kiem, "dang_dung": t["id"] == dang_dung,
                    "dung_hom_nay": (max(0, t["dau_ngay"] - t["tin_dung"])
                                     if t.get("ngay") == datetime.now().strftime("%Y-%m-%d")
                                     and t.get("dau_ngay") is not None and t.get("tin_dung") is not None else None)})
    return ket


def _co_phien_chatgpt(cong: int) -> bool:
    """Chrome ở cổng này đang chạy và có cookie phiên đăng nhập ChatGPT."""
    if not cdp_song(cong):
        return False
    td = None
    try:
        td = TrinhDuyet(cong)
        ck = td.goi("Storage.getCookies").get("cookies", [])
        return any("chatgpt.com" in c.get("domain", "") and "session-token" in c.get("name", "") for c in ck)
    except Exception:
        return False
    finally:
        if td:
            td.dong()


def chrome_chatgpt() -> tuple[Path, int]:
    """Chrome dùng cho ChatGPT tự động: tài khoản ChatGPT đang chọn, rồi các tài khoản ChatGPT / Chrome
    khác, rồi Chrome riêng mặc định. Lấy cái đầu tiên đã đăng nhập ChatGPT; không có thì dùng mặc định."""
    ds = doc_tk()
    dang_dung = doc_cd_tk("chatgpt").get("dang_dung")
    ung_vien = [t for t in ds if t["id"] == dang_dung]
    ung_vien += [t for t in ds if t.get("dich_vu") == "chatgpt" and t["id"] != dang_dung and t.get("bat", True)]
    ung_vien += [t for t in ds if t.get("dich_vu") == "chrome" and t.get("bat", True)]
    cap = [(THU_MUC_TK / t["id"], int(t["cong"])) for t in ung_vien if t.get("cong")] + [(HO_SO, CONG_CDP)]
    for ho_so, cong in cap:
        if _co_phien_chatgpt(cong):
            return ho_so, cong
    return HO_SO, CONG_CDP


def mo_tk(ma: str, hien: bool) -> None:
    tk = tim_tk(ma)
    dv_cd = DICH_VU.get(tk["dich_vu"], {})
    url = dv_cd.get("url", "about:blank")
    if hien and tk.get("dang_nhap") != "HOẠT ĐỘNG" and dv_cd.get("url_dang_nhap"):
        url = dv_cd["url_dang_nhap"]  # hiện ra để đăng nhập: vào thẳng trang đăng nhập
    mo_chrome(hien, THU_MUC_TK / tk["id"], tk["cong"], url)
    if not _cac_the(tk["cong"]):  # Chrome còn chạy nhưng anh đã đóng hết cửa sổ: mở lại một cửa sổ
        _tao_the(tk["cong"], url, hien)
    ghi(("Hiện" if hien else "Chạy ngầm") + f" tài khoản {tk['ten']} ({tk['dich_vu']}).")


def bat_tk(ma: str, bat: bool) -> None:
    """BẬT = tài khoản được dùng, Chrome chạy ngầm; TẮT = tắt Chrome của nó (vẫn giữ đăng nhập)."""
    _sua_tk(ma, bat=bool(bat))
    if bat:
        mo_tk(ma, hien=False)
    else:
        dong_tk(ma)


def them_tk(dich_vu: str, ten: str) -> dict:
    if dich_vu not in DICH_VU:
        raise ValueError("Dịch vụ không hỗ trợ.")
    with _tk_khoa:
        ds = doc_tk()
        ma = "%s-%s" % (dich_vu, os.urandom(3).hex())
        cong = max([t["cong"] for t in ds] + [CONG_TK_DAU - 1]) + 1
        so = sum(1 for t in ds if t.get("dich_vu") == dich_vu) + 1
        tk = {"id": ma, "dich_vu": dich_vu, "ten": (ten or "").strip() or f"{DICH_VU[dich_vu]['ten']} {so}", "cong": cong,
              "tao": datetime.now().strftime("%Y-%m-%d %H:%M")}
        ds.append(tk)
        ghi_tk(ds)
    mo_tk(ma, hien=True)  # hiện ngay để người dùng TỰ đăng nhập
    return tk


def doc_cookie(chu: str, may_mac_dinh: str) -> list[dict]:
    """Đọc cookie người dùng dán: JSON của Cookie-Editor, tệp cookies.txt (Netscape) hoặc chuỗi 'a=b; c=d'."""
    chu = chu.strip()
    ket: list[dict] = []
    if chu.startswith("[") or chu.startswith("{"):
        ds = json.loads(chu)
        if isinstance(ds, dict):
            ds = ds.get("cookies") or [ds]
        ss = {"no_restriction": "None", "none": "None", "lax": "Lax", "strict": "Strict"}
        for c in ds:
            if not isinstance(c, dict) or not c.get("name"):
                continue
            m = {"name": str(c["name"]), "value": str(c.get("value", "")),
                 "domain": c.get("domain") or may_mac_dinh, "path": c.get("path") or "/",
                 "secure": bool(c.get("secure")), "httpOnly": bool(c.get("httpOnly"))}
            han = c.get("expirationDate") or c.get("expires")
            if isinstance(han, (int, float)) and han > 0:
                m["expires"] = float(han)
            kieu = ss.get(str(c.get("sameSite", "")).lower())
            if kieu and (kieu != "None" or m["secure"]):
                m["sameSite"] = kieu
            ket.append(m)
    elif "\t" in chu:
        for dong in chu.splitlines():
            o = dong.split("\t")
            if len(o) >= 7 and not (dong.startswith("#") and not dong.startswith("#HttpOnly_")):
                m = {"name": o[5], "value": o[6], "domain": o[0].replace("#HttpOnly_", ""), "path": o[2] or "/",
                     "secure": o[3].upper() == "TRUE", "httpOnly": dong.startswith("#HttpOnly_")}
                if o[4].isdigit() and int(o[4]) > 0:
                    m["expires"] = float(o[4])
                ket.append(m)
    else:
        for cap in chu.replace("\n", ";").split(";"):
            if "=" in cap:
                ten, _, gia = cap.strip().partition("=")
                if ten:
                    ket.append({"name": ten, "value": gia, "domain": may_mac_dinh, "path": "/", "secure": True})
    if not ket:
        raise ValueError("Không đọc được cookie nào từ nội dung đã dán.")
    return ket


def them_tk_cookie(dich_vu: str, ten: str, cookie: str) -> dict:
    """Tạo tài khoản mới rồi nạp cookie người dùng dán vào hồ sơ Chrome của nó (chạy ngầm)."""
    if dich_vu not in DICH_VU:
        raise ValueError("Dịch vụ không hỗ trợ.")
    url = DICH_VU[dich_vu]["url"]
    may = re.sub(r"^https?://", "", url).split("/")[0]
    ds_cookie = doc_cookie(cookie, may)
    with _tk_khoa:
        ds = doc_tk()
        ma = "%s-%s" % (dich_vu, os.urandom(3).hex())
        cong = max([x["cong"] for x in ds] + [CONG_TK_DAU - 1]) + 1
        so = sum(1 for x in ds if x.get("dich_vu") == dich_vu) + 1
        tk = {"id": ma, "dich_vu": dich_vu, "ten": (ten or "").strip() or f"{DICH_VU[dich_vu]['ten']} {so} (cookie)",
              "cong": cong, "tao": datetime.now().strftime("%Y-%m-%d %H:%M")}
        ds.append(tk)
        ghi_tk(ds)
    mo_chrome(False, THU_MUC_TK / ma, cong, "about:blank")
    td = TrinhDuyet(cong)
    try:
        td.goi("Storage.setCookies", {"cookies": ds_cookie})
    finally:
        td.dong()
    requests.put(f"http://127.0.0.1:{cong}/json/new?{url}", timeout=10, proxies=KHONG_PROXY)
    ghi(f"Đã thêm tài khoản {tk['ten']} bằng cookie ({len(ds_cookie)} cookie).")  # không ghi giá trị cookie
    return tk


def dong_tk(ma: str) -> None:
    tk = tim_tk(ma)
    if cdp_song(tk["cong"]):
        td = TrinhDuyet(tk["cong"])
        try:
            td.ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
            time.sleep(1.5)
        finally:
            td.dong()
        ghi(f"Đã tắt Chrome của tài khoản {tk['ten']}.")


def xoa_tk(ma: str) -> None:
    """Xoá tài khoản khỏi danh sách và xoá hồ sơ đăng nhập của nó (không khôi phục được)."""
    import shutil
    tk = tim_tk(ma)
    dong_tk(ma)
    with _tk_khoa:
        ghi_tk([t for t in doc_tk() if t["id"] != ma])
    thu_muc = (THU_MUC_TK / tk["id"]).resolve()
    if thu_muc.parent == THU_MUC_TK.resolve() and thu_muc.exists():
        for _ in range(5):
            shutil.rmtree(thu_muc, ignore_errors=True)
            if not thu_muc.exists():
                break
            time.sleep(1)
    ghi(f"Đã xoá tài khoản {tk['ten']}.")


def doi_ten_tk(ma: str, ten: str) -> None:
    with _tk_khoa:
        ds = doc_tk()
        for t in ds:
            if t["id"] == ma and ten.strip():
                t["ten"] = ten.strip()
        ghi_tk(ds)


# --------------------------------------------------------------------------- máy chủ web (chỉ trên máy này)
class XuLy(BaseHTTPRequestHandler):
    server_version = "ChatGPTTuDong/1.0"

    def log_message(self, *_a) -> None:  # im lặng
        pass

    def _gui(self, ma: int, than: bytes, loai: str) -> None:
        self.send_response(ma)
        self.send_header("Content-Type", loai)
        self.send_header("Content-Length", str(len(than)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(than)

    def _json(self, du_lieu: dict, ma: int = 200) -> None:
        self._gui(ma, json.dumps(du_lieu, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _hop_le(self) -> bool:
        may = (self.headers.get("Host") or "").split(":")[0]
        if may not in ("127.0.0.1", "localhost"):
            return False
        nguon = self.headers.get("Origin")
        return nguon is None or nguon in NGUON_DUOC_PHEP

    def do_GET(self) -> None:
        if not self._hop_le():
            return self._json({"ok": False, "loi": "Từ chối."}, 403)
        duong = self.path.split("?")[0]
        if duong in ("/", "/index.html"):
            return self._gui(200, (THU_MUC / "trang.html").read_bytes(), "text/html; charset=utf-8")
        if duong == "/trang-thai":
            tt = MAY.trang_thai()
            tt["trang"] = doc_trang()
            tt["the_dang_mo"] = cac_the_dang_mo() if tt["chrome"] else []
            return self._json(tt)
        self._json({"ok": False, "loi": "Không có trang này."}, 404)

    def do_POST(self) -> None:
        if not self._hop_le() or "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._json({"ok": False, "loi": "Từ chối."}, 403)
        try:
            dai = int(self.headers.get("Content-Length") or 0)
            tham = json.loads(self.rfile.read(dai).decode("utf-8") or "{}")
        except ValueError:
            return self._json({"ok": False, "loi": "Dữ liệu gửi lên hỏng."}, 400)
        duong = self.path.split("?")[0]
        try:
            if duong == "/chay":
                return self._json(MAY.bat_dau(tham))
            if duong == "/dung":
                MAY.co_dung.set()
                return self._json({"ok": True})
            if duong == "/cua-so":
                mo_chrome(hien=bool(tham.get("hien")))
                return self._json({"ok": True})
            if duong == "/song":
                return self._json({"ok": True})
            if duong == "/tai-khoan":
                return self._json({"ok": True, "tai_khoan": ds_tk(tham.get("dich_vu", "")),
                                   "cai_dat": doc_cd_tk(tham.get("dich_vu", ""))})
            if duong == "/tai-khoan/them":
                return self._json({"ok": True, "tk": them_tk(tham.get("dich_vu", ""), tham.get("ten", ""))})
            if duong == "/tai-khoan/them-cookie":
                return self._json({"ok": True, "tk": them_tk_cookie(tham.get("dich_vu", ""), tham.get("ten", ""), tham.get("cookie", ""))})
            if duong == "/tai-khoan/chon":
                chon_tk(tham.get("id", ""))
                return self._json({"ok": True})
            if duong == "/tai-khoan/tu-chuyen":
                ghi_cd_tk(tham.get("dich_vu", ""), tu_chuyen=bool(tham.get("bat")))
                tu_chuyen_tk(tham.get("dich_vu", ""))
                return self._json({"ok": True})
            if duong == "/tai-khoan/kiem":
                kiem_tk(tham.get("id", ""))
                return self._json({"ok": True})
            if duong == "/tai-khoan/kiem-tat-ca":
                kiem_tat_ca(tham.get("dich_vu", ""))
                return self._json({"ok": True})
            if duong == "/tai-khoan/bat":
                bat_tk(tham.get("id", ""), bool(tham.get("bat")))
                return self._json({"ok": True})
            if duong == "/tai-khoan/mo":
                hien = bool(tham.get("hien"))
                if tham.get("dao"):  # nút 🌐: xét trạng thái THẬT lúc bấm (bảng trên app có thể chậm vài giây)
                    hien = not _dang_hien(tim_tk(tham.get("id", ""))["cong"])
                mo_tk(tham.get("id", ""), hien)
                return self._json({"ok": True})
            if duong == "/tai-khoan/dong":
                dong_tk(tham.get("id", ""))
                return self._json({"ok": True})
            if duong == "/tai-khoan/xoa":
                xoa_tk(tham.get("id", ""))
                return self._json({"ok": True})
            if duong == "/tai-khoan/doi-ten":
                doi_ten_tk(tham.get("id", ""), tham.get("ten", ""))
                return self._json({"ok": True})
            if duong == "/trang/them":
                return self._json({"ok": True, "trang": them_trang(tham.get("ten", ""), tham.get("url", ""))})
            if duong == "/trang/xoa":
                return self._json({"ok": True, "trang": xoa_trang(tham.get("url", ""))})
            if duong == "/trang/mo":
                mo_trang(tham.get("url", ""), bool(tham.get("hien")))
                return self._json({"ok": True})
            if duong == "/mo-thu-muc":
                dich = MAY.thu_muc or str(thu_muc_luu_mac_dinh())
                Path(dich).mkdir(parents=True, exist_ok=True)
                os.startfile(dich)  # noqa: S606 — thư mục kết quả của chính công cụ
                return self._json({"ok": True})
        except Exception as exc:
            return self._json({"ok": False, "loi": str(exc)})
        self._json({"ok": False, "loi": "Không có lệnh này."}, 404)


def main() -> int:
    try:
        may_chu = ThreadingHTTPServer(("127.0.0.1", CONG_WEB), XuLy)
    except OSError:
        print(f"Cổng {CONG_WEB} đang bận: công cụ đã chạy sẵn rồi.")
        return 0
    ghi(f"ChatGPT tự động sẵn sàng ở http://127.0.0.1:{CONG_WEB}")
    try:
        may_chu.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
