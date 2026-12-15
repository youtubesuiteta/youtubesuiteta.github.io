# -*- coding: utf-8 -*-
"""Mục "Tài khoản Chrome" gắn thêm vào cửa sổ Youtube Suite AI (thêm 02/12/2026).

Được nạp từ base_library.zip (qua một dòng import cuối functools.py). Chờ cửa sổ app dựng xong rồi
chèn một nút ngay dưới "Tài khoản Google Flow". Nút mở Chrome riêng (hồ sơ data/chrome_rieng)
qua công cụ chatgpt-tu-dong (cổng 8773). Mọi lỗi đều nuốt và ghi log, không được làm hỏng app.
"""
import _thread
import sys
import time

_CONG = 8773
_TEN_NUT = "Tài khoản Chrome"
# Nút thêm vào danh sách tài khoản: (tên nút, địa chỉ mở trong Chrome riêng — None = nút Chrome chung).
_NUT_THEM = [
    (_TEN_NUT, "tk:chrome"),
    ("Tài khoản AI84", "tk:ai84"),
    ("Tài khoản Envato", "tk:envato"),
    ("Tài khoản Storyblocks", "tk:storyblocks"),
    ("Tài khoản Epidemic Sound", "tk:epidemic"),
    ("Tài khoản GenSuite", "tk:gensuite"),  # 11/12/2026: AI tạo ảnh/video gensuite.site
]


def _thu_muc_app():
    import os
    return os.path.dirname(os.path.abspath(sys.executable))


def _log(chu):
    try:
        import os
        tep = os.path.join(_thu_muc_app(), "data", "logs", "chrome_rieng_nut.log")
        with open(tep, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + str(chu) + "\n")
    except Exception:
        pass


