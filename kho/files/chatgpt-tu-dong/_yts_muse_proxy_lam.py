# -*- coding: utf-8 -*-
"""(PHẦN XỬ LÝ — nạp lười từ _yts_muse_proxy) PROXY RIÊNG CHO TỪNG TÀI KHOẢN MUSE trong Youtube Suite AI TA (thêm 04/12/2026).

Muse chặn tạo video ở Việt Nam, nên mỗi tài khoản Muse cần đi qua một proxy nước ngoài riêng
(giống BNC / GPM / MKT: mỗi hồ sơ một proxy).

Cách làm (app gốc chỉ có MỘT proxy chung cho cả Qt WebEngine):
- Thay bộ cầu proxy của app bằng một bộ định tuyến chạy ở 127.0.0.1 (cổng ngẫu nhiên), đặt làm proxy
  cho toàn app. Trang không thuộc tài khoản Muse nào: đi thẳng (hoặc qua proxy SOCKS5 chung trong Cài đặt).
- Mỗi tài khoản Muse có profile riêng tên "FootageFinderMuse_<id>". Khi trang Muse/Meta lần đầu đi qua bộ
  định tuyến, bộ định tuyến hỏi xác thực proxy (407); app trả lời bằng tên đăng nhập = id tài khoản của
  profile đó. Từ đó mọi kết nối của profile đó mang id tài khoản, bộ định tuyến đưa sang proxy của tài khoản.
- Bảng "Tài khoản" > Muse: dưới mỗi email có ô nhập proxy. Nhập rồi Enter: lưu + kiểm (IP, nước).
- Proxy lưu ở data/muse_proxy.json (data/ không bao giờ phát hành).

Mọi lỗi đều nuốt và ghi log, không được làm hỏng app.
"""
import base64
import json
import os
import select
import socket
import socketserver
import struct
import sys
import threading
import time

_TIEN_TO_PROFILE = "FootageFinderMuse_"
_HOST_CAN_TK = ("muse.ai", "meta.ai", "meta.com", "facebook.com", "facebook.net", "fbcdn.net",
                "fbsbx.com", "instagram.com", "cdninstagram.com", "oculus.com", "metaaivm.com",
                "meta.net")
# Nước Muse đã mở (tổng hợp các nguồn công khai, 12/2026) — chỉ để tô màu gợi ý trong bảng.
NUOC_CO_MUSE = {"US", "CA", "JP", "SG", "MX", "AU", "GB"}


def _thu_muc_data():
    return os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "data")


