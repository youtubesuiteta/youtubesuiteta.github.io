# -*- coding: utf-8 -*-
"""KHO PROXY CHUNG + trang Cài Đặt > Proxy của Youtube Suite (thêm 12/12/2026).

Dùng kèm _yts_muse_proxy_lam (bộ định tuyến 127.0.0.1). Thứ tự cho mỗi tài khoản Muse / Meta AI:
1. Tài khoản có proxy RIÊNG (bảng Tài khoản): đi proxy riêng, như trước giờ. Chỉ khi bật "mượn proxy chung"
   và proxy riêng đã kiểm là hỏng thì mới mượn kho chung.
2. Không có proxy riêng: đi proxy đang dùng trong kho chung. Cái đang dùng hỏng (kiểm lại mới kết luận)
   thì sang cái kế, ưu tiên cùng nước, rồi Ở LẠI đó.
3. Kho đang bật, có proxy mà hỏng hết: báo lỗi 502, KHÔNG tự đi thẳng.
Kho trống hoặc tắt: chạy y như chưa có phần này.

CHỈ đổi proxy khi proxy chết, không đổi theo hạn mức tài khoản.
Lưu ở data/proxy_chung.json (có mật khẩu proxy: không in ra, không phát hành).
"""
import json
import os
import threading
import time

import _yts_muse_proxy_lam as lam

_MAC_DINH = {"bat": True, "ds": [], "dang": "", "ap": {"muse": True, "meta": True},
             "muon": False, "tat_webrtc": False}
_NGHI_HONG = 120      # giây: proxy hỏng được thử lại sau chừng này
_khoa = threading.RLock()
_khoa_xoay = threading.Lock()
_kho = None
_rieng_hong = {}      # id tài khoản -> (địa chỉ proxy, lúc kiểm, có hỏng không)


# ---------------------------------------------------------------- lưu / đọc
def _tep():
    return os.path.join(lam._thu_muc_data(), "proxy_chung.json")


def _nap():
    global _kho
    if _kho is None:
        du = {}
        try:
            with open(_tep(), encoding="utf-8") as f:
                du = json.load(f)
        except FileNotFoundError:
            pass
        except Exception as e:
            lam._log("doc proxy_chung loi: %r" % (e,))
            try:
                os.replace(_tep(), _tep() + ".hong-%d" % time.time())
            except OSError:
                pass
        if not isinstance(du, dict):
            du = {}
        _kho = dict(_MAC_DINH, **du)
        _kho["ap"] = dict(_MAC_DINH["ap"], **(du.get("ap") or {}))
        _kho["ds"] = [p for p in (_kho.get("ds") or []) if isinstance(p, dict) and p.get("host")]
    return _kho


def doc():
    with _khoa:
        return json.loads(json.dumps(_nap()))


def _ghi():
    tam = _tep() + ".tmp"
    with open(tam, "w", encoding="utf-8") as f:
        json.dump(_kho, f, ensure_ascii=False, indent=1)
    os.replace(tam, _tep())


def dat(**doi):
    with _khoa:
        _nap().update(doi)
        _ghi()


def dat_ap(khung, bat):
    with _khoa:
        _nap()["ap"][khung] = bool(bat)
        _ghi()


def _ma(p):
    return "%s:%s:%s" % (p["host"], p["cong"], p.get("nguoi", ""))


def _tim(k, ma):
    return next((p for p in k["ds"] if _ma(p) == ma), None)


def them(chu, loai):
    """Thêm nhiều dòng. Trả (số đã thêm, [lỗi từng dòng])."""
    n, loi = 0, []
    with _khoa:
        k = _nap()
        for so, dong in enumerate(chu.splitlines(), 1):
            if not dong.strip():
                continue
            try:
                p = lam.phan_tich(dong)
            except Exception:
                loi.append("dòng %d sai dạng" % so)   # không nhắc lại nội dung: có mật khẩu
                continue
            p["loai"] = p["loai"] or loai
            cu = _tim(k, _ma(p))
            if cu is not None:
                cu.update(p, tt="", loi="")
            else:
                k["ds"].append(dict(p, tt="", loi="", luc=0))
            n += 1
        if k["ds"] and _tim(k, k["dang"]) is None:
            k["dang"] = _ma(k["ds"][0])
        _ghi()
    return n, loi


def bo(ma):
    with _khoa:
        k = _nap()
        k["ds"] = [p for p in k["ds"] if _ma(p) != ma]
        if k["dang"] == ma:
            k["dang"] = _ma(k["ds"][0]) if k["ds"] else ""
        _ghi()


def len_tren(ma):
    with _khoa:
        ds = _nap()["ds"]
        i = next((i for i, p in enumerate(ds) if _ma(p) == ma), 0)
        if i > 0:
            ds[i - 1], ds[i] = ds[i], ds[i - 1]
            _ghi()


def dung(ma):
    with _khoa:
        k = _nap()
        if _tim(k, ma) is not None:
            k["dang"] = ma
            _ghi()


