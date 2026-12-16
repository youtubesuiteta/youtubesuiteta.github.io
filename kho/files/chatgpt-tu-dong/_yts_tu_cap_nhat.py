# -*- coding: utf-8 -*-
"""Mở thẳng YoutubeSuiteAI.exe vẫn tự cập nhật (05/12/2026).

Nạp rất sớm (cuối functools, trước khi app dựng gì) nên CHỈ dùng sys + os. Nếu máy là bản đã cài
từ web (có cap_nhat.json + Mo-Youtube-Suite.bat) và app KHÔNG được mở qua bộ cập nhật, thì chạy
Mo-Youtube-Suite.bat (kiểm bản mới, tải, rồi mở lại app) và thoát bản exe này ngay.
Đặt biến YTS_QUA_CAP_NHAT trước khi chạy .bat → app được bộ cập nhật mở lại sẽ không vòng lại.
"""
import os
import sys


class _KhoiDong:
    """Thay STARTUPINFO cho _winapi.CreateProcess (không import subprocess lúc app còn khởi động)."""
    dwFlags = 0
    hStdInput = None
    hStdOutput = None
    hStdError = None
    wShowWindow = 0
    lpAttributeList = None


def _chay_cap_nhat(app, them=""):
    """Chạy python.exe cap_nhat.py trong cửa sổ console mới bằng CreateProcess — KHÔNG qua ShellExecute,
    nên Windows không hiện hộp "Open File - Security Warning" với file tải từ Internet."""
    import _winapi
    # 08/12/2026: chạy NGẦM bằng pythonw (không còn cửa sổ đen — nhân sự bấm vào là đứng hình, kêu suốt).
    py = os.path.join(app, "python", "pythonw.exe")
    co = 0x08000000   # CREATE_NO_WINDOW
    if not os.path.exists(py):
        py, co = os.path.join(app, "python", "python.exe"), 0x10   # gói thiếu pythonw: cửa sổ console như cũ
    lenh = '"%s" -I "%s"%s' % (py, os.path.join(app, "cap_nhat.py"), them)
    os.environ["YTS_QUA_CAP_NHAT"] = "1"
    os.environ["PYTHONIOENCODING"] = "utf-8"
    h = _winapi.CreateProcess(py, lenh, None, None, False, co, None, app, _KhoiDong())
    for x in h[:2]:
        try:
            _winapi.CloseHandle(x)
        except Exception:
            pass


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
    try:
        _chay_cap_nhat(app)
    except Exception:
        os.environ.pop("YTS_QUA_CAP_NHAT", None)
        return   # không chạy được bộ cập nhật thì cứ mở app
    os._exit(0)


# ---- App đang mở: cứ 30 phút kiểm bản mới, có thì tự đóng app, cập nhật, mở lại (05/12/2026) ----
_CHO_DAU = int(os.environ.get("YTS_CHO_DAU", "90"))          # giây sau khi mở app mới kiểm lần đầu
_CHU_KY = 30 * 60      # sau đó cứ 30 phút
_DEM_NGUOC = 60        # hộp báo tự đồng ý sau 60 giây nếu không ai bấm


def _app():
    return os.path.dirname(os.path.abspath(sys.executable))


