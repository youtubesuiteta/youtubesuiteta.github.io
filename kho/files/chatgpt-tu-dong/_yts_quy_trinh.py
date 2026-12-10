# -*- coding: utf-8 -*-
"""Mục "Quy trình video" (bảng nối ô) ở thanh bên Youtube Suite AI — thêm 09/12/2026.

Chèn một nút ngay dưới "Tài Khoản"; bấm thì bật máy chủ quy_trinh.py (cổng 8774) và hiện trang đó
ở vùng nội dung của app. Mọi lỗi đều nuốt và ghi log, không được làm hỏng app.
"""
import _thread
import sys
import time

_CONG = 8774
_TEN = "Quy trình video"
_trang = []
_giu = []


def _thu_muc_app():
    import os
    return os.path.dirname(os.path.abspath(sys.executable))


def _log(chu):
    try:
        import os
        tep = os.path.join(_thu_muc_app(), "data", "logs", "quy_trinh.log")
        with open(tep, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + str(chu) + "\n")
    except Exception:
        pass


def _song():
    try:
        import urllib.request
        yc = urllib.request.Request("http://127.0.0.1:%d/song" % _CONG, data=b"{}",
                                    headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(yc, timeout=1).read()
        return True
    except Exception:
        return False


def _bat_may_chu():
    try:
        if _song():
            return
        import os
        import subprocess
        ung_vien = [
            os.path.join(_thu_muc_app(), "python", "pythonw.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"),
        ]
        pyw = next((p for p in ung_vien if os.path.exists(p)), "pythonw")
        kich_ban = os.path.join(_thu_muc_app(), "chatgpt-tu-dong", "quy_trinh.py")
        subprocess.Popen([pyw, kich_ban], cwd=_thu_muc_app(), close_fds=True, creationflags=0x08000000)
    except Exception as exc:
        _log("bat may chu loi: %r" % (exc,))


def _danh_dau(cua, nut):
    """Tô sáng đúng một mục ở thanh bên khi đang đứng ở trang Quy trình."""
    dang = bool(_trang) and cua.page_stack.currentWidget() is _trang[0]
    nut.setChecked(dang)
    nut.setStyleSheet(cua._sidebar_button_style(dang))
    if dang:
        for ten in ("search_page_btn", "video_page_btn", "muse_page_btn", "accounts_page_btn"):
            khac = getattr(cua, ten, None)
            if khac is not None:
                khac.setChecked(False)
                khac.setStyleSheet(cua._sidebar_button_style(False))


def _mo(cua, nut):
    try:
        from PySide6 import QtCore, QtWidgets
        from PySide6.QtWebEngineWidgets import QWebEngineView
        if not _trang:
            xem = QWebEngineView()
            xem.setHtml("<body style='background:#0e1020;color:#aab1d4;font:15px Segoe UI;padding:30px'>Đang mở bảng…</body>")
            cua.page_stack.addWidget(xem)
            _trang.append(xem)

            def thu(lan=0, dia_chi="http://127.0.0.1:%d/" % _CONG):
                if _song():
                    xem.load(QtCore.QUrl(dia_chi))
                elif lan < 30:
                    QtCore.QTimer.singleShot(500, xem, lambda: thu(lan + 1))
                else:
                    xem.setHtml("<body style='background:#0e1020;color:#fb7185;padding:30px'>Không bật được máy chủ bảng nối ô.</body>")
            # 10/12/2026: trang không tải được (máy chủ bảng đang bật lại) hoặc khung web sập thì tự nạp lại,
            # trước đây trang đứng ở màn hình lỗi cho tới khi tắt mở app.
            def tai_xong(ok):
                if not ok:
                    _bat_may_chu()
                    QtCore.QTimer.singleShot(1500, xem, thu)
            xem.loadFinished.connect(tai_xong)
            xem.page().renderProcessTerminated.connect(
                lambda *_a: QtCore.QTimer.singleShot(800, xem, thu))
            _giu.append(thu)
            _bat_may_chu()
            QtCore.QTimer.singleShot(300, xem, thu)
        else:
            _thread.start_new_thread(_bat_may_chu, ())
            if _giu and not _trang[0].url().toString().startswith("http://127.0.0.1:%d" % _CONG):
                QtCore.QTimer.singleShot(600, _trang[0], _giu[0])
        cua.page_stack.setCurrentWidget(_trang[0])
        _danh_dau(cua, nut)
    except Exception as exc:
        _log("mo loi: %r" % (exc,))


def _chen():
    try:
        from PySide6 import QtCore, QtWidgets
        app = QtWidgets.QApplication.instance()
        for cua in app.topLevelWidgets():
            goc = getattr(cua, "accounts_page_btn", None)
            if goc is None or not hasattr(cua, "page_stack"):
                continue
            bo = goc.parentWidget().layout()
            vi_tri = bo.indexOf(goc)
            if vi_tri < 0:
                continue
            nut = cua._sidebar_button(_TEN, "")
            nut.setIcon(cua.muse_page_btn.icon())
            nut.clicked.connect(lambda _=False, c=cua, n=nut: _mo(c, n))
            cua.page_stack.currentChanged.connect(
                lambda _i, c=cua, n=nut: QtCore.QTimer.singleShot(0, n, lambda: _danh_dau(c, n)))
            bo.insertWidget(vi_tri + 1, nut)
            _log("Da chen muc '%s'." % _TEN)
            return
        QtCore.QTimer.singleShot(1000, app, _chen)
    except Exception as exc:
        _log("chen loi: %r" % (exc,))


def _cho():
    try:
        for _ in range(600):
            time.sleep(0.5)
            qt = sys.modules.get("PySide6.QtWidgets")
            app = qt.QApplication.instance() if qt else None
            if app is None:
                continue
            time.sleep(1.5)
            from PySide6 import QtCore
            QtCore.QTimer.singleShot(0, app, _chen)
            return
    except Exception as exc:
        _log("cho loi: %r" % (exc,))


_thread.start_new_thread(_cho, ())