def kiem(ma):
    """Thử một proxy trong kho, ghi kết quả. Trả True nếu sống."""
    with _khoa:
        p = _tim(_nap(), ma)
        p = dict(p) if p else None
    if p is None:
        return False
    try:
        kq = lam.kiem_muc(p)
        moi = dict(tt="song", loi="", muse=cham(p) or p.get("muse", ""), ip=kq["ip"], nuoc=kq["nuoc"], ten_nuoc=kq["ten_nuoc"],
                   thanh_pho=kq.get("thanh_pho", ""), mui_gio=kq.get("mui_gio", ""))
    except Exception as e:
        moi = dict(tt="hong", loi=str(e)[:90])
    with _khoa:
        q = _tim(_nap(), ma)
        if q is not None:
            q.update(moi, luc=time.time())
            _ghi()
    return moi["tt"] == "song"


# ---------------------------------------------------------------- chấm proxy với chính Muse (12/12/2026)
# Cùng một phiên đăng nhập, cùng lúc, chỉ khác proxy: có IP Muse cấp máy ("assigned"), có IP Muse từ chối
# ("unavailable") → trang "Đã xảy ra lỗi". Kho tra IP không phân biệt được (đều ghi US), nên phải hỏi thẳng Muse
# bằng một phiên đã đăng nhập trong app. Cookie chỉ giữ trong bộ nhớ, chỉ gửi tới muse.ai.
_cookie = {}
_su_kien = []
_cham_luc = {}
_UA = ["Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"]


def _hoi_muse(p, cookie):
    import ssl
    s, _ = lam.mo_duong_ham(p, "muse.ai", 443)
    try:
        s.settimeout(25)
        t = ssl.create_default_context().wrap_socket(s, server_hostname="muse.ai")
        s = t
        t.sendall(("GET /api/session HTTP/1.1\r\nHost: muse.ai\r\nUser-Agent: %s\r\nAccept: application/json\r\n"
                   "Accept-Encoding: identity\r\nCookie: %s\r\nConnection: close\r\n\r\n" % (_UA[0], cookie)).encode("utf-8"))
        b = b""
        while len(b) < 200000:
            k = t.recv(65536)
            if not k:
                break
            b += k
            if b'"status":"' in b and b"}" in b.partition(b'"status":"')[2]:
                break
    finally:
        s.close()
    if b'"status":"assigned"' in b:
        return "nhan"
    if b'"status":"unavailable"' in b:
        return "tu_choi"
    return ""


def _cham_mot(p, ck):
    chu = "; ".join("%s=%s" % x for x in ck.items())
    kq = ""
    for lan in range(2):
        try:
            kq = _hoi_muse(p, chu)
        except Exception as e:
            lam._log("cham proxy %s loi: %s" % (p.get("host"), str(e)[:80]))
            return ""
        if kq != "tu_choi":
            return kq
        if lan == 0:
            time.sleep(1.5)         # "retryable": hỏi lại một lần cho chắc
    return kq


def cham(p, ma_tk=None):
    """"nhan" / "tu_choi" / "" (chưa có tài khoản nào đăng nhập, hoặc Muse trả lời kiểu khác).
    Muse xét theo CẶP tài khoản + IP: tài khoản lâu năm đi được nhiều IP hơn tài khoản mới. Có ma_tk thì hỏi bằng
    đúng tài khoản đó; không thì một tài khoản bị từ chối là coi như proxy không dùng chung được."""
    phien = [(t, dict(v)) for t, v in list(_cookie.items()) if v.get("hatch_sess")]
    if ma_tk:
        phien = [x for x in phien if ma_tk in x[0]]
    kq = ""
    for _t, ck in phien[:4]:
        r = _cham_mot(p, ck)
        if r == "tu_choi":
            return r
        kq = kq or r
    return kq


def _proxy_cua_tk(ma_tk):
    """(proxy tài khoản đang đi, có phải proxy riêng không)"""
    v = lam.doc_bang().get(ma_tk)
    if isinstance(v, dict) and v.get("host"):
        return v, True
    return (_dang() if ap_cho("muse") else None), False


def tu_cham(ma_tk):
    """Vừa đăng nhập xong / vừa mở app: hỏi Muse có nhận proxy của tài khoản không; không thì tự sang cái được nhận."""
    p, rieng = _proxy_cua_tk(ma_tk)
    if not p:
        return
    dau = _ma(p)
    nho = (dau, ma_tk)
    cu = _cham_luc.get(nho)
    if cu and time.time() - cu[0] < (600 if cu[1] == "nhan" else 20):
        return
    _cham_luc[nho] = (time.time(), "")
    kq = cham(p, ma_tk)
    _cham_luc[nho] = (time.time(), kq)
    if not kq:
        lam._log("Chua cham duoc proxy %s cho %s (phien dang nho: %s)" % (
            p["host"], ma_tk, [(t, len(v), bool(v.get("hatch_sess"))) for t, v in _cookie.items()]))
        return
    _ghi_cham(ma_tk if rieng else None, dau, kq)
    lam._log("Muse %s proxy %s" % ("NHAN" if kq == "nhan" else "TU CHOI", p["host"]))
    if kq == "nhan":
        return
    moi = None
    if not rieng or ap_cho("muse"):
        moi = _tim_cai_muse_nhan(dau if not rieng else "")
    if moi:
        with _khoa:
            if rieng or _nap()["dang"] == dau:
                _nap()["dang"] = moi
                _ghi()
        lam._log("Da tu chuyen sang proxy %s (Muse nhan)." % moi.split(":")[0])
        _su_kien.append(("doi", p["host"], moi.split(":")[0]))
    else:
        _su_kien.append(("tu_choi", p["host"], ""))