def _goi(duong, than):
    """Gọi công cụ Chrome riêng; chưa chạy thì bật lên rồi gọi lại."""
    import json
    import os
    import subprocess
    import urllib.request

    def _mot_lan():
        yc = urllib.request.Request(
            "http://127.0.0.1:%d%s" % (_CONG, duong),
            data=json.dumps(than).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        mo = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with mo.open(yc, timeout=90) as tra:
            return json.loads(tra.read().decode("utf-8"))

    try:
        return _mot_lan()
    except Exception:
        pass
    kich_ban = os.path.join(_thu_muc_app(), "chatgpt-tu-dong", "chatgpt_tu_dong.py")
    ung_vien = [
        # Python kèm sẵn trong thư mục app (máy nhân sự không cần cài Python).
        os.path.join(_thu_muc_app(), "python", "pythonw.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"),
        r"C:\Program Files\Python312\pythonw.exe",
    ]
    pyw = next((p for p in ung_vien if os.path.exists(p)), "pythonw")
    subprocess.Popen([pyw, kich_ban], cwd=_thu_muc_app(), close_fds=True, creationflags=0x08000000)
    for _ in range(20):
        time.sleep(0.5)
        try:
            return _mot_lan()
        except Exception as exc:
            loi = exc
    return {"ok": False, "loi": "Không bật được công cụ Chrome riêng: %s" % loi}


def _nen(duong, than):
    def _chay():
        try:
            kq = _goi(duong, than)
            if not kq.get("ok"):
                _log("%s -> %s" % (duong, kq.get("loi")))
        except Exception as exc:
            _log("%s loi: %r" % (duong, exc))
    _thread.start_new_thread(_chay, ())


def _bam(nut, url=None):
    from PySide6 import QtWidgets
    try:
        if url and url.startswith("tk:"):
            _mo_trang_tk(nut, url[3:])
            return
        if url:
            menu = QtWidgets.QMenu(nut)
            b1 = menu.addAction("Mở để đăng nhập (hiện Chrome riêng)")
            b2 = menu.addAction("Mở chạy ngầm (không hiện cửa sổ)")
            chon = menu.exec(nut.mapToGlobal(nut.rect().bottomLeft()))
            if chon is b1:
                _nen("/trang/mo", {"url": url, "hien": True})
            elif chon is b2:
                _nen("/trang/mo", {"url": url, "hien": False})
            return
        menu = QtWidgets.QMenu(nut)
        a1 = menu.addAction("Mở Chrome để đăng nhập (hiện cửa sổ)")
        a2 = menu.addAction("Ẩn Chrome — cho chạy ngầm")
        menu.addSeparator()
        a3 = menu.addAction("Mở bảng điều khiển (Trang của anh · ChatGPT tự động)")
        chon = menu.exec(nut.mapToGlobal(nut.rect().bottomLeft()))
        if chon is a1:
            _nen("/cua-so", {"hien": True})
        elif chon is a2:
            _nen("/cua-so", {"hien": False})
        elif chon is a3:
            def _mo_bang():
                try:
                    import os
                    _goi("/song", {})  # bật công cụ nếu chưa chạy
                    os.startfile("http://127.0.0.1:%d/" % _CONG)
                except Exception as exc:
                    _log("mo bang loi: %r" % (exc,))
            _thread.start_new_thread(_mo_bang, ())
    except Exception as exc:
        _log("bam loi: %r" % (exc,))


def _tu_kiem(app):
    """Kiểm thử không đụng chuột: có tệp data/logs/yts_thu.txt (dòng 1 = tên nút) thì bấm nút đó bằng Qt
    rồi chụp cửa sổ app ra data/logs/yts_thu.png. Chỉ để người bảo trì kiểm tra giao diện."""
    try:
        import os
        from PySide6 import QtCore, QtWidgets
        goc = os.path.join(_thu_muc_app(), "data", "logs")
        tep = os.path.join(goc, "yts_thu.txt")
        if not os.path.exists(tep):
            return
        with open(tep, encoding="utf-8-sig") as f:
            ten = f.read().strip()
        os.remove(tep)
        tre = 2500
        if "|" in ten:
            ten, tre = ten.split("|", 1)
            tre = int(tre)
        if ten.startswith("goi:"):   # gọi một hàm của cửa sổ chính, vd goi:_show_muse_login_page
            for t in app.topLevelWidgets():
                if hasattr(t, ten[4:]):
                    getattr(t, ten[4:])()
                    break
        else:
            for w in app.allWidgets():
                if isinstance(w, QtWidgets.QAbstractButton) and (w.text() or "").strip() == ten and w.isVisible():
                    w.click()
                    break

        def _chup():
            try:
                cua = max((t for t in app.topLevelWidgets() if t.isVisible() and not t.property("yts_ngan")),
                          key=lambda t: t.width() * t.height())
                cua.grab().save(os.path.join(goc, "yts_thu.png"))
                _log("Tu kiem: da bam '%s' va chup cua so." % ten)
            except Exception as exc:
                _log("tu kiem chup loi: %r" % (exc,))
        QtCore.QTimer.singleShot(tre, _chup)
    except Exception as exc:
        _log("tu kiem loi: %r" % (exc,))


_da_chuyen_muse = []


def _kiem():
    """Chạy trong luồng giao diện: thiếu nút thì chèn."""
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance()
    if app is None:
        return
    _tu_kiem(app)
    for w in app.allWidgets():
        try:
            if not isinstance(w, QtWidgets.QAbstractButton):
                continue
            chu = w.text() or ""
            if "Google Flow" not in chu or "khoản" not in chu:
                continue
            cha = w.parentWidget()
            bo = cha.layout() if cha is not None else None
            if bo is None:
                continue
            vi_tri = bo.indexOf(w)
            if vi_tri < 0 or not hasattr(bo, "insertWidget"):
                continue
            # Anh Thế Anh 02/12/2026: bỏ mục "Tài khoản Envato" khỏi danh sách (chỉ ẩn nút, không xoá dữ liệu).
            for c in cha.findChildren(QtWidgets.QAbstractButton):
                ten_c = c.text() or ""
                if any(k in ten_c for k in ("Envato", "Meta AI", "Google Flow")) and "khoản" in ten_c and not c.isHidden() \
                        and not c.property("yts_chrome_rieng"):
                    c.hide()
                    _log("Da an nut '%s'." % ten_c.strip())
                    # 05/12: CHỈ bấm sang trang Muse một lần lúc mở app. Trước đây bấm mỗi lần app hiện lại nút
                    # (vd khi mở trang đăng nhập) → trang đăng nhập bị đá đi sau 1–2 giây, nhân sự không đăng nhập được.
                    if not _da_chuyen_muse:
                        _da_chuyen_muse.append(1)
                        for d in cha.findChildren(QtWidgets.QAbstractButton):
                            if "Muse" in (d.text() or "") and "khoản" in (d.text() or ""):
                                d.click()  # chuyển sang trang Muse để không còn hiện nội dung Envato
                                break
            da_co = {c.property("yts_chrome_rieng") for c in cha.findChildren(QtWidgets.QAbstractButton)}
            for thu_tu, (ten_nut, url) in enumerate(_NUT_THEM):
                if ten_nut in da_co:
                    continue
                try:
                    nut = type(w)(ten_nut, cha)
                except Exception:
                    nut = QtWidgets.QPushButton(ten_nut, cha)
                nut.setProperty("yts_chrome_rieng", ten_nut)
                nut.setObjectName(w.objectName())
                for ten in w.dynamicPropertyNames():
                    khoa = bytes(ten).decode("utf-8", "ignore")
                    if khoa and khoa not in ("active", "selected", "checked"):
                        nut.setProperty(khoa, w.property(khoa))
                nut.setStyleSheet(w.styleSheet())
                nut.setFont(w.font())
                nut.setCursor(w.cursor())
                nut.setSizePolicy(w.sizePolicy())
                nut.setMinimumSize(w.minimumSize())
                nut.setMaximumSize(w.maximumSize())
                nut.setFocusPolicy(w.focusPolicy())
                nut.setCheckable(False)
                nut.setToolTip("Mở trong Chrome riêng của Youtube Suite (đăng nhập một lần, chạy ngầm được).")
                nut.clicked.connect(lambda _=False, n=nut, u=url: _bam(n, u))
                bo.insertWidget(vi_tri + 1 + thu_tu, nut)
                nut.show()
                _log("Da chen nut '%s' (vi tri %d)." % (ten_nut, vi_tri + 1 + thu_tu))
        except Exception as exc:
            _log("kiem loi: %r" % (exc,))


# ----------------------------------------------------------------- trang nhiều tài khoản (kiểu trang Muse)
_TEN_DV = {"ai84": "AI84", "chatgpt": "ChatGPT", "chrome": "Chrome", "envato": "Envato",
           "storyblocks": "Storyblocks", "epidemic": "Epidemic Sound", "gensuite": "GenSuite"}
_tk_du_lieu = {}   # dich_vu -> (chuỗi json, danh sách) do luồng nền nạp
_tk_trang = {}     # dich_vu -> widget trang
_tk_bao = {}       # dich_vu -> câu báo mới nhất


def _tk_nap(dich_vu):
    def _chay():
        try:
            import json
            kq = _goi("/tai-khoan", {"dich_vu": dich_vu})
            ds = kq.get("tai_khoan") or []
            cd = kq.get("cai_dat") or {}
            _tk_du_lieu[dich_vu] = (json.dumps([ds, cd], sort_keys=True), ds, cd)
        except Exception as exc:
            _log("nap tk loi: %r" % (exc,))
    _thread.start_new_thread(_chay, ())


def _tk_lenh(dich_vu, duong, than, bao_xong):
    def _chay():
        try:
            kq = _goi(duong, than)
            _tk_bao[dich_vu] = bao_xong if kq.get("ok") else ("Lỗi: %s" % kq.get("loi"))
        except Exception as exc:
            _tk_bao[dich_vu] = "Lỗi: %r" % (exc,)
        _tk_nap(dich_vu)
    _tk_bao[dich_vu] = "Đang làm…"
    _thread.start_new_thread(_chay, ())


_lop_cong_tac = []


def _tao_cong_tac(bat, ham):
    """Công tắc gạt xanh/xám giống bảng Muse."""
    from PySide6 import QtCore, QtGui, QtWidgets
    if not _lop_cong_tac:
        class CongTac(QtWidgets.QAbstractButton):
            def __init__(self):
                super().__init__()
                self.setCheckable(True)
                self.setFixedSize(46, 24)
                self.setCursor(QtCore.Qt.PointingHandCursor)

            def paintEvent(self, _su_kien):
                ve = QtGui.QPainter(self)
                ve.setRenderHint(QtGui.QPainter.Antialiasing)
                ve.setPen(QtCore.Qt.NoPen)
                ve.setBrush(QtGui.QColor("#3dbb5d" if self.isChecked() else "#4b5563"))
                ve.drawRoundedRect(0, 0, 46, 24, 12, 12)
                ve.setBrush(QtGui.QColor("#ffffff"))
                ve.drawEllipse(24 if self.isChecked() else 2, 2, 20, 20)
                ve.end()
        _lop_cong_tac.append(CongTac)
    ct = _lop_cong_tac[0]()
    ct.setChecked(bool(bat))
    ct.clicked.connect(ham)
    return ct


def _tk_tao_trang(dich_vu):
    from PySide6 import QtCore, QtWidgets
    ten_dv = _TEN_DV.get(dich_vu, dich_vu)
    trang = QtWidgets.QWidget()
    trang.setObjectName("ytsTrangTk")
    trang.setStyleSheet(
        "#ytsTrangTk QLabel#tieuDe { font-size:15px; font-weight:600; }"
        "#ytsTrangTk QLabel#goiY { color:#4ade80; font-style:italic; }"
        "#ytsTrangTk QLabel#bao { color:#9aa3c2; }"
        "#ytsTrangTk QPushButton#chinh { background:#3498db; color:white; font-weight:600; border:0; border-radius:4px; padding:8px 18px; }"
        "#ytsTrangTk QPushButton#cam { background:#e67e22; color:white; font-weight:600; border:0; border-radius:4px; padding:8px 18px; }"
        "#ytsTrangTk QPushButton#xanhLa { background:#27ae60; color:white; font-weight:600; border:0; border-radius:4px; padding:8px 14px; }"
        "#ytsTrangTk QLabel#vienXanh { color:#4ade80; border:1px solid #27ae60; border-radius:4px; padding:7px 12px; }"
        "#ytsTrangTk QPushButton#batOn { background:#2ecc71; color:white; font-weight:700; border:0; border-radius:12px; min-width:52px; padding:4px 8px; }"
        "#ytsTrangTk QPushButton#batOff { background:#4b5563; color:#d1d5db; font-weight:700; border:0; border-radius:12px; min-width:52px; padding:4px 8px; }"
        "#ytsTrangTk QPushButton#icXanhLa { background:#27ae60; color:white; border:0; border-radius:4px; font-weight:700; font-size:15px; }"
        "#ytsTrangTk QPushButton#icXanh { background:#3498db; color:white; border:0; border-radius:4px; font-size:14px; }"
        "#ytsTrangTk QPushButton#icXam { background:#374151; color:white; border:0; border-radius:4px; }"
        "#ytsTrangTk QPushButton#icDo { background:#c0392b; color:white; border:0; border-radius:4px; font-size:14px; }"
        "#ytsTrangTk QFrame#the { background:#12162b; border:1px solid #2a3154; border-radius:8px; }"
        "#ytsTrangTk QLabel#tieuDeThe { font-weight:600; border:0; }"
        "#ytsTrangTk QFrame#the QLabel { border:0; background:transparent; }"
        "#ytsTrangTk QPlainTextEdit { padding:6px; border:1px solid #2a3154; border-radius:4px; background:#1b2140; color:#e6e9f5; }"
        "#ytsTrangTk QPushButton#nho { padding:4px 10px; border-radius:4px; border:1px solid #2a3154; background:#1b2140; color:#e6e9f5; }"
        "#ytsTrangTk QPushButton#nho:hover { border-color:#7dd3fc; }"
        "#ytsTrangTk QPushButton#xoa { padding:4px 10px; border-radius:4px; border:0; background:#c0392b; color:white; }"
        "#ytsTrangTk QLineEdit { padding:7px; border:1px solid #2a3154; border-radius:4px; background:#0e1228; color:#e6e9f5; }"
        "#ytsTrangTk QTableWidget { background:#12162b; color:#e6e9f5; gridline-color:#2a3154; border:1px solid #2a3154; }"
        "#ytsTrangTk QHeaderView::section { background:#161b33; color:#e6e9f5; font-weight:600; padding:8px; border:0; border-bottom:1px solid #2a3154; }"
    )
    doc = QtWidgets.QVBoxLayout(trang)
    doc.setContentsMargins(16, 14, 16, 14)
    doc.setSpacing(10)
    tieu_de = QtWidgets.QLabel("⤓  Thêm tài khoản mới")
    tieu_de.setObjectName("tieuDe")
    doc.addWidget(tieu_de)
    goi_y = QtWidgets.QLabel(
        "Thêm tài khoản %s để bắt đầu. Thêm nhiều tài khoản được: mỗi tài khoản một hồ sơ Chrome riêng, chạy ngầm được." % ten_dv)
    goi_y.setObjectName("goiY")
    goi_y.setWordWrap(True)
    doc.addWidget(goi_y)
    hai_the = QtWidgets.QHBoxLayout()
    hai_the.setSpacing(12)

    the_1 = QtWidgets.QFrame()
    the_1.setObjectName("the")
    bo_1 = QtWidgets.QVBoxLayout(the_1)
    bo_1.setContentsMargins(16, 14, 16, 14)
    t1 = QtWidgets.QLabel("Đăng nhập trình duyệt")
    t1.setObjectName("tieuDeThe")
    bo_1.addWidget(t1)
    g1 = QtWidgets.QLabel(("Khuyên dùng: một Chrome mới hiện lên, anh tự đăng nhập Google và các trang cần dùng (ChatGPT…) trong đó; mỗi tài khoản một hồ sơ riêng và giữ phiên đăng nhập."
         if dich_vu == "chrome" else
         "Khuyên dùng: Chrome hiện lên ở trang %s, anh tự đăng nhập; mỗi tài khoản một hồ sơ riêng và giữ phiên đăng nhập." % ten_dv))
    g1.setObjectName("goiY")
    g1.setWordWrap(True)
    bo_1.addWidget(g1)
    o_ten = QtWidgets.QLineEdit()
    o_ten.setPlaceholderText("Tên gợi nhớ (để trống cũng được)")
    bo_1.addWidget(o_ten)
    bo_1.addStretch(1)
    nut_them = QtWidgets.QPushButton("+   Thêm tài khoản")
    nut_them.setObjectName("chinh")
    bo_1.addWidget(nut_them)
    hai_the.addWidget(the_1, 1)

    the_2 = QtWidgets.QFrame()
    the_2.setObjectName("the")
    bo_2 = QtWidgets.QVBoxLayout(the_2)
    bo_2.setContentsMargins(16, 14, 16, 14)
    t2 = QtWidgets.QLabel("Nhập Cookie thủ công")
    t2.setObjectName("tieuDeThe")
    bo_2.addWidget(t2)
    g2 = QtWidgets.QLabel("Dùng tiện ích xuất cookie (Cookie-Editor…) để lấy cookie từ trang %s rồi dán vào đây." % ten_dv.lower())
    g2.setObjectName("bao")
    g2.setWordWrap(True)
    bo_2.addWidget(g2)
    o_cookie = QtWidgets.QPlainTextEdit()
    o_cookie.setPlaceholderText("Dán cookie %s vào đây…" % ten_dv.lower())
    o_cookie.setFixedHeight(64)
    bo_2.addWidget(o_cookie)
    nut_cookie = QtWidgets.QPushButton("+   Thêm bằng Cookie")
    nut_cookie.setObjectName("cam")
    bo_2.addWidget(nut_cookie)
    hai_the.addWidget(the_2, 1)
    if dich_vu == "gensuite":
        # GenSuite giữ phiên đăng nhập trong bộ nhớ trang (localStorage), không phải cookie: dán cookie không vào được.
        the_2.hide()
    doc.addLayout(hai_the)

    bao = QtWidgets.QLabel("")
    bao.setObjectName("bao")
    doc.addWidget(bao)
    if dich_vu == "chrome":
        nut_bang = QtWidgets.QPushButton("Mở bảng điều khiển web (Trang của anh · ChatGPT tự động)")
        nut_bang.setObjectName("nho")

        def _mo_bang(_=False):
            def _chay():
                try:
                    import os
                    _goi("/song", {})
                    os.startfile("http://127.0.0.1:%d/" % _CONG)
                except Exception as exc:
                    _log("mo bang loi: %r" % (exc,))
            _thread.start_new_thread(_chay, ())
        nut_bang.clicked.connect(_mo_bang)
        doc.addWidget(nut_bang, 0, QtCore.Qt.AlignLeft)
    khoi = QtWidgets.QFrame()
    khoi.setObjectName("the")
    bo_khoi = QtWidgets.QVBoxLayout(khoi)
    bo_khoi.setContentsMargins(14, 10, 14, 14)
    bo_khoi.setSpacing(10)
    hang_dau = QtWidgets.QHBoxLayout()
    tieu_de2 = QtWidgets.QLabel("⚙  Tài khoản %s" % ten_dv)
    tieu_de2.setObjectName("tieuDeThe")
    hang_dau.addWidget(tieu_de2)
    hang_dau.addStretch(1)
    nhan_dem = QtWidgets.QLabel("Đang hoạt động: 0 tài khoản")
    nhan_dem.setObjectName("bao")
    hang_dau.addWidget(nhan_dem)
    bo_khoi.addLayout(hang_dau)
    hang_hai = QtWidgets.QHBoxLayout()
    ct_tu_chuyen = _tao_cong_tac(True, lambda _=False: _tk_lenh(
        dich_vu, "/tai-khoan/tu-chuyen", {"dich_vu": dich_vu, "bat": ct_tu_chuyen.isChecked()},
        "Đã %s tự động chuyển tài khoản." % ("bật" if ct_tu_chuyen.isChecked() else "tắt")))
    hang_hai.addWidget(ct_tu_chuyen)
    nhan_tc = QtWidgets.QLabel("Tự động chuyển tài khoản khi hết hạn mức")
    nhan_tc.setObjectName("tieuDeThe")
    hang_hai.addWidget(nhan_tc)
    hang_hai.addStretch(1)
    nhan_tt = QtWidgets.QLabel("Chưa có tài khoản. Thêm tài khoản để bắt đầu.")
    nhan_tt.setObjectName("vienXanh")
    hang_hai.addWidget(nhan_tt)
    nut_moi = QtWidgets.QPushButton("Làm mới tất cả")
    nut_moi.setObjectName("xanhLa")
    hang_hai.addWidget(nut_moi)
    bo_khoi.addLayout(hang_hai)
    cot_cuoi = "Dùng hôm nay"
    bang = QtWidgets.QTableWidget(0, 7)
    bang.setHorizontalHeaderLabels(["", "TẮT/BẬT", "Tài khoản", "Đăng nhập", "Hành động", "Hạn mức", cot_cuoi])
    bang.verticalHeader().setVisible(False)
    bang.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    bang.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
    bang.setShowGrid(True)
    dau = bang.horizontalHeader()
    dau.setDefaultAlignment(QtCore.Qt.AlignCenter)
    for cot, kieu in enumerate(("Fixed", "Fixed", "Stretch", "Fixed", "Fixed", "Stretch", "Fixed")):
        dau.setSectionResizeMode(cot, getattr(QtWidgets.QHeaderView, kieu))
    for cot, rong in ((0, 36), (1, 84), (3, 150), (4, 130), (6, 120)):
        bang.setColumnWidth(cot, rong)
    bo_khoi.addWidget(bang, 1)
    doc.addWidget(khoi, 1)
    nut_moi.clicked.connect(lambda _=False: _tk_lenh(
        dich_vu, "/tai-khoan/kiem-tat-ca", {"dich_vu": dich_vu}, "Đã làm mới trạng thái mọi tài khoản đang bật."))

    def _them():
        _tk_lenh(dich_vu, "/tai-khoan/them", {"dich_vu": dich_vu, "ten": o_ten.text()},
                 "Đã mở Chrome cho tài khoản mới: anh đăng nhập %s ở cửa sổ vừa hiện." % ten_dv)
        o_ten.clear()
    nut_them.clicked.connect(_them)
    o_ten.returnPressed.connect(_them)

    def _them_cookie():
        chu = o_cookie.toPlainText().strip()
        if not chu:
            _tk_bao[dich_vu] = "Chưa dán cookie."
            return
        _tk_lenh(dich_vu, "/tai-khoan/them-cookie", {"dich_vu": dich_vu, "ten": o_ten.text(), "cookie": chu},
                 "Đã thêm tài khoản bằng cookie (đang chạy ngầm). Bấm “Đăng nhập / Hiện” để xem đã vào được chưa.")
        o_cookie.clear()
        o_ten.clear()
    nut_cookie.clicked.connect(_them_cookie)

    trang_thai = {"khoa": None, "dem": 0}

    def _ve(ds, cd):
        from PySide6 import QtGui
        ct_tu_chuyen.setChecked(bool(cd.get("tu_chuyen", True)))
        hoat_dong = sum(1 for x in ds if x.get("bat") and x.get("dang_nhap") == "HOẠT ĐỘNG")
        nhan_dem.setText("Đang hoạt động: %d tài khoản" % hoat_dong)
        nhan_tt.setText("Đã có tài khoản. Sẵn sàng dùng." if hoat_dong else
                        ("Chưa có tài khoản. Thêm tài khoản để bắt đầu." if not ds else "Chưa tài khoản nào đăng nhập xong."))
        bang.setRowCount(len(ds))
        for hang_so, tk in enumerate(ds):
            ma, ten = tk["id"], tk.get("ten", "")

            def _o(chu, giua=False, mau=None):
                o = QtWidgets.QTableWidgetItem(chu)
                if giua:
                    o.setTextAlignment(QtCore.Qt.AlignCenter)
                if mau:
                    o.setForeground(QtGui.QBrush(QtGui.QColor(mau)))
                return o

            def _khung():
                k = QtWidgets.QWidget()
                b = QtWidgets.QHBoxLayout(k)
                b.setContentsMargins(6, 4, 6, 4)
                b.setSpacing(6)
                b.setAlignment(QtCore.Qt.AlignCenter)
                return k, b

            bang.setItem(hang_so, 0, _o(str(hang_so + 1), True))
            k1, b1 = _khung()
            b1.addWidget(_tao_cong_tac(tk.get("bat"), lambda _=False, m=ma, t=ten, dang=bool(tk.get("bat")): _tk_lenh(
                dich_vu, "/tai-khoan/bat", {"id": m, "bat": not dang},
                ("Đã TẮT “%s”." if dang else "Đã BẬT “%s”, đang chạy ngầm.") % t)))
            bang.setCellWidget(hang_so, 1, k1)
            ten_hien = tk.get("tai_khoan") or ten
            if tk.get("tai_khoan") and ten and not ten.startswith(_TEN_DV.get(dich_vu, "~") + " "):
                ten_hien += "   (%s)" % ten
            if tk.get("dang_dung"):
                ten_hien += "   • đang dùng"
            bang.setItem(hang_so, 2, _o(ten_hien, False, "#8aa2ff" if tk.get("dang_dung") else None))
            dn = "ĐANG KIỂM TRA…" if tk.get("dang_kiem") else tk.get("dang_nhap", "CHƯA KIỂM TRA")
            mau = {"HOẠT ĐỘNG": "#4ade80", "CHƯA ĐĂNG NHẬP": "#fb7185"}.get(dn, "#fbbf24")
            bang.setItem(hang_so, 3, _o(dn, True, mau))
            k2, b2 = _khung()

            def _nut(chu, kieu, goi_y, ham):
                n = QtWidgets.QPushButton(chu)
                n.setObjectName(kieu)
                n.setToolTip(goi_y)
                n.setFixedSize(30, 28)
                n.clicked.connect(ham)
                b2.addWidget(n)
            _nut("✓", "icXanhLa", "Chọn dùng tài khoản này (và kiểm tra lại đăng nhập, hạn mức)", lambda _=False, m=ma, t=ten: _tk_lenh(
                dich_vu, "/tai-khoan/chon", {"id": m}, "Đang dùng “%s”." % t))
            dang_hien = bool(tk.get("dang_hien"))
            _nut("🌐", "icXanh", "Ẩn trình duyệt — cho chạy ngầm" if dang_hien else "Mở trình duyệt của tài khoản này để đăng nhập / xem",
                 lambda _=False, m=ma, t=ten, h=dang_hien: _tk_lenh(
                     dich_vu, "/tai-khoan/mo", {"id": m, "hien": not h, "dao": True},
                     "Đã đổi hiện / chạy ngầm cho trình duyệt của “%s”." % t))

            def _xoa(_=False, m=ma, t=ten):
                hoi = QtWidgets.QMessageBox.question(
                    trang, "Xoá tài khoản",
                    "Xoá tài khoản “%s” và toàn bộ dữ liệu đăng nhập của nó?\nKhông khôi phục được." % t)
                if hoi == QtWidgets.QMessageBox.Yes:
                    _tk_lenh(dich_vu, "/tai-khoan/xoa", {"id": m}, "Đã xoá “%s”." % t)
            _nut("🗑", "icDo", "Xoá tài khoản", _xoa)
            bang.setCellWidget(hang_so, 4, k2)
            han = tk.get("han_muc") or "—"
            if tk.get("kiem_luc"):
                han += " · kiểm lúc %s" % tk["kiem_luc"]
            han += " · " + ("đang hiện" if tk.get("dang_hien") else ("chạy ngầm" if tk.get("dang_chay") else "đã tắt"))
            bang.setItem(hang_so, 5, _o(han))
            dung = tk.get("dung_hom_nay")
            bang.setItem(hang_so, 6, _o("—" if dung is None else "{:,}".format(dung).replace(",", "."), True))
            bang.setRowHeight(hang_so, 44)

    def _nhip():
        try:
            if not trang.isVisible():
                return
            trang_thai["dem"] += 1
            if trang_thai["dem"] % 3 == 1:
                _tk_nap(dich_vu)
            du = _tk_du_lieu.get(dich_vu)
            if du and du[0] != trang_thai["khoa"]:
                trang_thai["khoa"] = du[0]
                _ve(du[1], du[2] if len(du) > 2 else {})
            cau = _tk_bao.get(dich_vu, "")
            if bao.text() != cau:
                bao.setText(cau)
        except Exception as exc:
            _log("nhip loi: %r" % (exc,))

    dong_ho = QtCore.QTimer(trang)
    dong_ho.setInterval(1000)
    dong_ho.timeout.connect(_nhip)
    dong_ho.start()
    return trang


def _mo_trang_tk(nut, dich_vu):
    """Hiện trang nhiều tài khoản ở vùng nội dung bên phải (ngăn xếp trang của app); không tìm được thì mở cửa sổ rời."""
    from PySide6 import QtCore, QtWidgets
    trang = _tk_trang.get(dich_vu)
    if trang is None:
        trang = _tk_tao_trang(dich_vu)
        _tk_trang[dich_vu] = trang
        ngan = None
        w = nut.parentWidget()
        for cap in range(6):
            w = w.parentWidget() if w is not None else None
            if w is None:
                break
            ds = [x for x in w.findChildren(QtWidgets.QStackedWidget) if not x.isAncestorOf(nut) and x.isVisible()]
            if ds:
                ngan = ds[0]
                _log("Ngan xep trang: cap %d, %d ung vien, %d trang, lop cha %s."
                     % (cap, len(ds), ngan.count(), type(w).__name__))
                break
        if ngan is not None:
            ngan.addWidget(trang)
            trang.setProperty("yts_ngan", True)
        else:
            _log("Khong tim thay ngan xep trang: mo cua so roi.")
            trang.setWindowFlags(QtCore.Qt.Window)
            trang.setWindowTitle("Tài khoản %s" % _TEN_DV.get(dich_vu, dich_vu))
            trang.resize(900, 520)
    if trang.property("yts_ngan"):
        trang.parentWidget().setCurrentWidget(trang)
    else:
        trang.show()
        trang.raise_()
        trang.activateWindow()
    _tk_nap(dich_vu)


_giu = []


def _cai():
    try:
        from PySide6 import QtCore, QtWidgets
        app = QtWidgets.QApplication.instance()
        dong_ho = QtCore.QTimer(app)
        dong_ho.setInterval(1500)
        dong_ho.timeout.connect(_kiem)
        dong_ho.start()
        _giu.append(dong_ho)
        _log("Da gan dong ho kiem nut.")
    except Exception as exc:
        _log("cai loi: %r" % (exc,))


def _cho():
    try:
        for _ in range(600):  # tối đa 5 phút
            time.sleep(0.5)
            qt = sys.modules.get("PySide6.QtWidgets")
            if qt is None:
                continue
            app = qt.QApplication.instance()
            if app is None:
                continue
            time.sleep(1.5)
            from PySide6 import QtCore
            QtCore.QTimer.singleShot(0, app, _cai)
            return
    except Exception as exc:
        _log("cho loi: %r" % (exc,))


if getattr(sys, "frozen", False):
    try:
        import _yts_muse_proxy  # noqa: F401 — proxy riêng từng tài khoản Muse (04/12/2026)
    except Exception as _loi:
        _log("nap muse proxy loi: %r" % (_loi,))
    try:
        _thread.start_new_thread(_cho, ())
    except Exception:
        pass
    try:
        import _yts_quy_trinh  # noqa: F401 — mục "Quy trình video" (09/12/2026)
    except Exception as _loi:
        _log("nap quy trinh loi: %r" % (_loi,))
    try:
        import _yts_muse_song_song # noqa: F401 — Muse chạy song song nhiều tài khoản (03/12/2026)
    except Exception as _loi:
        _log("nap muse song song loi: %r" % (_loi,))
    try:
        import _yts_muse_anh  # noqa: F401 — đính ảnh tham chiếu vào tin Muse (09/12/2026)
    except Exception as _loi:
        _log("nap muse anh loi: %r" % (_loi,))
