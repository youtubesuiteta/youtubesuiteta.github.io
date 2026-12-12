# -*- coding: utf-8 -*-
"""VNC — quản lý hồ sơ trình duyệt (profile) trong Youtube Suite AI, viết riêng 09/12/2026.

Mỗi profile = một thư mục dữ liệu Chrome riêng + proxy riêng + múi giờ / ngôn ngữ / vị trí / độ phân giải riêng.
Chỉ nghe 127.0.0.1:8775. Cần websocket-client + requests (đã có trong thư mục python của app).

Dữ liệu: data/profiles.json · data/running.json · data/p/<id>/ (dữ liệu Chrome)
Giới hạn (nói thật): đây là Chrome thật tách biệt + đổi vùng (IP, múi giờ, ngôn ngữ, GPS, WebRTC);
KHÔNG giả dấu vân tay thiết bị (canvas, WebGL, phần cứng).
"""
import base64
import hashlib
import hmac
import json
import os
import random
import re
import select
import shutil
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

THU_MUC = Path(__file__).resolve().parent
GOC = Path(os.environ.get("YTS_VNC_DU_LIEU") or (THU_MUC / "data"))
CONG = int(os.environ.get("YTS_VNC_CONG") or 8775)
KHONG_CUA_SO = 0x08000000 if os.name == "nt" else 0
_khoa = threading.RLock()
_mo = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# mã nước -> (ngôn ngữ trình duyệt, danh sách Accept-Language)
NUOC = {
    "US": ("en-US", "en-US,en;q=0.9"), "GB": ("en-GB", "en-GB,en;q=0.9"), "CA": ("en-CA", "en-CA,en;q=0.9"),
    "AU": ("en-AU", "en-AU,en;q=0.9"), "DE": ("de-DE", "de-DE,de;q=0.9,en;q=0.5"),
    "FR": ("fr-FR", "fr-FR,fr;q=0.9,en;q=0.5"), "ES": ("es-ES", "es-ES,es;q=0.9,en;q=0.5"),
    "MX": ("es-MX", "es-MX,es;q=0.9,en;q=0.5"), "AR": ("es-AR", "es-AR,es;q=0.9,en;q=0.5"),
    "CO": ("es-CO", "es-CO,es;q=0.9,en;q=0.5"), "CL": ("es-CL", "es-CL,es;q=0.9,en;q=0.5"),
    "PE": ("es-PE", "es-PE,es;q=0.9,en;q=0.5"), "BR": ("pt-BR", "pt-BR,pt;q=0.9,en;q=0.5"),
    "PT": ("pt-PT", "pt-PT,pt;q=0.9,en;q=0.5"), "IT": ("it-IT", "it-IT,it;q=0.9,en;q=0.5"),
    "NL": ("nl-NL", "nl-NL,nl;q=0.9,en;q=0.5"), "PL": ("pl-PL", "pl-PL,pl;q=0.9,en;q=0.5"),
    "TR": ("tr-TR", "tr-TR,tr;q=0.9,en;q=0.5"), "RU": ("ru-RU", "ru-RU,ru;q=0.9,en;q=0.5"),
    "UA": ("uk-UA", "uk-UA,uk;q=0.9,en;q=0.5"), "JP": ("ja-JP", "ja-JP,ja;q=0.9,en;q=0.5"),
    "KR": ("ko-KR", "ko-KR,ko;q=0.9,en;q=0.5"), "TH": ("th-TH", "th-TH,th;q=0.9,en;q=0.5"),
    "VN": ("vi-VN", "vi-VN,vi;q=0.9,en;q=0.5"), "ID": ("id-ID", "id-ID,id;q=0.9,en;q=0.5"),
    "IN": ("en-IN", "en-IN,en;q=0.9"), "PH": ("en-PH", "en-PH,en;q=0.9"), "SE": ("sv-SE", "sv-SE,sv;q=0.9,en;q=0.5"),
    "AT": ("de-AT", "de-AT,de;q=0.9,en;q=0.5"), "CH": ("de-CH", "de-CH,de;q=0.9,en;q=0.5"),
}


class Loi(Exception):
    pass