def muon_vi_tu_choi(v):
    """Proxy riêng bị Muse từ chối thì không làm gì được với nó: kho chung có cái Muse nhận là đi kho luôn."""
    return bool(v.get("muse") == "tu_choi" and ap_cho("muse") and (_dang() or {}).get("muse") == "nhan")


def _ghi_cham(ma_tk, dau, kq):
    if ma_tk:
        v = lam.doc_bang().get(ma_tk)
        if isinstance(v, dict) and v.get("host") and _ma(v) == dau and v.get("muse") != kq:
            lam.dat_proxy(ma_tk, dict(v, muse=kq))
        return
    with _khoa:
        q = _tim(_nap(), dau)
        if q is not None and q.get("muse") != kq:
            q["muse"] = kq
            _ghi()


def _tim_cai_muse_nhan(tru):
    with _khoa:
        ds = [dict(q) for q in _nap()["ds"] if _ma(q) != tru]
    ds.sort(key=lambda q: {"nhan": 0, "": 1}.get(q.get("muse") or "", 2))
    for q in ds:
        kq = cham(q)
        if kq:
            _ghi_cham(None, _ma(q), kq)
        if kq == "nhan":
            return _ma(q)
    return None


def _theo_cookie(profile, ten):
    """Nhớ phiên Muse của từng tài khoản (trong bộ nhớ) để hỏi Muse; phiên vừa có/vừa đổi thì chấm proxy."""
    ma_tk = ten.rsplit("_", 1)[-1].rsplit("-", 1)[-1]
    giu = _cookie.setdefault(ten, {})

    def ten_tk():
        for a in _ds_tk():
            if a and a in ten:
                return a
        return ma_tk

    def them_ck(ck):
        mien = ck.domain().lstrip(".")
        if mien not in ("muse.ai", "www.muse.ai"):
            return
        n = bytes(ck.name()).decode("latin-1")
        giu[n] = bytes(ck.value()).decode("latin-1")
        if n == "hatch_sess":
            t = threading.Timer(2.0, lambda: _an_toan(tu_cham, ten_tk()))
            t.daemon = True
            t.start()

    def bo_ck(ck):
        if ck.domain().lstrip(".") in ("muse.ai", "www.muse.ai"):
            giu.pop(bytes(ck.name()).decode("latin-1"), None)

    kho = profile.cookieStore()
    kho.cookieAdded.connect(them_ck)
    kho.cookieRemoved.connect(bo_ck)
    profile._yts_theo = (kho, them_ck, bo_ck)
    ua = profile.httpUserAgent()
    if ua:
        _UA[0] = ua
    # Trình duyệt chỉ báo cookie MỚI; phiên có sẵn thì đọc thẳng từ tệp, ngay lúc này (trang nạp xong là tệp bị khoá).
    giu.update(_doc_tep_cookie(profile.persistentStoragePath()))
    if giu.get("hatch_sess"):
        t = threading.Timer(6.0, lambda: _an_toan(tu_cham, ten_tk()))
        t.daemon = True
        t.start()


def _doc_tep_cookie(thu_muc):
    import sqlite3
    tep = os.path.join(thu_muc or "", "Cookies")
    if not thu_muc or not os.path.exists(tep):
        return {}
    try:
        c = sqlite3.connect("file:%s?mode=ro&immutable=1" % tep.replace("\\", "/").replace("#", "%23"), uri=True, timeout=2)
        try:
            return {n: v for n, v in c.execute(
                "select name, value from cookies where host_key in ('.muse.ai','muse.ai','.www.muse.ai','www.muse.ai')") if v}
        finally:
            c.close()
    except Exception as e:
        lam._log("doc phien muse loi: %r" % (e,))
        return {}


def _ds_tk():
    try:
        with open(os.path.join(lam._thu_muc_data(), "muse_accounts.json"), encoding="utf-8") as f:
            d = json.load(f)
        ds = d.get("accounts", d) if isinstance(d, dict) else d
        return [a.get("id") for a in ds if isinstance(a, dict)]
    except Exception:
        return []


def _an_toan(ham, *a):
    try:
        ham(*a)
    except Exception as e:
        lam._log("%s loi: %r" % (ham.__name__, e))


_canh_trang_bat = [None]


