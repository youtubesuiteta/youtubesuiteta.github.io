# -*- coding: utf-8 -*-
"""Mở thẳng YoutubeSuiteAI.exe vẫn tự cập nhật (05/12/2026).

Nạp rất sớm (cuối functools, trước khi app dựng gì) nên CHỈ dùng sys + os. Nếu máy là bản đã cài
từ web (có cap_nhat.json + Mo-Youtube-Suite.bat) và app KHÔNG được mở qua bộ cập nhật, thì chạy
Mo-Youtube-Suite.bat (kiểm bản mới, tải, rồi mở lại app) và thoát bản exe này ngay.
Đặt biến YTS_QUA_CAP_NHAT trước khi chạy .bat → app được bộ cập nhật mở lại sẽ không vòng lại.
"""
import os
import sys


def _chuyen_qua_cap_nhat():
    if not getattr(sys, "frozen", False):
        return
    if os.environ.get("YTS_QUA_CAP_NHAT") or os.environ.get("YTS_KHONG_CAP_NHAT"):
        return
    app = os.path.dirname(os.path.abspath(sys.executable))
    bat = os.path.join(app, "Mo-Youtube-Suite.bat")
    for ten in ("cap_nhat.json", "cap_nhat.py", os.path.join("python", "python.exe")):
        if not os.path.exists(os.path.join(app, ten)):
            return   # máy của anh (bản gốc) hoặc gói thiếu bộ cập nhật: mở app như thường
    if not os.path.exists(bat):
        return
    os.environ["YTS_QUA_CAP_NHAT"] = "1"
    try:
        os.startfile(bat, "open", "", app)
    except Exception:
        return   # không chạy được .bat thì cứ mở app
    os._exit(0)


try:
    _chuyen_qua_cap_nhat()
except Exception:
    pass