# --------------------------------------------------------------------------- dữ liệu
def doc_json(tep: Path, mac_dinh):
    try:
        return json.loads(tep.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return mac_dinh


def ghi_json(tep: Path, du_lieu) -> None:
    tep.parent.mkdir(parents=True, exist_ok=True)
    tam = tep.with_suffix(".tam")
    tam.write_text(json.dumps(du_lieu, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tam, tep)


def kho() -> dict:
    d = doc_json(GOC / "profiles.json", {})
    d.setdefault("profiles", [])
    d.setdefault("groups", [])
    return d


def luu_kho(d: dict) -> None:
    ghi_json(GOC / "profiles.json", d)


def mac_ngau_nhien() -> str:
    b = [random.randint(0, 255) for _ in range(6)]
    b[0] = (b[0] | 2) & 0xFE  # địa chỉ tự đặt, đơn hướng
    return ":".join("%02X" % x for x in b)


CAC_TRUONG = ("name", "note", "tags", "group", "proxy", "tz", "lang", "accept", "country", "lat", "lon",
              "width", "height", "start_url")


def lam_sach(tham: dict) -> dict:
    p = {}
    p["name"] = str(tham.get("name") or "").strip()[:80]
    p["note"] = str(tham.get("note") or "").strip()[:200]
    p["tags"] = [str(t).strip()[:30] for t in (tham.get("tags") or []) if str(t).strip()][:10]
    p["group"] = str(tham.get("group") or "").strip()[:60]
    p["proxy"] = str(tham.get("proxy") or "").strip()[:300]
    p["tz"] = str(tham.get("tz") or "").strip()[:60]
    p["lang"] = str(tham.get("lang") or "").strip()[:20]
    p["accept"] = str(tham.get("accept") or "").strip()[:80]
    p["country"] = str(tham.get("country") or "").strip().upper()[:2]
    p["start_url"] = str(tham.get("start_url") or "").strip()[:300]
    for k in ("lat", "lon"):
        try:
            p[k] = float(tham[k]) if tham.get(k) not in (None, "") else None
        except (TypeError, ValueError):
            p[k] = None
    for k, mac_dinh in (("width", 1280), ("height", 800)):
        try:
            p[k] = max(320, min(7680, int(tham.get(k) or mac_dinh)))
        except (TypeError, ValueError):
            p[k] = mac_dinh
    if not p["name"]:
        raise Loi("Tên profile không được để trống.")
    return p


def tim(d: dict, ma: str) -> dict:
    for p in d["profiles"]:
        if p["id"] == ma:
            return p
    raise Loi("Không có profile này.")


# --------------------------------------------------------------------------- proxy
def tach_proxy(chuoi: str):
    """Nhận host:port, host:port:user:pass, user:pass@host:port, http://... → (host, cổng, user, mật khẩu) hoặc None."""
    # Dán sao cũng nhận: bỏ khoảng trắng/xuống dòng thừa, lấy dòng đầu có chữ, chấp nhận cả dấu cách/tab/| thay cho ":"
    dong = [d.strip() for d in str(chuoi or "").replace("\r", "\n").split("\n") if d.strip()]
    if not dong:
        return None
    s = dong[0]
    for tien in ("http://", "https://"):
        if s.lower().startswith(tien):
            s = s[len(tien):]
    if s.lower().startswith("socks"):
        raise Loi("Proxy này là SOCKS — VNC hiện chỉ chạy proxy HTTP. Lấy bản HTTP ở trang bán proxy.")
    s = s.rstrip("/")
    user = pw = ""
    if "@" in s:
        cred, _, s = s.rpartition("@")
        user, _, pw = cred.partition(":")
        parts = s.split(":")
    else:
        parts = [x for x in re.split(r"[:\s|;,]+", s) if x]
    la_cong = lambda x: x.isdigit() and 0 < int(x) < 65536
    la_host = lambda x: bool(re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}|[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+|localhost", x))
    if len(parts) == 2:
        host, cong = parts
    elif len(parts) == 4 and not user:
        if la_host(parts[0]) and la_cong(parts[1]):
            host, cong, user, pw = parts          # host:cổng:user:mật khẩu
        elif la_host(parts[2]) and la_cong(parts[3]):
            user, pw, host, cong = parts          # user:mật khẩu:host:cổng
        else:
            raise Loi("Không nhận ra proxy. Dán dạng host:cổng:user:mật khẩu.")
    else:
        raise Loi("Không nhận ra proxy. Dán dạng host:cổng:user:mật khẩu.")
    if not la_cong(cong):
        raise Loi("Cổng proxy phải là số.")
    return host.strip(), int(cong), user, pw


def chuan_proxy(chuoi: str) -> str:
    """Đưa mọi kiểu dán về một dạng lưu: host:cổng hoặc host:cổng:user:mật khẩu."""
    t = tach_proxy(chuoi)
    if not t:
        return ""
    host, cong, user, pw = t
    return "%s:%d:%s:%s" % (host, cong, user, pw) if user else "%s:%d" % (host, cong)


class _CauNoi(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _bom(a, b):
    try:
        while True:
            r, _, _ = select.select([a, b], [], [], 120)
            if not r:
                return
            for s in r:
                du = s.recv(65536)
                if not du:
                    return
                (b if s is a else a).sendall(du)
    except OSError:
        return
    finally:
        for s in (a, b):
            try:
                s.close()
            except OSError:
                pass


def mo_cau_noi(host, cong, user, pw):
    """Máy chủ proxy cục bộ: nhận từ Chrome (không cần mật khẩu), chuyển lên proxy thật kèm đăng nhập."""
    auth = base64.b64encode(("%s:%s" % (user, pw)).encode()).decode()

    class XuLy(socketserver.BaseRequestHandler):
        def handle(self):
            kh = self.request
            try:
                kh.settimeout(30)
                dem = b""
                while b"\r\n\r\n" not in dem and len(dem) < 65536:
                    du = kh.recv(8192)
                    if not du:
                        return
                    dem += du
                dau, _, thua = dem.partition(b"\r\n\r\n")
                dong = dau.split(b"\r\n")
                la_connect = dong[0].upper().startswith(b"CONNECT ")
                giu = [d for d in dong[1:] if not d.lower().startswith((b"proxy-authorization:", b"proxy-connection:"))]
                giu.append(b"Proxy-Authorization: Basic " + auth.encode())
                if not la_connect:
                    giu.append(b"Proxy-Connection: close")
                len_ = socket.create_connection((host, cong), timeout=20)
                len_.sendall(b"\r\n".join([dong[0]] + giu) + b"\r\n\r\n" + thua)
                kh.settimeout(None)
                len_.settimeout(None)
                _bom(kh, len_)
            except OSError:
                pass

    may = _CauNoi(("127.0.0.1", 0), XuLy)
    threading.Thread(target=may.serve_forever, daemon=True).start()
    return may, may.server_address[1]


def co_nuoc(cc: str):
    """Cờ nước: tải một lần từ flagcdn rồi lưu ở data/flags/, các lần sau đọc trên máy (không cần mạng)."""
    import re
    import requests
    cc = (cc or "").lower()
    if not re.fullmatch(r"[a-z]{2}", cc):
        return None
    tep = GOC / "flags" / (cc + ".png")
    if not tep.is_file():
        try:
            r = requests.get("https://flagcdn.com/28x21/%s.png" % cc, timeout=10)
            if r.status_code != 200 or not r.content[:4] == bytes([0x89, 0x50, 0x4E, 0x47]):
                return None
            tep.parent.mkdir(parents=True, exist_ok=True)
            tep.write_bytes(r.content)
        except Exception:
            return None
    return tep.read_bytes()


def lay_vung(proxy: str) -> dict:
    """Hỏi IP của proxy thuộc nước/thành phố nào → gợi ý múi giờ, ngôn ngữ, vị trí."""
    import requests
    t = tach_proxy(proxy)
    ds = {}
    if t:
        host, cong, user, pw = t
        cred = "%s:%s@" % (urllib.parse.quote(user), urllib.parse.quote(pw)) if user else ""
        u = "http://%s%s:%d" % (cred, host, cong)
        ds = {"http": u, "https": u}
    try:
        r = requests.get("http://ip-api.com/json/?fields=status,message,country,countryCode,city,lat,lon,timezone,query",
                         proxies=ds or None, timeout=20)
        if r.status_code == 407:
            raise Loi("Proxy KHÔNG nhận user/mật khẩu này (sai mật khẩu, chưa kích hoạt hoặc hết hạn).")
        j = r.json()
    except Loi:
        raise
    except Exception as exc:
        raise Loi("Proxy không vào được mạng (chết hoặc sai địa chỉ): %s" % str(exc)[:120])
    if j.get("status") != "success":
        raise Loi("Dịch vụ dò vùng báo lỗi: %s" % j.get("message"))
    cc = j.get("countryCode", "")
    ngon, accept = NUOC.get(cc, ("en-US", "en-US,en;q=0.9"))
    return {"ip": j.get("query"), "country": cc, "ten_nuoc": j.get("country"), "city": j.get("city"),
            "tz": j.get("timezone"), "lat": j.get("lat"), "lon": j.get("lon"), "lang": ngon, "accept": accept}


# --------------------------------------------------------------------------- chạy Chrome
def tim_chrome() -> str:
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"):
        if os.path.exists(p):
            return p
    raise Loi("Không thấy Chrome trên máy.")


def cong_trong() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def pid_song(pid: int) -> bool:
    if not pid:
        return False
    try:
        r = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], capture_output=True, text=True,
                           creationflags=KHONG_CUA_SO, timeout=10)
        return str(pid) in r.stdout
    except Exception:
        return False


CHAY = {}  # id -> {pid, port, proc, cau}


def doc_chay() -> dict:
    d = doc_json(GOC / "running.json", {})
    for ma, t in list(d.items()):
        if not pid_song(int(t.get("pid") or 0)):
            d.pop(ma)
    return d


def dang_chay(ma: str) -> bool:
    t = CHAY.get(ma)
    if t and t.get("proc") is not None and t["proc"].poll() is None:
        return True
    if ma in doc_chay():
        return True
    CHAY.pop(ma, None)
    return False


def luu_chay() -> None:
    ghi_json(GOC / "running.json", {m: {"pid": t["pid"], "port": t["port"]} for m, t in CHAY.items()})


def dieu_khien(p: dict, cong: int) -> None:
    """Nối CDP vào Chrome: mọi tab (kể cả tab mới) bị giữ lại, đặt múi giờ/ngôn ngữ/GPS rồi mới cho chạy."""
    import requests
    import websocket
    ua = ""
    ws = None
    for _ in range(60):
        try:
            v = requests.get("http://127.0.0.1:%d/json/version" % cong, timeout=2).json()
            ws = websocket.create_connection(v["webSocketDebuggerUrl"], timeout=5, origin="http://127.0.0.1")
            ua = v.get("User-Agent", "").replace("HeadlessChrome", "Chrome")
            break
        except Exception:
            time.sleep(0.5)
    if ws is None:
        return
    ma = [0]

    def gui(ten, tham=None, phien=None):
        ma[0] += 1
        m = {"id": ma[0], "method": ten, "params": tham or {}}
        if phien:
            m["sessionId"] = phien
        ws.send(json.dumps(m))

    def ap_dung(phien):
        if p.get("tz"):
            gui("Emulation.setTimezoneOverride", {"timezoneId": p["tz"]}, phien)
        if p.get("lang"):
            gui("Emulation.setLocaleOverride", {"locale": p["lang"]}, phien)
        if p.get("lat") is not None and p.get("lon") is not None:
            gui("Emulation.setGeolocationOverride", {"latitude": p["lat"], "longitude": p["lon"], "accuracy": 50}, phien)
        if ua and (p.get("accept") or p.get("lang")):
            # bỏ ";q=0.9": Chrome tự thêm q vào header, để lại thì navigator.languages bị lộ chuỗi "de;q=0.9"
            ngon = re.sub(r";\s*q=[\d.]+", "", p.get("accept") or p["lang"])
            gui("Emulation.setUserAgentOverride", {"userAgent": ua, "acceptLanguage": ngon}, phien)

    try:
        gui("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True})
        gui("Target.getTargets")
        da = set()
        ws.settimeout(2)
        while True:
            try:
                tin = json.loads(ws.recv())
            except websocket.WebSocketTimeoutException:
                continue
            if tin.get("method") == "Target.attachedToTarget":
                phien = tin["params"]["sessionId"]
                loai = tin["params"]["targetInfo"].get("type")
                if loai == "page":
                    ap_dung(phien)
                gui("Runtime.runIfWaitingForDebugger", None, phien)
            elif "result" in tin and "targetInfos" in tin.get("result", {}):
                for t in tin["result"]["targetInfos"]:
                    if t.get("type") == "page" and t["targetId"] not in da:
                        da.add(t["targetId"])
                        gui("Target.attachToTarget", {"targetId": t["targetId"], "flatten": True})
    except Exception:
        return


def khoi_dong(ma: str) -> dict:
    with _khoa:
        d = kho()
        p = tim(d, ma)
        if dang_chay(ma):
            raise Loi("Profile đang chạy rồi.")
        thu = GOC / "p" / ma
        thu.mkdir(parents=True, exist_ok=True)
        cong = cong_trong()
        args = [tim_chrome(), "--user-data-dir=" + str(thu), "--remote-debugging-port=%d" % cong,
                "--remote-allow-origins=*", "--no-first-run", "--no-default-browser-check",
                "--window-size=%d,%d" % (p["width"], p["height"]),
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--webrtc-ip-handling-policy=disable_non_proxied_udp"]
        if p.get("lang"):
            args.append("--lang=" + p["lang"])
        cau = None
        t = tach_proxy(p.get("proxy"))
        if t and t[2]:
            # Thử proxy trước: sai mật khẩu thì báo thẳng, không mở Chrome để hiện bảng đòi mật khẩu khó hiểu
            try:
                import requests
                u = "http://%s:%s@%s:%d" % (urllib.parse.quote(t[2]), urllib.parse.quote(t[3]), t[0], t[1])
                if requests.get("http://api.ipify.org", proxies={"http": u}, timeout=10).status_code == 407:
                    raise Loi("Proxy %s KHÔNG nhận user/mật khẩu (sai, chưa kích hoạt hoặc hết hạn). "
                              "Bấm “Dán proxy” dán lại proxy đúng." % t[0])
            except Loi:
                raise
            except Exception:
                pass  # mạng chập chờn thì vẫn mở
        if t:
            host, cp, user, pw = t
            if user:
                cau, cong_cau = mo_cau_noi(host, cp, user, pw)
                args.append("--proxy-server=http://127.0.0.1:%d" % cong_cau)
            else:
                args.append("--proxy-server=http://%s:%d" % (host, cp))
            args.append("--proxy-bypass-list=<-loopback>")
        args.append(p.get("start_url") or "about:blank")
        proc = subprocess.Popen(args, close_fds=True)
        CHAY[ma] = {"pid": proc.pid, "port": cong, "proc": proc, "cau": cau}
        luu_chay()
        threading.Thread(target=dieu_khien, args=(dict(p), cong), daemon=True).start()
        p["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
        luu_kho(d)
    return {"ok": True}


def tat(ma: str) -> None:
    with _khoa:
        t = CHAY.pop(ma, None)
        pid = (t or {}).get("pid") or int((doc_chay().get(ma) or {}).get("pid") or 0)
        if pid:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=KHONG_CUA_SO)
        if t and t.get("cau"):
            try:
                t["cau"].shutdown()
                t["cau"].server_close()
            except Exception:
                pass
        luu_chay()


# --------------------------------------------------------------------------- 2FA
def totp(bi_mat: str, buoc=30, so=6) -> dict:
    s = "".join(bi_mat.split()).upper()
    try:
        khoa = base64.b32decode(s + "=" * (-len(s) % 8))
    except Exception:
        raise Loi("Khoá 2FA phải là chuỗi base32 (chữ A–Z và số 2–7).")
    n = int(time.time()) // buoc
    h = hmac.new(khoa, struct.pack(">Q", n), hashlib.sha1).digest()
    o = h[-1] & 15
    ma = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** so)
    return {"ma": str(ma).zfill(so), "con_lai": buoc - int(time.time()) % buoc}


# --------------------------------------------------------------------------- tác vụ
def trang_thai() -> dict:
    d = kho()
    chay = doc_chay()
    for p in d["profiles"]:
        p["running"] = dang_chay(p["id"])
    return {"ok": True, "profiles": d["profiles"], "groups": d["groups"], "chrome": bool(tim_chrome())}


def luu_profile(tham: dict) -> dict:
    with _khoa:
        d = kho()
        moi = lam_sach(tham)
        moi["proxy"] = chuan_proxy(moi["proxy"])  # kiểm dạng + đưa về một dạng
        ma = str(tham.get("id") or "")
        mo_lai = False
        if ma:
            p = tim(d, ma)
            cu = {k: p.get(k) for k in ("proxy", "lang", "width", "height")}
            p.update(moi)
            mo_lai = dang_chay(ma) and cu != {k: p.get(k) for k in cu}
        else:
            p = dict(moi, id=uuid.uuid4().hex[:10], mac=mac_ngau_nhien(), created=time.strftime("%Y-%m-%d %H:%M:%S"))
            d["profiles"].append(p)
        if p["group"] and p["group"] not in d["groups"]:
            d["groups"].append(p["group"])
        luu_kho(d)
    if mo_lai:  # Chrome đang chạy giữ proxy cũ → tắt mở lại cho ăn cài đặt mới
        tat(p["id"])
        time.sleep(1)
        khoi_dong(p["id"])
    return {"ok": True, "id": p["id"], "mo_lai": mo_lai}


def dat_proxy(ma: str, chuoi: str) -> dict:
    """Dán proxy là xong: nhận mọi dạng, thử proxy, tự điền vùng, lưu, Chrome đang chạy thì mở lại."""
    proxy = chuan_proxy(chuoi)
    vung, canh_bao = None, ""
    try:
        vung = lay_vung(proxy) if proxy else None
    except Loi as exc:
        canh_bao = str(exc)
    with _khoa:
        p = dict(tim(kho(), ma))
    p["proxy"] = proxy
    if vung:
        p.update({k: vung[k] for k in ("tz", "country", "lang", "accept", "lat", "lon")})
    elif not proxy:
        p.update({"country": ""})
    kq = luu_profile(p)
    kq.update({"proxy": proxy, "vung": vung, "canh_bao": canh_bao})
    return kq


def xoa_profile(ma: str, xoa_du_lieu: bool) -> None:
    tat(ma)
    with _khoa:
        d = kho()
        tim(d, ma)
        d["profiles"] = [p for p in d["profiles"] if p["id"] != ma]
        luu_kho(d)
    if xoa_du_lieu:
        shutil.rmtree(GOC / "p" / ma, ignore_errors=True)


def nhom(tham: dict) -> None:
    with _khoa:
        d = kho()
        hanh = tham.get("hanh")
        ten = str(tham.get("ten") or "").strip()[:60]
        if not ten:
            raise Loi("Tên nhóm trống.")
        if hanh == "them":
            if ten not in d["groups"]:
                d["groups"].append(ten)
        elif hanh == "doi":
            moi = str(tham.get("moi") or "").strip()[:60]
            if not moi:
                raise Loi("Tên mới trống.")
            d["groups"] = [moi if g == ten else g for g in d["groups"]]
            for p in d["profiles"]:
                if p["group"] == ten:
                    p["group"] = moi
        elif hanh == "xoa":
            d["groups"] = [g for g in d["groups"] if g != ten]
            for p in d["profiles"]:
                if p["group"] == ten:
                    p["group"] = ""
        else:
            raise Loi("Lệnh nhóm lạ.")
        luu_kho(d)


def nhap(tham: dict) -> int:
    with _khoa:
        d = kho()
        so = 0
        for x in (tham.get("profiles") or []):
            try:
                moi = lam_sach(x)
            except Loi:
                continue
            p = dict(moi, id=uuid.uuid4().hex[:10], mac=str(x.get("mac") or mac_ngau_nhien()),
                     created=time.strftime("%Y-%m-%d %H:%M:%S"))
            d["profiles"].append(p)
            if p["group"] and p["group"] not in d["groups"]:
                d["groups"].append(p["group"])
            so += 1
        luu_kho(d)
        return so


def xuat() -> dict:
    d = kho()
    return {"profiles": [{k: v for k, v in p.items() if k in CAC_TRUONG + ("mac",)} for p in d["profiles"]],
            "groups": d["groups"]}


# --------------------------------------------------------------------------- máy chủ
class XuLy(BaseHTTPRequestHandler):
    def log_message(self, *_a):
        pass

    def _hop_le(self) -> bool:
        may = (self.headers.get("Host") or "").split(":")[0]
        if may not in ("127.0.0.1", "localhost"):
            return False
        nguon = self.headers.get("Origin")
        return nguon is None or nguon in ("http://127.0.0.1:%d" % CONG, "http://localhost:%d" % CONG)

    def _gui(self, ma, than, loai):
        self.send_response(ma)
        self.send_header("Content-Type", loai)
        self.send_header("Content-Length", str(len(than)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(than)

    def _json(self, du_lieu, ma=200):
        self._gui(ma, json.dumps(du_lieu, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        if not self._hop_le():
            return self._json({"ok": False}, 403)
        duong = self.path.split("?")[0]
        try:
            if duong == "/":
                return self._gui(200, (THU_MUC / "vnc.html").read_bytes(), "text/html; charset=utf-8")
            if duong.startswith("/flag/") and duong.endswith(".png"):
                png = co_nuoc(duong[6:-4])
                if png:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(png)))
                    self.send_header("Cache-Control", "max-age=86400")
                    self.end_headers()
                    self.wfile.write(png)
                    return
                return self._json({"ok": False}, 404)
            if duong == "/api/state":
                return self._json(trang_thai())
            if duong == "/api/export":
                return self._json(xuat())
        except Loi as exc:
            return self._json({"ok": False, "loi": str(exc)}, 400)
        except (BrokenPipeError, ConnectionError):
            return
        self._json({"ok": False, "loi": "Không có trang này."}, 404)

    def do_POST(self):
        if not self._hop_le() or "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._json({"ok": False, "loi": "Từ chối."}, 403)
        try:
            tham = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8") or "{}")
            duong = self.path.split("?")[0]
            if duong == "/song":
                return self._json({"ok": True})
            if duong == "/api/save":
                return self._json(luu_profile(tham))
            if duong == "/api/proxy":
                return self._json(dat_proxy(str(tham.get("id")), str(tham.get("proxy") or "")))
            if duong == "/api/delete":
                xoa_profile(str(tham.get("id")), bool(tham.get("du_lieu")))
                return self._json({"ok": True})
            if duong == "/api/start":
                return self._json(khoi_dong(str(tham.get("id"))))
            if duong == "/api/stop":
                tat(str(tham.get("id")))
                return self._json({"ok": True})
            if duong == "/api/group":
                nhom(tham)
                return self._json({"ok": True})
            if duong == "/api/detect":
                return self._json({"ok": True, "vung": lay_vung(str(tham.get("proxy") or ""))})
            if duong == "/api/totp":
                return self._json(dict(totp(str(tham.get("khoa") or "")), ok=True))
            if duong == "/api/import":
                return self._json({"ok": True, "so": nhap(tham)})
            if duong == "/api/open_dir":
                thu = GOC / "p" / str(tham.get("id"))
                thu.mkdir(parents=True, exist_ok=True)
                os.startfile(thu)  # noqa: S606 — thư mục dữ liệu của chính profile này
                return self._json({"ok": True})
        except (Loi, ValueError, KeyError) as exc:
            return self._json({"ok": False, "loi": str(exc)})
        self._json({"ok": False, "loi": "Không có lệnh này."}, 404)


def main() -> int:
    GOC.mkdir(parents=True, exist_ok=True)
    try:
        may_chu = ThreadingHTTPServer(("127.0.0.1", CONG), XuLy)
    except OSError:
        return 0  # đã chạy sẵn
    threading.Thread(target=lambda: [co_nuoc(c) for c in list(NUOC)], daemon=True).start()
    try:
        may_chu.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