def _bat_canh_trang():
    """Luồng giao diện: nhận kết quả chấm → nạp lại trang Muse đang báo lỗi, hoặc báo cho người dùng đổi proxy."""
    from PySide6 import QtCore, QtWidgets
    app = QtWidgets.QApplication.instance()
    if app is None or _canh_trang_bat[0] is not None:
        return
    gio = QtCore.QTimer(app)
    gio.timeout.connect(lambda: _an_toan(_xu_ly_su_kien))
    gio.start(1500)
    _canh_trang_bat[0] = gio


def _xu_ly_su_kien():
    if not _su_kien:
        return
    loai, cu, moi = _su_kien.pop(0)
    from PySide6 import QtCore, QtWidgets
    from PySide6.QtWebEngineWidgets import QWebEngineView
    if loai == "doi":
        def nap_lai():
            import _yts_muse_song_song as ss
            for w in QtWidgets.QApplication.allWidgets():
                if isinstance(w, QWebEngineView) and "muse.ai" in w.url().host():
                    w.page().toPlainText(lambda t, w=w: w.reload() if ss._la_trang_loi(t) else None)
        QtCore.QTimer.singleShot(3500, nap_lai)     # chờ bộ định tuyến ngắt đường cũ
        return
    _hop_tu_choi(cu)


def _hop_tu_choi(host):
    from PySide6 import QtCore, QtWidgets
    app = QtWidgets.QApplication.instance()
    cu = getattr(app, "_yts_hop_tu_choi", None)
    if cu is not None and cu.isVisible():
        return
    hop = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Warning, "Muse không nhận proxy này",
                                "Proxy %s vẫn chạy, nhưng Muse từ chối IP này nên trang báo “Đã xảy ra lỗi”.\n\n"
                                "Tài khoản của bạn không hỏng, đăng nhập lại cũng không hết.\n\n"
                                "Cách sửa: vào Cài Đặt → Proxy, dán proxy Mỹ khác rồi bấm “Thêm và kiểm tra”. "
                                "Dòng nào hiện “Muse nhận ✓” là dùng được. App tự chuyển sang dòng đó." % host,
                                QtWidgets.QMessageBox.StandardButton.Ok, app.activeWindow())
    hop.setWindowModality(QtCore.Qt.WindowModality.NonModal)
    app._yts_hop_tu_choi = hop
    hop.show()


# ---------------------------------------------------------------- chọn proxy
def co_kho():
    with _khoa:
        k = _nap()
        return bool(k["bat"] and k["ds"])


def ap_cho(khung):
    with _khoa:
        k = _nap()
        return bool(k["bat"] and k["ds"] and k["ap"].get(khung))


def _dang():
    with _khoa:
        k = _nap()
        p = _tim(k, k["dang"])
        return dict(p) if p else None


def _hong_moi(p):
    return p.get("tt") == "hong" and time.time() - p.get("luc", 0) < _NGHI_HONG


def _xoay(ma_hong):
    """Proxy đang dùng vừa lỗi: kiểm lại; hỏng thật thì sang cái kế cùng nước trước. Trả True nếu có cái để dùng."""
    with _khoa_xoay:   # nhiều kết nối cùng lỗi một lúc: chỉ một cái đi kiểm
        p = _dang()
        if p is None:
            return False
        if _ma(p) != ma_hong:
            return not _hong_moi(p)      # luồng khác đã đổi xong
        if _hong_moi(p):
            return False
        if kiem(ma_hong):
            return True                  # proxy vẫn sống: lỗi ở trang đích, không đổi
        with _khoa:
            ds = [dict(q) for q in _nap()["ds"] if _ma(q) != ma_hong and not _hong_moi(q)]
        ds.sort(key=lambda q: q.get("muse") == "tu_choi" or not (p.get("nuoc") and q.get("nuoc") == p["nuoc"]))  # sort ổn định: giữ thứ tự danh sách
        for q in ds:
            if kiem(_ma(q)):
                with _khoa:
                    if _nap()["dang"] == ma_hong:    # anh chưa tự chọn cái khác trong lúc kiểm
                        _nap()["dang"] = _ma(q)
                        _ghi()
                lam._log("Kho proxy: %s hong, chuyen sang %s" % (p["host"], q["host"]))
                return True
        lam._log("Kho proxy: moi proxy deu hong.")
        return False


def _noi_kho(host, cong):
    for _ in range(2):
        p = _dang()
        if p is None:
            break
        if not _hong_moi(p):
            try:
                return lam.mo_duong_ham(p, host, cong)
            except Exception as e:
                loi = e
        else:
            loi = OSError("proxy chung đều hỏng")
        if not _xoay(_ma(p)):
            raise loi
        if _ma(p) == _ma(_dang() or p) and p.get("tt") != "hong":
            raise loi                    # proxy sống, trang đích lỗi
    raise OSError("kho proxy không nối được")


