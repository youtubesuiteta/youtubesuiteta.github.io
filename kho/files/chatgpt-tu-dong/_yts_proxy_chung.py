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
        moi = dict(tt="song", loi="", ip=kq["ip"], nuoc=kq["nuoc"], ten_nuoc=kq["ten_nuoc"],
                   thanh_pho=kq.get("thanh_pho", ""), mui_gio=kq.get("mui_gio", ""))
    except Exception as e:
        moi = dict(tt="hong", loi=str(e)[:90])
    with _khoa:
        q = _tim(_nap(), ma)
        if q is not None:
            q.update(moi, luc=time.time())
            _ghi()
    return moi["tt"] == "song"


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
        ds.sort(key=lambda q: not (p.get("nuoc") and q.get("nuoc") == p["nuoc"]))  # sort ổn định: giữ thứ tự danh sách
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
    if not p.get("tt"):
        return ("đang chọn" if dang else "dự phòng") + ", chưa thử" + duoi, "#9aa7bd"
    if dang and kho_bat:
        return "● đang dùng" + duoi, "#4ade80"
    return "dự phòng, chạy tốt" + duoi, "#9aa7bd"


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