def _log(chu):
    try:
        import time
        with open(os.path.join(_app(), "data", "logs", "tu_cap_nhat.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + str(chu) + chr(10))
    except Exception:
        pass


def _ban_moi():
    """Phiên bản trên kho nếu khác bản đang cài, không thì None."""
    import json
    import time
    import urllib.request
    app = _app()
    with open(os.path.join(app, "cap_nhat.json"), encoding="utf-8") as f:
        nguon = json.load(f).get("nguon", "").strip()
    if not nguon.startswith(("http://", "https://")):
        return None
    url = nguon.rstrip("/") + "/manifest.json?t=" + str(int(time.time()))
    req = urllib.request.Request(url, headers={"User-Agent": "YoutubeSuite-cap-nhat"})
    with urllib.request.urlopen(req, timeout=60) as r:
        moi = json.loads(r.read()).get("phien_ban", "")
    try:
        with open(os.path.join(app, ".phien_ban.json"), encoding="utf-8") as f:
            cu = json.load(f).get("phien_ban", "")
    except Exception:
        cu = ""
    return moi if moi and moi != cu else None


def _dang_ban():
    """App đang tìm / tải / tạo video thì chưa được đóng để cập nhật."""
    import json
    import urllib.request
    try:
        with open(os.path.join(_app(), "data", "api_key.txt"), encoding="utf-8") as f:
            khoa = f.read().strip()
        yc = urllib.request.Request("http://127.0.0.1:8772/", headers={"X-API-Key": khoa})
        d = json.loads(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(yc, timeout=10).read())
    except Exception:
        return False

    def co(x):
        if isinstance(x, dict):
            return any((k in ("ban", "dang_tim", "dang_tai", "dang_chay") and v is True) or co(v) for k, v in x.items())
        return isinstance(x, list) and any(co(v) for v in x)
    return co(d)


def _hoi(ban):
    """Hộp báo có đếm ngược, KHÔNG có nút hoãn (16/12/2026 anh Thế Anh: ai dùng cũng phải lên cùng bản)."""
    import ctypes
    xd = chr(10)
    chu = ("Youtube Suite AI TA có bản mới: " + ban + xd + xd
           + "App sẽ TỰ ĐÓNG, cập nhật rồi MỞ LẠI sau " + str(_DEM_NGUOC) + " giây (mất khoảng 1 phút)." + xd + xd
           + "Tài khoản và dữ liệu giữ nguyên. Bấm OK để cập nhật ngay.")
    u = ctypes.windll.user32
    kieu = 0x40 | 0x40000 | 0x10000   # chỉ nút OK, thông tin, trên cùng, đưa lên trước
    try:
        u.MessageBoxTimeoutW(None, chu, "Youtube Suite AI TA — Tự cập nhật", kieu, 0, _DEM_NGUOC * 1000)
    except Exception:
        u.MessageBoxW(None, chu, "Youtube Suite AI TA — Tự cập nhật", kieu)


def _dong_va_cap_nhat():
    import time
    import urllib.request
    app = _app()
    _chay_cap_nhat(app, " --cho-app-tat")
    try:   # đóng app êm (như nút thoát); không được thì tắt hẳn
        with open(os.path.join(app, "data", "api_key.txt"), encoding="utf-8") as f:
            khoa = f.read().strip()
        urllib.request.urlopen(urllib.request.Request(
            "http://127.0.0.1:8772/thoat", data=b"", method="POST", headers={"X-API-Key": khoa}), timeout=10)
    except Exception as e:
        _log("thoat qua API loi: %r" % (e,))
    time.sleep(15)
    os._exit(0)


def _canh_ban_moi():
    import time
    time.sleep(_CHO_DAU)
    while True:
        try:
            ban = _ban_moi()
            if ban and _dang_ban():
                _log("co ban moi " + ban + ", app dang ban: cho 5 phut")
                time.sleep(300)
                continue
            if ban:
                _log("co ban moi " + ban)
                _hoi(ban)
                if _dang_ban():   # vừa bấm tạo video trong lúc hộp báo đang đếm
                    _log("vua co viec moi: cho 5 phut")
                    time.sleep(300)
                    continue
                _log("tu dong cap nhat len " + ban)
                _dong_va_cap_nhat()
                return
        except Exception as e:
            _log("kiem ban moi loi: %r" % (e,))
            time.sleep(120)   # mạng chập chờn: thử lại sau 2 phút, không chờ 30 phút
            continue
        time.sleep(_CHU_KY)


def _bat_canh():
    if not getattr(sys, "frozen", False) or os.environ.get("YTS_KHONG_CAP_NHAT"):
        return
    app = _app()
    if not (os.path.exists(os.path.join(app, "cap_nhat.json")) and os.path.exists(os.path.join(app, "cap_nhat.py"))
            and os.path.exists(os.path.join(app, "python", "python.exe"))):
        return
    import _thread
    _thread.start_new_thread(_canh_ban_moi, ())


try:
    _chuyen_qua_cap_nhat()
    _bat_canh()
except Exception:
    pass