def _rieng_chet(ma_tk, v):
    """Proxy riêng của tài khoản có hỏng thật không (nhớ kết quả 2 phút)."""
    dc = _ma(v)
    cu = _rieng_hong.get(ma_tk)
    if cu and cu[0] == dc and time.time() - cu[1] < _NGHI_HONG:
        return cu[2]
    try:
        lam.kiem_muc(v)
        hong = False
    except Exception:
        hong = True
    _rieng_hong[ma_tk] = (dc, time.time(), hong)
    return hong


def _ghi_loi_bat():
    return os.path.exists(os.path.join(lam._thu_muc_data(), "muse_ghi_loi.txt"))


def _ghi_loi(chu):
    try:
        with open(os.path.join(lam._thu_muc_data(), "logs", "muse_loi.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S  ") + chu + "\n")
    except Exception:
        pass


def noi(ma, host, cong):
    if not _ghi_loi_bat():
        return _noi(ma, host, cong)
    t = time.time()
    try:
        kq = _noi(ma, host, cong)
    except Exception as e:
        _ghi_loi("NOI LOI %s %s %.1fs %s" % ((ma or "?")[:8], host, time.time() - t, e))
        raise
    if ma and ma != "-" or lam._can_tk(host):
        try:
            qua = kq[0].getpeername()[0]
        except OSError:
            qua = "?"
        _ghi_loi("noi %s %s qua %s %.1fs" % ((ma or "?")[:8], host, qua, time.time() - t))
    return kq


def _noi(ma, host, cong):
    """Bộ định tuyến gọi: trả (socket, byte thừa). ma: id tài khoản Muse, '@muse', '@meta', '-' hoặc None."""
    if not ma or ma == "-":
        return lam.mo_duong_ham(lam._mac_dinh, host, cong)
    khung = "meta" if ma == "@meta" else "muse"
    v = None if ma[0] == "@" else lam.doc_bang().get(ma)
    if isinstance(v, dict) and v.get("host"):
        muon = doc()["muon"] and ap_cho(khung)
        if khung == "muse" and muon_vi_tu_choi(v):
            return _noi_kho(host, cong)
        cu = _rieng_hong.get(ma)
        if not (muon and cu and cu[0] == _ma(v) and cu[2] and time.time() - cu[1] < _NGHI_HONG):
            try:
                return lam.mo_duong_ham(v, host, cong)
            except Exception:
                if not muon or not _rieng_chet(ma, v):
                    raise
                lam._log("Tai khoan %s: proxy rieng hong, muon kho chung." % ma)
        return _noi_kho(host, cong)
    if ap_cho(khung):
        return _noi_kho(host, cong)
    return lam.mo_duong_ham(lam._mac_dinh, host, cong)


# ---------------------------------------------------------------- ghi lỗi máy chủ Muse (tạm, để tìm nguyên nhân)
# Chỉ chạy khi có tệp data/muse_ghi_loi.txt. Ghi vào nhật ký sự cố của app: đường dẫn (bỏ tham số), mã HTTP, câu lỗi.
_JS_GHI_LOI = r"""(function(){
 if(window.__ytsLoi)return; window.__ytsLoi=1;
 var che=function(s){return String(s).replace(/[\w.+-]+@[\w.-]+/g,'<thu>').replace(/[A-Za-z0-9_\-.:%]{25,}/g,'<che>').slice(0,260);};
 var ghi=function(u,m,s){try{var x=new URL(u,location.href);if(!/(muse|meta)\.ai$|meta\.com$|facebook\.com$/.test(x.hostname))return;
  console.error('[YTS-LOI] '+x.hostname+che(x.pathname)+' '+m+' '+che(s||''));}catch(e){}};
 addEventListener('error',function(e){console.error('[YTS-LOI] js '+che(e.message));});
 addEventListener('unhandledrejection',function(e){var r=e.reason;console.error('[YTS-LOI] hua '+che((r&&(r.message||r.summary||r.code))||r));});
 var W=window.WebSocket; if(W){window.WebSocket=new Proxy(W,{construct:function(C,a){var w=new C(...a);w.addEventListener('close',function(e){ghi(String(a[0]).replace(/^ws/,'http'),'ws dong',e.code+' '+e.reason);});return w;}});}
 var f=window.fetch; window.fetch=function(q){var u=(q&&q.url)||q;
  return f.apply(this,arguments).then(function(r){try{
    var j=/json|javascript/.test(r.headers.get('content-type')||'');
    if(!r.ok){ if(j)r.clone().text().then(function(t){var m=t.match(/"(?:message|error|detail|code)":\s*"[^"]{0,160}"/g);ghi(u,r.status,m&&m.slice(0,3).join(' '));},function(){});else ghi(u,r.status);}
    else if(j&&/graphql/.test(String(u)))r.clone().text().then(function(t){if(/"errors"\s*:\s*\[\s*\{/.test(t)){var m=t.match(/"(?:message|summary|description|code)":\s*(?:"[^"]{0,160}"|\d+)/g);ghi(u,'graphql',m&&m.slice(0,4).join(' '));}},function(){});
   }catch(e){} return r;},function(e){ghi(u,'khong noi duoc',e&&e.message);throw e;});};
})();"""