def _log(chu):
    try:
        tep = os.path.join(_thu_muc_data(), "logs", "muse_proxy.log")
        os.makedirs(os.path.dirname(tep), exist_ok=True)
        with open(tep, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + str(chu) + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------- lưu proxy từng tài khoản
_khoa = threading.Lock()
_bang = None  # {id: {"proxy": "...", "loai": "http|socks5", "nuoc": "US", "ip": "...", "loi": ""}}


def _tep_bang():
    return os.path.join(_thu_muc_data(), "muse_proxy.json")


_mtime = [None]


def doc_bang():
    global _bang
    with _khoa:
        try:
            mt = os.path.getmtime(_tep_bang())
        except OSError:
            mt = None
        if _bang is None or mt != _mtime[0]:
            _mtime[0] = mt
            try:
                with open(_tep_bang(), encoding="utf-8") as f:
                    _bang = json.load(f)
                if not isinstance(_bang, dict):
                    _bang = {}
            except Exception:
                _bang = {}
        return dict(_bang)


def _ghi_bang():
    tam = _tep_bang() + ".tmp"
    with open(tam, "w", encoding="utf-8") as f:
        json.dump(_bang, f, ensure_ascii=False, indent=1)
    os.replace(tam, _tep_bang())
    try:
        _mtime[0] = os.path.getmtime(_tep_bang())
    except OSError:
        pass


def dat_proxy(ma, muc):
    doc_bang()
    with _khoa:
        if muc:
            _bang[ma] = muc
        else:
            _bang.pop(ma, None)
        _ghi_bang()


def phan_tich(chu):
    """'host:port', 'host:port:user:pass', 'user:pass@host:port', 'socks5://user:pass@host:port', 'http://…'."""
    chu = (chu or "").strip()
    loai = ""
    if "://" in chu:
        loai, chu = chu.split("://", 1)
        loai = loai.lower().replace("socks5h", "socks5")
        if loai == "https":
            loai = "http"
        if loai not in ("http", "socks5"):
            raise ValueError("chỉ nhận http:// hoặc socks5://")
    chu = chu.strip().strip("/")
    nguoi = mk = ""
    if "@" in chu:
        tk, chu = chu.rsplit("@", 1)
        nguoi, _, mk = tk.partition(":")
        host, _, cong = chu.rpartition(":")
    else:
        phan = chu.split(":")
        if len(phan) == 2:
            host, cong = phan
        elif len(phan) >= 4:
            host, cong, nguoi, mk = phan[0], phan[1], phan[2], ":".join(phan[3:])
        else:
            raise ValueError("sai dạng proxy")
    cong = int(cong)
    if not host or not (0 < cong < 65536):
        raise ValueError("sai host/cổng")
    return {"loai": loai, "host": host, "cong": cong, "nguoi": nguoi, "mk": mk}


# ---------------------------------------------------------------- mở kết nối qua proxy
def _nhan_du(s, n):
    b = b""
    while len(b) < n:
        k = s.recv(n - len(b))
        if not k:
            raise OSError("proxy đóng kết nối")
        b += k
    return b


def _doc_dau_http(s, toi_da=65536):
    b = b""
    while b"\r\n\r\n" not in b:
        k = s.recv(4096)
        if not k:
            raise OSError("đóng kết nối khi đang đọc")
        b += k
        if len(b) > toi_da:
            raise OSError("đầu HTTP quá dài")
    dau, _, du = b.partition(b"\r\n\r\n")
    return dau, du


def _mo_socks5(p, host, cong):
    s = socket.create_connection((p["host"], p["cong"]), timeout=25)
    try:
        if p.get("nguoi"):
            s.sendall(b"\x05\x02\x00\x02")
        else:
            s.sendall(b"\x05\x01\x00")
        ver, cach = _nhan_du(s, 2)
        if ver != 5:
            raise OSError("không phải SOCKS5")
        if cach == 2:
            u, m = p.get("nguoi", "").encode(), p.get("mk", "").encode()
            s.sendall(b"\x01" + bytes([len(u)]) + u + bytes([len(m)]) + m)
            if _nhan_du(s, 2)[1] != 0:
                raise OSError("SOCKS5 sai tài khoản/mật khẩu")
        elif cach != 0:
            raise OSError("SOCKS5 từ chối cách xác thực")
        h = host.encode("idna")
        s.sendall(b"\x05\x01\x00\x03" + bytes([len(h)]) + h + struct.pack("!H", cong))
        tra = _nhan_du(s, 4)
        if tra[1] != 0:
            raise OSError("SOCKS5 kết nối thất bại, mã %d" % tra[1])
        loai_dc = tra[3]
        if loai_dc == 1:
            _nhan_du(s, 6)
        elif loai_dc == 4:
            _nhan_du(s, 18)
        elif loai_dc == 3:
            _nhan_du(s, _nhan_du(s, 1)[0] + 2)
        s.settimeout(None)
        return s
    except Exception:
        s.close()
        raise


def _xac_thuc_http(p):
    if not p.get("nguoi"):
        return b""
    tk = base64.b64encode(("%s:%s" % (p["nguoi"], p.get("mk", ""))).encode()).decode()
    return ("Proxy-Authorization: Basic %s\r\n" % tk).encode()


def _mo_http_connect(p, host, cong):
    s = socket.create_connection((p["host"], p["cong"]), timeout=25)
    try:
        dich = "%s:%d" % (host, cong)
        s.sendall(("CONNECT %s HTTP/1.1\r\nHost: %s\r\n" % (dich, dich)).encode() + _xac_thuc_http(p) + b"\r\n")
        dau, du = _doc_dau_http(s)
        ma = dau.split(b"\r\n", 1)[0].split(b" ")
        if len(ma) < 2 or ma[1] != b"200":
            raise OSError("proxy HTTP trả " + dau.split(b"\r\n", 1)[0].decode("latin-1"))
        s.settimeout(None)
        return s, du
    except Exception:
        s.close()
        raise


def mo_duong_ham(p, host, cong):
    """Trả (socket đã nối tới host:cong, byte thừa). p=None: đi thẳng."""
    if not p:
        s = socket.create_connection((host, cong), timeout=25)
        s.settimeout(None)
        return s, b""
    if p.get("loai") == "socks5":
        return _mo_socks5(p, host, cong), b""
    return _mo_http_connect(p, host, cong)


def kiem_muc(q):
    """Thử một proxy đã phân tích (đã có 'loai'). Trả dict ip/nước/thành phố/múi giờ; không chạy thì raise."""
    s, du = mo_duong_ham(q, "ip-api.com", 80)
    try:
        s.settimeout(25)
        s.sendall(b"GET /json/?fields=status,countryCode,country,city,timezone,query HTTP/1.1\r\nHost: ip-api.com\r\n"
                  b"Connection: close\r\n\r\n")
        b = du
        while True:
            k = s.recv(65536)
            if not k:
                break
            b += k
    finally:
        s.close()
    than = b.partition(b"\r\n\r\n")[2]
    j = json.loads(than[than.find(b"{"):than.rfind(b"}") + 1].decode("utf-8"))
    if j.get("status") != "success":
        raise OSError("không đọc được IP")
    return {"ip": j.get("query", ""), "nuoc": j.get("countryCode", ""), "ten_nuoc": j.get("country", ""),
            "thanh_pho": j.get("city", ""), "mui_gio": j.get("timezone", "")}


def kiem_proxy(chu, ma_tk=None):
    """Thử proxy: trả dict (đã có 'loai' tự dò nếu người dùng không ghi) + ip + nước. Lỗi thì raise."""
    p = phan_tich(chu)
    cac_loai = [p["loai"]] if p["loai"] else ["http", "socks5"]
    loi = None
    for loai in cac_loai:
        q = dict(p, loai=loai)
        try:
            s, du = mo_duong_ham(q, "ip-api.com", 80)
            try:
                s.settimeout(25)
                s.sendall(b"GET /json/?fields=status,countryCode,country,query HTTP/1.1\r\nHost: ip-api.com\r\n"
                          b"Connection: close\r\n\r\n")
                b = du
                while True:
                    k = s.recv(65536)
                    if not k:
                        break
                    b += k
            finally:
                s.close()
            than = b.partition(b"\r\n\r\n")[2]
            j = json.loads(than[than.find(b"{"):than.rfind(b"}") + 1].decode("utf-8"))
            if j.get("status") != "success":
                raise OSError("không đọc được IP")
            ch = _chung()
            return dict(q, muse=ch.cham(q, ma_tk) if ch else "", ip=j.get("query", ""), nuoc=j.get("countryCode", ""), ten_nuoc=j.get("country", ""))
        except Exception as e:
            loi = e
    raise OSError(str(loi) or "proxy không chạy")


# ---------------------------------------------------------------- bộ định tuyến 127.0.0.1
_mac_dinh = None  # proxy SOCKS5 chung trong Cài đặt của app (nếu bật)


def _chung():
    """Kho proxy chung (12/12/2026); thiếu module thì chạy như cũ."""
    try:
        import _yts_proxy_chung
        return _yts_proxy_chung
    except Exception as e:
        _log("khong nap duoc kho proxy chung: %r" % (e,))
        return None


def _co_proxy_tk():
    ch = _chung()
    if ch is not None and ch.co_kho():
        return True
    return any(isinstance(v, dict) and v.get("host") for v in doc_bang().values())


def _proxy_cua(ma):
    if not ma or ma == "-":
        return _mac_dinh
    v = doc_bang().get(ma)
    if isinstance(v, dict) and v.get("host"):
        return v
    return _mac_dinh


def _can_tk(host):
    host = host.lower().rstrip(".")
    return any(host == h or host.endswith("." + h) for h in _HOST_CAN_TK)


# ---- Đổi proxy là ngắt đường cũ (12/12/2026). Trình duyệt giữ kết nối rất lâu: mở Muse khi chưa có proxy rồi mới
# dán proxy thì kết nối cũ vẫn đi IP Việt Nam tới lúc tắt app → Muse báo "chưa khả dụng ở khu vực".
_duong = {}
_canh = [False]


def _khoa_duong(ma):
    """Kết nối của `ma` lúc này PHẢI đi đường nào (đổi giá trị = đường cũ hết đúng)."""
    ch = _chung()
    if not ma or ma == "-":
        return "hoi" if _co_proxy_tk() else "thang"
    v = None if ma[0] == "@" else doc_bang().get(ma)
    if isinstance(v, dict) and v.get("host") and ma != "@meta" and ch is not None and ch.muon_vi_tu_choi(v):
        v = None                    # Muse từ chối proxy riêng: mượn kho chung
    if isinstance(v, dict) and v.get("host"):
        return "rieng %s:%s:%s:%s" % (v["host"], v.get("cong"), v.get("nguoi", ""), v.get("mk", ""))
    if ch is not None and ch.ap_cho("meta" if ma == "@meta" else "muse"):
        p = ch._dang()
        if p:
            return "chung %s:%s:%s:%s" % (p["host"], p.get("cong"), p.get("nguoi", ""), p.get("mk", ""))
    return "thang"


def _canh_duong():
    import time
    while True:
        time.sleep(2)
        try:
            moi, cat = {}, 0
            for kh, tren, ma, khoa in list(_duong.values()):
                if ma not in moi:
                    moi[ma] = _khoa_duong(ma)
                if moi[ma] != khoa:
                    for s in (kh, tren):
                        try:
                            s.shutdown(socket.SHUT_RDWR)
                        except OSError:
                            pass
                    cat += 1
            if cat:
                _log("Doi proxy: da ngat %d ket noi Muse/Meta cu." % cat)
        except Exception as e:
            _log("canh duong loi: %r" % (e,))


def _chuyen_co_canh(kh, tren, du, ma, khoa):
    with _khoa:
        if not _canh[0]:
            _canh[0] = True
            threading.Thread(target=_canh_duong, daemon=True).start()
    _duong[id(kh)] = (kh, tren, ma, khoa)
    try:
        _chuyen(kh, tren, du)
    finally:
        _duong.pop(id(kh), None)


def _chuyen(a, b, du_a=b""):
    try:
        if du_a:
            b.sendall(du_a)
        cap = [a, b]
        while True:
            r, _, x = select.select(cap, [], cap, 300)
            if x or not r:
                return
            for s in r:
                k = s.recv(65536)
                if not k:
                    return
                (b if s is a else a).sendall(k)
    except Exception:
        return
    finally:
        for s in (a, b):
            try:
                s.close()
            except Exception:
                pass


class _XuLy(socketserver.BaseRequestHandler):
    hoi_tk = True  # cổng cho trình duyệt: hỏi xác thực để biết tài khoản

    def handle(self):
        kh = self.request
        try:
            kh.settimeout(60)
            dau, du = _doc_dau_http(kh)
            dong = dau.split(b"\r\n")
            phuong_thuc, dich, _ver = dong[0].decode("latin-1").split(" ", 2)
            tieu_de = [d for d in dong[1:] if d]
            ma = None
            for d in tieu_de:
                k, _, v = d.partition(b":")
                if k.strip().lower() == b"proxy-authorization":
                    v = v.strip()
                    if v[:6].lower() == b"basic ":
                        try:
                            ma = base64.b64decode(v[6:]).decode("utf-8", "replace").split(":", 1)[0]
                        except Exception:
                            ma = "-"
            if phuong_thuc.upper() == "CONNECT":
                host, _, cong = dich.rpartition(":")
                host, cong = host.strip("[]"), int(cong or 443)
            else:
                from urllib.parse import urlsplit
                u = urlsplit(dich)
                host, cong = u.hostname or "", u.port or 80
            if ma is None and self.hoi_tk and _can_tk(host) and _co_proxy_tk():
                kh.sendall(b"HTTP/1.1 407 Proxy Authentication Required\r\n"
                           b"Proxy-Authenticate: Basic realm=\"YoutubeSuiteTA\"\r\n"
                           b"Content-Length: 0\r\nProxy-Connection: close\r\nConnection: close\r\n\r\n")
                return
            p = _proxy_cua(ma)
            ch = _chung()
            if phuong_thuc.upper() == "CONNECT":
                khoa = _khoa_duong(ma) if _can_tk(host) else None
                try:
                    tren, thua = ch.noi(ma, host, cong) if ch else mo_duong_ham(p, host, cong)
                except Exception as e:
                    _log("noi %s:%s qua %s loi: %s" % (host, cong, (p or {}).get("host", "thang"), e))
                    kh.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                    return
                kh.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                kh.settimeout(None)
                if thua:
                    kh.sendall(thua)
                if khoa is None:
                    _chuyen(kh, tren, du)
                else:
                    _chuyen_co_canh(kh, tren, du, ma, khoa)
                return
            # HTTP thường (absolute-form): một yêu cầu mỗi kết nối
            giu = [d for d in tieu_de if d.partition(b":")[0].strip().lower() not in
                   (b"proxy-authorization", b"proxy-connection", b"connection", b"keep-alive")]
            rieng = p is not None and p is not _mac_dinh
            if ch and ma and ma != "-" and not rieng and ch.ap_cho("meta" if ma == "@meta" else "muse"):
                p = ch._dang()
            if p and p.get("loai") != "socks5":
                tren = socket.create_connection((p["host"], p["cong"]), timeout=25)
                tren.settimeout(None)
                yeu_cau = (("%s %s HTTP/1.1\r\n" % (phuong_thuc, dich)).encode() + b"\r\n".join(giu) + b"\r\n"
                           + _xac_thuc_http(p) + b"Connection: close\r\n\r\n")
            else:
                from urllib.parse import urlsplit
                u = urlsplit(dich)
                duong = (u.path or "/") + (("?" + u.query) if u.query else "")
                tren, _ = mo_duong_ham(p, host, cong)
                yeu_cau = (("%s %s HTTP/1.1\r\n" % (phuong_thuc, duong)).encode() + b"\r\n".join(giu) + b"\r\n"
                           + b"Connection: close\r\n\r\n")
            kh.settimeout(None)
            _chuyen(kh, tren, yeu_cau + du)
        except Exception as e:
            try:
                kh.close()
            except Exception:
                pass
            if not isinstance(e, (OSError, ValueError)):
                _log("xu ly loi: %r" % (e,))


class _XuLyKhongHoi(_XuLy):
    hoi_tk = False


class _MayChu(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


_may = {}


def _chay_may(ten, lop):
    if ten not in _may:
        m = _MayChu(("127.0.0.1", 0), lop)
        threading.Thread(target=m.serve_forever, daemon=True).start()
        _may[ten] = m
        _log("Bo dinh tuyen '%s' nghe 127.0.0.1:%d" % (ten, m.server_address[1]))
    return _may[ten].server_address[1]


def cong_trinh_duyet():
    return _chay_may("trinh-duyet", _XuLy)


def cong_thuong():
    return _chay_may("thuong", _XuLyKhongHoi)


# ---------------------------------------------------------------- vá app
def _va_proxy_service(m):
    def apply_app_proxy(settings=None, *a, **k):
        global _mac_dinh
        try:
            from PySide6.QtNetwork import QNetworkProxy
            if settings is not None and getattr(settings, "proxy_socks5_enabled", False) and \
                    getattr(settings, "proxy_host", ""):
                _mac_dinh = {"loai": "socks5", "host": settings.proxy_host, "cong": int(settings.proxy_port),
                             "nguoi": getattr(settings, "proxy_username", "") or "",
                             "mk": getattr(settings, "proxy_password", "") or ""}
            else:
                _mac_dinh = None
            cong = cong_trinh_duyet()
            qp = QNetworkProxy()
            qp.setType(QNetworkProxy.ProxyType.HttpProxy)
            qp.setHostName("127.0.0.1")
            qp.setPort(cong)
            QNetworkProxy.setApplicationProxy(qp)
            mo_ta = ("SOCKS5 %s:%s" % (_mac_dinh["host"], _mac_dinh["cong"])) if _mac_dinh else "đi thẳng"
            _log("Ap proxy app: %s; tai khoan Muse co proxy rieng qua 127.0.0.1:%d" % (mo_ta, cong))
            return mo_ta + " · proxy riêng từng tài khoản Muse"
        except Exception as e:
            _log("apply_app_proxy loi: %r" % (e,))
            return "lỗi proxy"

    def stop_app_proxy(*a, **k):
        return None

    def active_local_http_proxy_url(*a, **k):
        return "http://127.0.0.1:%d" % cong_thuong() if _mac_dinh else None

    m.apply_app_proxy = apply_app_proxy
    m.stop_app_proxy = stop_app_proxy
    m.active_local_http_proxy_url = active_local_http_proxy_url
    _log("Da va proxy_service.")


def _xu_ly_xac_thuc(trang, _url, auth, proxy_host):
    try:
        if str(proxy_host) not in ("127.0.0.1", "localhost"):
            return
        ten = trang.profile().storageName() or ""
        if ten.startswith(_TIEN_TO_PROFILE):
            ma = ten[len(_TIEN_TO_PROFILE):]
        elif ten.startswith("FootageFinderMeta"):
            ma = "@meta"
        elif ten.startswith("FootageFinderMuse"):
            ma = "@muse"
        else:
            ma = "-"
        auth.setUser(ma or "-")
        auth.setPassword("yts")
    except Exception as e:
        _log("xac thuc loi: %r" % (e,))


def _va_webengine(m):
    goc = m.QWebEnginePage
    if getattr(goc, "_yts_proxy", False):
        return

    class QWebEnginePage(goc):
        _yts_proxy = True

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            try:
                tro = self
                self.proxyAuthenticationRequired.connect(
                    lambda url, auth, host: _xu_ly_xac_thuc(tro, url, auth, host))
            except Exception as e:
                _log("noi xac thuc loi: %r" % (e,))

    QWebEnginePage.__name__ = goc.__name__
    QWebEnginePage.__qualname__ = goc.__qualname__
    m.QWebEnginePage = QWebEnginePage
    _log("Da va QWebEnginePage.")


def _va_controller(m):
    lop = getattr(m, "BrowserController", None)
    if lop is None:
        return
    goc = lop._on_proxy_authentication_required

    def _on_proxy_authentication_required(self, url, auth, host, *a):
        if str(host) in ("127.0.0.1", "localhost"):
            return  # bộ định tuyến của mình: đã trả lời ở QWebEnginePage
        return goc(self, url, auth, host, *a)

    lop._on_proxy_authentication_required = _on_proxy_authentication_required
    qc = sys.modules.get("PySide6.QtWebEngineCore")
    if qc is not None:
        m.QWebEnginePage = qc.QWebEnginePage


# ---------------------------------------------------------------- ô proxy trong bảng tài khoản
_ket_qua = {}  # id -> dict kết quả kiểm vừa xong (luồng nền ghi, luồng Qt đọc)


def _mo_ta(v):
    if not v or not v.get("host"):
        return "", "#98a0b8"
    if v.get("loi"):
        return "✗ " + v["loi"][:60], "#ff6b6b"
    if not v.get("nuoc"):
        return "chưa kiểm", "#98a0b8"
    if v["nuoc"] == "VN":
        return "✗ IP Việt Nam %s — Muse chặn" % v.get("ip", ""), "#ff6b6b"
    if v.get("muse") == "tu_choi":
        return "✗ Muse từ chối IP này, đổi proxy khác", "#ff6b6b"
    if v.get("muse") == "nhan":
        return "✓ %s · %s · Muse nhận" % (v["nuoc"], v.get("ip", "")), "#3fb950"
    if v["nuoc"] in NUOC_CO_MUSE:
        return "✓ %s · %s" % (v["nuoc"], v.get("ip", "")), "#3fb950"
    return "⚠ %s · %s — nước này chưa chắc có Muse" % (v["nuoc"], v.get("ip", "")), "#f5b041"


def _va_bang(m):
    lop = getattr(m, "_ServicePanel", None)
    if lop is None or getattr(lop, "_yts_proxy", False):
        return
    goc = lop._fill_table

    def _fill_table(self, *a, **k):
        goc(self, *a, **k)
        try:
            if getattr(getattr(self, "spec", None), "key", "") != "muse":
                return
            view = a[0] if a else k.get("view")
            _ve_o_proxy(self, view)
        except Exception as e:
            _log("ve o proxy loi: %r" % (e,))

    lop._fill_table = _fill_table
    lop._yts_proxy = True
    _log("Da va bang tai khoan Muse.")


def _ve_o_proxy(panel, view):
    from PySide6 import QtCore, QtGui, QtWidgets
    bang = panel.table
    du = doc_bang()
    for i, row in enumerate(view.rows):
        ma = row.account_id
        o = QtWidgets.QWidget()
        lp = QtWidgets.QVBoxLayout(o)
        lp.setContentsMargins(8, 4, 8, 4)
        lp.setSpacing(3)
        ten = QtWidgets.QLabel(row.name + ("   • đang dùng" if row.current else ""))
        ten.setStyleSheet("color:%s;" % ("#8ea0ff" if row.current else "#e6e8ef"))
        lp.addWidget(ten)
        hang = QtWidgets.QHBoxLayout()
        hang.setSpacing(6)
        o_nhap = QtWidgets.QLineEdit((du.get(ma) or {}).get("proxy", ""))
        o_nhap.setObjectName("YtsProxy")
        o_nhap.setPlaceholderText("Proxy: host:port:user:pass hoặc socks5://user:pass@host:port — Enter để lưu")
        o_nhap.setStyleSheet("QLineEdit{background:#161a26;border:1px solid #2b3245;border-radius:5px;"
                             "color:#e6e8ef;padding:2px 6px;font-size:11px;}")
        o_nhap.setFixedHeight(22)
        nhan = QtWidgets.QLabel()
        nhan.setMinimumWidth(150)
        chu, mau = _mo_ta(du.get(ma))
        nhan.setText(chu)
        nhan.setStyleSheet("color:%s;font-size:11px;" % mau)
        hang.addWidget(o_nhap, 1)
        hang.addWidget(nhan)
        lp.addLayout(hang)

        def _luu(o_nhap=o_nhap, nhan=nhan, ma=ma):
            chu_moi = o_nhap.text().strip()
            if chu_moi == (doc_bang().get(ma) or {}).get("proxy", ""):
                return
            if not chu_moi:
                dat_proxy(ma, None)
                nhan.setText("đã bỏ proxy")
                nhan.setStyleSheet("color:#98a0b8;font-size:11px;")
                return
            try:
                phan_tich(chu_moi)
            except Exception as e:
                nhan.setText("✗ " + str(e))
                nhan.setStyleSheet("color:#ff6b6b;font-size:11px;")
                return
            nhan.setText("đang kiểm…")
            nhan.setStyleSheet("color:#f5b041;font-size:11px;")
            _ket_qua.pop(ma, None)

            def _nen():
                try:
                    kq = kiem_proxy(chu_moi, ma)
                    kq["proxy"] = chu_moi
                except Exception as e:
                    p = phan_tich(chu_moi)
                    kq = dict(p, proxy=chu_moi, loai=p["loai"] or "http", loi=str(e))
                dat_proxy(ma, kq)
                _ket_qua[ma] = kq
                _log("Proxy tai khoan %s: %s" % (ma, _mo_ta(kq)[0]))

            threading.Thread(target=_nen, daemon=True).start()
            dem = QtCore.QTimer(nhan)

            def _xem():
                kq = _ket_qua.get(ma)
                if kq is None:
                    return
                dem.stop()
                c, mm = _mo_ta(kq)
                nhan.setText(c)
                nhan.setStyleSheet("color:%s;font-size:11px;" % mm)

            dem.timeout.connect(_xem)
            dem.start(400)

        o_nhap.editingFinished.connect(_luu)
        old = bang.item(i, 2)
        if old is not None:
            old.setText("")
        bang.setCellWidget(i, 2, o)
        bang.setRowHeight(i, 58)


def _va_chung(ten):
    def va(m):
        ch = _chung()
        if ch is not None:
            getattr(ch, ten)(m)
    return va


VA = {
    "infrastructure.browser.identity": _va_chung("va_identity"),
    "ui.pages.settings_page": _va_chung("va_cai_dat"),
    "providers.muse.muse_client": _va_chung("va_muse_client"),
    "infrastructure.proxy.proxy_service": _va_proxy_service,
    "PySide6.QtWebEngineCore": _va_webengine,
    "infrastructure.browser.controller": _va_controller,
    "ui.pages.accounts_hub": _va_bang,
}