def va_muse_client(m):
    try:
        import _yts_muse_video
        _yts_muse_video.va(m)
    except Exception as e:
        lam._log("nhan video muse loi: %r" % (e,))
    lop = m._MusePage
    goc = lop.javaScriptConsoleMessage

    def javaScriptConsoleMessage(self, muc, chu, dong, nguon, *a):
        try:
            if _ghi_loi_bat() and ("[YTS-LOI]" in chu or "rror" in str(muc)) and "Permissions-Policy" not in chu:
                _ghi_loi("trang: " + " ".join(chu.split())[:420])
        except Exception:
            pass
        return goc(self, muc, chu, dong, nguon, *a)

    lop.javaScriptConsoleMessage = javaScriptConsoleMessage


def _chen_js(profile, ten, ma):
    from PySide6.QtWebEngineCore import QWebEngineScript
    s = QWebEngineScript()
    s.setName(ten)
    s.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    s.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    s.setRunsOnSubFrames(True)
    s.setSourceCode(ma)
    profile.scripts().insert(s)


# ---------------------------------------------------------------- tắt WebRTC (tuỳ chọn)
def va_identity(m):
    goc = m.apply_chrome_identity

    def apply_chrome_identity(profile, *a, **k):
        kq = goc(profile, *a, **k)
        try:
            ten = profile.storageName() or ""
            if ten.startswith(("FootageFinderMuse", "FootageFinderMeta")):
                if ten.startswith("FootageFinderMuse"):
                    _theo_cookie(profile, ten)
                    _bat_canh_trang()
                if doc()["tat_webrtc"]:
                    _chen_js(profile, "yts_tat_webrtc",
                             "delete window.RTCPeerConnection;delete window.webkitRTCPeerConnection;")
                if os.path.exists(os.path.join(lam._thu_muc_data(), "muse_ghi_loi.txt")):
                    _chen_js(profile, "yts_ghi_loi", _JS_GHI_LOI)
        except Exception as e:
            lam._log("tat webrtc loi: %r" % (e,))
        return kq

    m.apply_chrome_identity = apply_chrome_identity


# ---------------------------------------------------------------- trang Cài Đặt > Proxy
def va_cai_dat(m):
    lop = m.SettingsPage
    if getattr(lop, "_yts_proxy", False):
        return
    goc = lop._build_proxy_page

    def _build_proxy_page(self, *a, **k):
        trang_goc = goc(self, *a, **k)
        try:
            return _ve_trang(trang_goc, self._create_large_checkbox)
        except Exception as e:
            lam._log("ve trang proxy loi: %r" % (e,))
            return trang_goc

    lop._build_proxy_page = _build_proxy_page
    lop._yts_proxy = True
    lam._log("Da va trang Cai dat > Proxy.")


def _mo_ta(p, dang, kho_bat):
    noi_o = ", ".join(x for x in (p.get("thanh_pho"), p.get("ten_nuoc")) if x)
    duoi = (" · " + noi_o) if noi_o else ""
    if p.get("tt") == "hong":
        return "✗ hỏng%s · %s" % (duoi, p.get("loi", "")), "#f87171"
    if p.get("nuoc") == "VN":
        return "✗ IP Việt Nam, Muse không mở ở đây", "#f87171"
    if p.get("muse") == "tu_choi":
        return "✗ Muse từ chối IP này, cần proxy khác" + duoi, "#f87171"
    if p.get("tt"):
        duoi += " · Muse nhận ✓" if p.get("muse") == "nhan" else " · chưa hỏi được Muse (cần 1 tài khoản đã đăng nhập)"
    if not p.get("tt"):
        return ("đang chọn" if dang else "dự phòng") + ", chưa thử" + duoi, "#9aa7bd"
    if dang and kho_bat:
        return "● đang dùng" + duoi, "#4ade80"
    return "dự phòng, chạy tốt" + duoi, "#9aa7bd"


def _sau_kiem():
    """Kiểm xong mà cái đang dùng bị Muse từ chối thì nhảy luôn sang cái được nhận."""
    with _khoa:
        k = _nap()
        d = _tim(k, k["dang"])
        tot = next((q for q in k["ds"] if q.get("muse") == "nhan" and q.get("tt") == "song"), None)
        if d is None or tot is None or d.get("muse") != "tu_choi":
            return
        k["dang"] = _ma(tot)
        _ghi()
    _su_kien.append(("doi", d["host"], tot["host"]))


def _ve_trang(trang_goc, tao_tick):
    from PySide6 import QtCore, QtWidgets
    W = QtWidgets
    XAM = "color:#9aa7bd;background:transparent;"

    khung = W.QWidget()
    khung.setObjectName("ytsProxy")
    khung.setStyleSheet("QWidget#ytsProxy{background:transparent;}"
                        "QLabel#ytsMuc{color:#a78bfa;font-weight:700;background:transparent;}")
    doc_ = W.QVBoxLayout(khung)
    doc_.setContentsMargins(22, 16, 14, 8)
    doc_.setSpacing(12)

    def nhan(chu, style=XAM):
        n = W.QLabel(chu)
        n.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        n.setWordWrap(True)
        n.setStyleSheet(style)
        return n

    def muc(chu):
        n = W.QLabel(chu)
        n.setObjectName("ytsMuc")
        n.setFixedWidth(100)
        return n

    tieu = W.QLabel("Proxy chung")
    tieu.setStyleSheet("color:#a78bfa;font-size:15px;font-weight:700;background:transparent;")
    doc_.addWidget(tieu)
    doc_.addWidget(nhan("Dùng cho tài khoản Muse / Meta AI chưa có proxy riêng. Tài khoản đã nhập proxy riêng ở "
                        "bảng Tài khoản thì vẫn đi proxy riêng đó. Pexels / Pixabay gọi thẳng."))
    luoi = W.QGridLayout()
    luoi.setColumnStretch(1, 1)
    luoi.setHorizontalSpacing(12)
    luoi.setVerticalSpacing(12)
    doc_.addLayout(luoi)
    TREN = QtCore.Qt.AlignmentFlag.AlignTop
    k0 = doc()

    def o_tick(chu, bat, ham):
        c = tao_tick(chu)
        c.setChecked(bool(bat))
        c.toggled.connect(ham)
        return c

    def hang(so, ten, w):
        luoi.addWidget(muc(ten), so, 0, TREN)
        luoi.addWidget(w, so, 1)

    hang(0, "Bật proxy", o_tick("Đi qua proxy chung. Mọi proxy đều hỏng thì báo lỗi, không tự đi thẳng.",
                                k0["bat"], lambda b: (dat(bat=b), ve())))

    o_ds = W.QWidget()
    o_ds.setStyleSheet("background:transparent;")
    bo_ds = W.QVBoxLayout(o_ds)
    bo_ds.setContentsMargins(0, 0, 0, 0)
    bo_ds.setSpacing(8)
    hang(1, "Đã lưu", o_ds)

    o_them = W.QWidget()
    o_them.setStyleSheet("QWidget{background:transparent;}")
    bt = W.QVBoxLayout(o_them)
    bt.setContentsMargins(0, 0, 0, 0)
    h = W.QHBoxLayout()
    loai = W.QComboBox()
    loai.addItem("HTTP", "http")
    loai.addItem("SOCKS5", "socks5")
    loai.setFixedWidth(100)
    nhap = W.QPlainTextEdit()
    nhap.setPlaceholderText("Mỗi dòng một proxy — ip:cổng:tên:mật khẩu")
    nhap.setFixedHeight(84)
    h.addWidget(loai, 0, TREN)
    h.addWidget(nhap, 1)
    bt.addLayout(h)
    bt.addWidget(nhan("Dòng trên cùng là proxy chính, các dòng sau là dự phòng. Cái đang dùng hỏng thì máy sang cái kế, "
                      "ưu tiên cùng nước, rồi ở lại đó. Nên dùng các proxy cùng một nước. Nhận: ip:cổng · "
                      "ip:cổng:tên:mật khẩu · tên:mật khẩu@ip:cổng · socks5://… · http://…"))
    nut_them = W.QPushButton("Thêm và kiểm tra")
    nut_them.setFixedWidth(160)
    bao = nhan("")
    h2 = W.QHBoxLayout()
    h2.addWidget(nut_them)
    h2.addWidget(bao, 1)
    bt.addLayout(h2)
    hang(2, "Thêm proxy", o_them)

    o_ap = W.QWidget()
    o_ap.setStyleSheet("background:transparent;")
    ha = W.QHBoxLayout(o_ap)
    ha.setContentsMargins(0, 0, 0, 0)
    ha.addWidget(o_tick("Muse", k0["ap"]["muse"], lambda b: dat_ap("muse", b)))
    ha.addWidget(o_tick("Meta AI", k0["ap"]["meta"], lambda b: dat_ap("meta", b)))
    ha.addStretch(1)
    hang(3, "Áp cho", o_ap)
    hang(4, "Dự phòng", o_tick("Proxy riêng của tài khoản bị hỏng thì mượn proxy chung (tài khoản sẽ đổi IP).",
                               k0["muon"], lambda b: dat(muon=b)))
    hang(5, "WebRTC", o_tick("Tắt WebRTC để không lộ IP thật (mở lại app mới có tác dụng).",
                             k0["tat_webrtc"], lambda b: dat(tat_webrtc=b)))

    o_kiem = W.QWidget()
    o_kiem.setStyleSheet("QWidget{background:transparent;}")
    bk = W.QVBoxLayout(o_kiem)
    bk.setContentsMargins(0, 0, 0, 0)
    nut_kiem = W.QPushButton("Kiểm tra proxy")
    nut_kiem.setObjectName("CheckProxyButton")
    nut_kiem.setFixedWidth(160)
    kq = nhan("", "color:#e6e8ef;background:transparent;")
    bk.addWidget(nut_kiem)
    bk.addWidget(kq)
    hang(6, "Kiểm tra", o_kiem)

    ke = W.QFrame()
    ke.setFixedHeight(1)
    ke.setStyleSheet("background:#2b3245;")
    doc_.addWidget(ke)
    doc_.addWidget(nhan("Bên dưới là proxy SOCKS5 có sẵn của app, áp cho TOÀN app. Không cần thì để tắt."))
    doc_.addWidget(trang_goc)
    doc_.addStretch(1)

    tt = {"dau": None, "kiem": 0}

    def ve():
        k = doc()
        dau = json.dumps([k["bat"], k["dang"], k["ds"], tt["kiem"] > 0])
        if dau == tt["dau"]:
            return
        tt["dau"] = dau
        while bo_ds.count():
            w = bo_ds.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        if not k["ds"]:
            bo_ds.addWidget(nhan("Chưa có proxy nào. App đang chạy như cũ: tài khoản có proxy riêng đi proxy riêng."))
        for i, p in enumerate(k["ds"]):
            ma, dang = _ma(p), _ma(p) == k["dang"]
            o = W.QWidget()
            o.setStyleSheet("QWidget{background:transparent;}")
            hh = W.QHBoxLayout(o)
            hh.setContentsMargins(0, 0, 0, 0)
            cot = W.QVBoxLayout()
            cot.setSpacing(2)
            ng = (p["nguoi"] + ":••••@") if p.get("nguoi") else ""
            cot.addWidget(nhan("%d. %s://%s%s:%s" % (i + 1, p["loai"], ng, p["host"], p["cong"]),
                               "color:#e6e8ef;background:transparent;"))
            chu, mau = _mo_ta(p, dang, k["bat"])
            cot.addWidget(nhan(chu, "color:%s;background:transparent;" % mau))
            hh.addLayout(cot, 1)

            def nut(chu_n, ham, rong, ma=ma, hh=hh):
                b = W.QPushButton(chu_n)
                b.setFixedWidth(rong)
                b.clicked.connect(lambda _=False: (ham(ma), ve()))
                hh.addWidget(b)
            if not dang:
                nut("Dùng", lambda m_: (dung(m_), chay_kiem([m_])), 70)
            if i:
                nut("↑", len_tren, 44)
            nut("Bỏ", bo, 60)
            bo_ds.addWidget(o)
        if len({p["nuoc"] for p in k["ds"] if p.get("nuoc")}) > 1:
            bo_ds.addWidget(nhan("⚠ Các proxy ở khác nước. Máy ưu tiên cái cùng nước; phải nhảy nước thì tài khoản "
                                 "dễ bị bắt xác minh.", "color:#f5b041;background:transparent;"))
        d = _tim(k, k["dang"])
        if tt["kiem"] > 0:
            kq.setText("Đang kiểm tra…")
        elif d is None:
            kq.setText("Thêm proxy rồi bấm kiểm tra.")
        elif d.get("tt") == "song":
            kq.setText("%s: IP %s · %s · múi giờ %s" % (
                "Đang đi qua" if k["bat"] else "Proxy chạy tốt nhưng đang tắt", d.get("ip", ""),
                ", ".join(x for x in (d.get("thanh_pho"), d.get("ten_nuoc")) if x), d.get("mui_gio", "")))
        elif d.get("tt") == "hong":
            kq.setText("Proxy đang chọn bị hỏng: " + d.get("loi", ""))
        else:
            kq.setText("Chưa kiểm tra.")
        nut_kiem.setEnabled(tt["kiem"] == 0)

    def chay_kiem(cac):
        def mot(ma):
            try:
                kiem(ma)
                _sau_kiem()
            finally:
                with _khoa:
                    tt["kiem"] -= 1
        with _khoa:
            tt["kiem"] += len(cac)
        for ma in cac:
            threading.Thread(target=mot, args=(ma,), daemon=True).start()
        ve()

    def bam_them():
        truoc = {_ma(p) for p in doc()["ds"]}
        n, loi = them(nhap.toPlainText(), loai.currentData())
        if n and not loi:
            nhap.clear()
        bao.setText(("Đã lưu %d proxy. " % n if n else "") + " · ".join(loi) or "Chưa nhập proxy nào.")
        chay_kiem([_ma(p) for p in doc()["ds"] if _ma(p) not in truoc or not p.get("tt")])

    nut_them.clicked.connect(lambda _=False: bam_them())
    nut_kiem.clicked.connect(lambda _=False: chay_kiem([_ma(p) for p in doc()["ds"]]))
    dem = QtCore.QTimer(khung)
    dem.timeout.connect(lambda: ve() if khung.isVisible() else None)
    dem.start(700)
    ve()

    cuon = W.QScrollArea()
    cuon.setWidgetResizable(True)
    cuon.setFrameShape(W.QFrame.Shape.NoFrame)
    cuon.setStyleSheet("QScrollArea{background:transparent;border:0;}")
    cuon.setWidget(khung)
    cuon.viewport().setStyleSheet("background:transparent;")
    return cuon
