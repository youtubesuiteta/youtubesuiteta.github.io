# -*- coding: utf-8 -*-
"""Muse chạy SONG SONG nhiều tài khoản trong Youtube Suite AI (thêm 03/12/2026).

App gốc chỉ có MỘT trang Muse + MỘT bộ chạy (MuseRunner): tài khoản đang chọn hết hạn mức mới xoay sang
tài khoản khác, nên 5 tài khoản vẫn chỉ tạo 1 tin mỗi lúc. Module này (nạp cùng _yts_chrome_rieng từ
base_library.zip) vá bộ điều phối ChatVideoDispatcher lúc chạy:

- Thêm tối đa 9 "luồng phụ": mỗi luồng = một trang Muse riêng (MuseClient, profile của MỘT tài khoản) + một
  MuseRunner riêng, dùng CHUNG hàng đợi + khoá CSV + file log với luồng chính. Luồng nào rảnh thì lấy batch kế.
- Luồng chính vẫn dùng tài khoản đang chọn và bộ xoay vòng gốc; các luồng phụ mỗi luồng giữ cố định một
  tài khoản khác (đã tick xoay vòng, còn cookie, không tạm nghỉ, còn hạn mức). Bộ xoay vòng gốc coi tài khoản
  đang bị luồng phụ giữ là "đang bận" nên không nhảy vào trùng.
- Luồng phụ: trước mỗi tin đọc hạn mức của chính tài khoản đó; hết hạn mức tuần / mất đăng nhập / tạm nghỉ thì
  rút lui, các luồng khác làm nốt. Mỗi video lưu xong cộng vào bộ đếm của đúng tài khoản đó.

Mọi lỗi đều nuốt và ghi log, không được làm hỏng app. Gỡ: python gan_nut_vao_app.py go (trả base_library gốc).
"""
import sys
import time
import _thread

SO_LUONG_PHU_TOI_DA = 9  # + luồng chính = 10 tài khoản cùng lúc
_M_DIEU_PHOI = "features.generation.application.chat_video_dispatcher"
_M_RUNNER = "features.generation.application.muse_runner"
_M_QUAN_LY = "features.generation.application.muse_accounts"
_M_CLIENT = "providers.muse.muse_client"
_M_KHO = "providers.muse.account_store"


def _log(chu):
    try:
        import os
        tep = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "data", "logs", "muse_song_song.log")
        with open(tep, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + str(chu) + "\n")
    except Exception:
        pass


def _bao_ve(ham):
    """Lỗi trong phần vá: ghi log rồi để app chạy tiếp (không ném ra Qt)."""
    def boc(*a, **k):
        try:
            return ham(*a, **k)
        except Exception:
            import traceback
            _log("loi %s:\n%s" % (ham.__name__, traceback.format_exc()))
    boc.__name__ = ham.__name__
    return boc


# --------------------------------------------------------------------------- cổng tài khoản của luồng phụ
class _CongTaiKhoan:
    """Thay MuseAccountManager.gate cho MỘT luồng phụ: chỉ kiểm hạn mức tài khoản của luồng đó, không xoay."""

    def __init__(self, ql, client):
        self.ql = ql          # MuseAccountManager gốc (dùng chung kho + profile + bảng tạm nghỉ)
        self.client = client  # MuseClient riêng của luồng này
        self.ma = None        # id tài khoản đang giữ

    def tai_khoan(self):
        return self.ql.store.get(self.ma) if self.ma else None

    def ten(self):
        tk = self.tai_khoan()
        return tk.name if tk else "?"

    @_bao_ve
    def gate(self, callback):
        tk = self.tai_khoan()
        if tk is None:
            return callback(False, "Luồng phụ chưa có tài khoản Muse.", False)
        if not tk.enabled or getattr(tk, "cookie_invalid", False):
            return callback(False, 'Tài khoản Muse "%s" không dùng được (bỏ tick hoặc cookie hết hiệu lực).' % tk.name, False)
        if _cooling_goc(self.ql, tk.id, None):
            return callback(False, 'Tài khoản Muse "%s" đang tạm nghỉ.' % tk.name, False)
        ma = tk.id

        def doc_xong(rows, error):
            try:
                kho = sys.modules[_M_KHO]
                tk2 = self.ql.store.get(ma)
                if tk2 is None:
                    return callback(False, "Tài khoản đã bị xoá.", False)
                if rows is None:
                    if self.client.state == sys.modules[_M_CLIENT].MUSE_NOT_LOGGED_IN:
                        tk2.cookie_invalid = True
                        self.ql.store.save()
                        self.ql.accounts_changed.emit()
                        return callback(False, 'Tài khoản Muse "%s" chưa đăng nhập (cookie hết hiệu lực?).' % tk2.name, False)
                    self.ql.log_message.emit("WARN", 'Không đọc được hạn mức Muse "%s" (%s), vẫn gửi tiếp.' % (tk2.name, error))
                    return callback(True, "", False)
                bay_gio = time.time()
                tk2.cookie_invalid = False
                kho.apply_usage(tk2, rows, bay_gio)
                self.ql.store.save()
                self.ql.accounts_changed.emit()
                if tk2.status(bay_gio) == kho.STATUS_READY or tk2.free_percent is None:
                    return callback(True, "", False)
                # Hết hạn mức tuần: chỉ dùng tokens khi mọi tài khoản khác cũng đã hết tuần (đúng quy tắc của app).
                con_tuan = any(a.id != ma and a.enabled and not getattr(a, "cookie_invalid", False)
                               and a.weekly_available(bay_gio) for a in self.ql.store.accounts)
                if tk2.tokens_available() and not con_tuan:
                    return callback(True, "", False)
                return callback(False, 'Tài khoản Muse "%s" đã hết hạn mức tuần.' % tk2.name, False)
            except Exception as exc:
                _log("doc han muc loi: %r" % (exc,))
                callback(True, "", False)

        self.client.read_usage(doc_xong)

    @_bao_ve
    def khong_tra_video(self):
        """Muse không trả video cho cả batch: tài khoản này nghỉ một lúc (luồng sẽ rút lui ở tin kế)."""
        tk = self.tai_khoan()
        if tk is None:
            return
        nghi = getattr(sys.modules[_M_QUAN_LY], "UNAVAILABLE_COOLDOWN_SECONDS", 600)
        self.ql._cooldown[tk.id] = time.time() + nghi
        self.ql.log_message.emit("WARN", 'Tài khoản Muse "%s" không trả video, tạm nghỉ tới %s.'
                                 % (tk.name, time.strftime("%H:%M", time.localtime(time.time() + nghi))))
        self.ql.accounts_changed.emit()

    @_bao_ve
    def dem_video(self, *_):
        if self.ma:
            self.ql.store.count_video(self.ma)
            self.ql.accounts_changed.emit()


# --------------------------------------------------------------------------- vá kho tài khoản: lưu không làm rớt
def _va_kho():
    """07/12/2026: MuseAccountStore.save() gốc ghi ĐÈ cả tệp bằng danh sách đang nhớ. Hai tiến trình app cùng
    mở (cửa sổ chính + bản chạy ngầm --web) thì bản giữ danh sách cũ ghi đè, làm rớt tài khoản vừa thêm ở bản
    kia (anh mất 15 tài khoản). Vá: trước khi lưu, đọc lại tệp; tài khoản có trên đĩa mà bộ nhớ chưa có (và
    không phải do chính tiến trình này xoá) thì nhận vào rồi mới ghi."""
    import json
    from dataclasses import fields
    for ten_m, ten_lop, ten_tk in ((_M_KHO, "MuseAccountStore", "MuseAccount"),
                                   ("providers.meta_ai.account_store", "MetaAccountStore", "MetaAccount")):
        m = sys.modules.get(ten_m)
        lop = getattr(m, ten_lop, None)
        Tk = getattr(m, ten_tk, None)
        if lop is None or Tk is None or getattr(lop, "_yts_luu_gop", False):
            continue

        def tao(lop=lop, Tk=Tk, ten_lop=ten_lop):
            luu_goc, xoa_goc = lop.save, lop.remove
            truong = {f.name for f in fields(Tk)}

            def gop(self):
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8"))
                except Exception:
                    return
                da_xoa = getattr(self, "_yts_da_xoa", ())
                co = {a.id for a in self.accounts}
                them = 0
                for item in (raw.get("accounts") or []):
                    ma = item.get("id") if isinstance(item, dict) else None
                    if not ma or ma in co or ma in da_xoa:
                        continue
                    try:
                        self.accounts.append(Tk(**{k: v for k, v in item.items() if k in truong}))
                        co.add(ma)
                        them += 1
                    except Exception as exc:
                        _log("gop tai khoan %s loi: %r" % (ma, exc))
                if them:
                    _log("%s: nhan lai %d tai khoan co tren dia truoc khi luu (tong %d)."
                         % (ten_lop, them, len(self.accounts)))

            def save(self, *a, **k):
                try:
                    gop(self)
                except Exception as exc:
                    _log("gop truoc khi luu loi: %r" % (exc,))
                return luu_goc(self, *a, **k)

            def remove(self, account_id, *a, **k):
                try:
                    if not hasattr(self, "_yts_da_xoa"):
                        self._yts_da_xoa = set()
                    self._yts_da_xoa.add(account_id)
                except Exception:
                    pass
                return xoa_goc(self, account_id, *a, **k)

            lop.save, lop.remove = save, remove
            lop._yts_luu_gop = True
        tao()
        _log("Da va %s: luu khong lam rot tai khoan." % ten_lop)


# --------------------------------------------------------------------------- vá bộ quản lý tài khoản gốc
_dang_giu = set()  # id tài khoản đang bị luồng phụ giữ (đang chạy)
_cooling_goc_ham = None


def _cooling_goc(ql, ma, now):
    return _cooling_goc_ham(ql, ma, now) if _cooling_goc_ham else False


def _va_quan_ly():
    global _cooling_goc_ham
    lop = sys.modules[_M_QUAN_LY].MuseAccountManager
    if getattr(lop, "_yts_da_va", False):
        return
    _cooling_goc_ham = lop.cooling

    def cooling(self, account_id, now=None):
        # Bộ xoay vòng gốc không được nhảy sang tài khoản một luồng phụ đang dùng.
        if account_id in _dang_giu and account_id != self.store.current_id:
            return True
        return _cooling_goc_ham(self, account_id, now)

    lop.cooling = cooling
    lop._yts_da_va = True


# --------------------------------------------------------------------------- vá bộ điều phối
def _ql_cua(dp):
    gate = getattr(dp.muse, "account_gate", None)
    return getattr(gate, "__self__", None)


def _phu(dp):
    return getattr(dp, "_yts_phu", [])


def _tat_ca(dp):
    return [dp.muse] + [p["runner"] for p in _phu(dp)] + [dp.meta]


def _co_muse(dp):
    d = sys.modules[_M_DIEU_PHOI]
    return dp.mode in (d.MODE_MUSE, d.MODE_BOTH)


def _dang_chay(r):
    return bool(r.running) and not r.retired


def _tao_luong_phu(dp, so):
    """Dựng luồng phụ thứ `so`: trang Muse riêng + MuseRunner riêng dùng chung hàng đợi/khoá/log."""
    ql = _ql_cua(dp)
    m_runner = sys.modules[_M_RUNNER]
    client = sys.modules[_M_CLIENT].MuseClient(ql.browser.profile, ql.parent())
    cong = _CongTaiKhoan(ql, client)
    r = m_runner.MuseRunner(client, dp, queue=dp._queue, lock_owner=dp.muse._lock_owner, logger=dp.muse.logger)
    r.account_gate = cong.gate
    r.on_unavailable = cong.khong_tra_video
    r.video_saved.connect(cong.dem_video)
    r.set_batch_size(dp.muse.batch_size)
    if dp.muse.csv_path is not None:
        r.set_project(str(dp.muse.csv_path), start_log=False)
    log_goc = r._log

    def _log_co_ten(level, message, _goc=log_goc, _cong=cong, _so=so):
        _goc(level, "[Muse %d · %s] %s" % (_so, _cong.ten(), message))
    r._log = _log_co_ten
    r.job_changed.connect(dp.job_changed)
    r.log_message.connect(dp.log_message)
    r.alert.connect(dp.alert)
    r.running_changed.connect(lambda running, rr=r: dp._on_runner_changed(rr, running))
    r.running_changed.connect(lambda running, rr=r, c=cong: _nha_tk(rr, c, running))
    r.peer_active = lambda rr=r: _con_luong_khac(dp, rr)
    r.retired = True  # chưa có tài khoản thì không tự chạy
    _log("Da dung luong phu Muse %d." % so)
    return {"runner": r, "client": client, "cong": cong, "so": so}


def _nha_tk(r, cong, running):
    if not running:
        _dang_giu.discard(cong.ma)


def _dong_bo_giu(dp):
    """Chỉ giữ tài khoản của luồng phụ ĐANG chạy (luồng được giao mà không bắt đầu thì nhả ra cho bộ xoay vòng)."""
    _dang_giu.clear()
    _dang_giu.update(p["cong"].ma for p in _phu(dp) if p["runner"].running and p["cong"].ma)


def _con_luong_khac(dp, r):
    return any(x is not r and _dang_chay(x) for x in dp.runners())


@_bao_ve
def _phan_tai_khoan(dp):
    """Giao tài khoản cho các luồng phụ đang rảnh: mỗi luồng một tài khoản khác tài khoản đang chọn và khác nhau."""
    if not _co_muse(dp):
        return
    ql = _ql_cua(dp)
    if ql is None:
        return
    store = ql.store
    bay_gio = time.time()
    dang_chon = store.current_id
    dang_dung = {dang_chon} | {p["cong"].ma for p in _phu(dp) if p["runner"].running}
    dung_duoc = [a for a in store.accounts
                 if a.enabled and not getattr(a, "cookie_invalid", False) and not _cooling_goc(ql, a.id, bay_gio)]
    # Đúng quy tắc của app: còn tài khoản nào còn hạn mức tuần thì chỉ dùng hạn mức tuần; mọi tài khoản đã
    # hết tuần mới dùng tokens (gate của luồng phụ cũng xét y như vậy, nên không giao rồi lại bị từ chối).
    if any(a.weekly_available(bay_gio) for a in dung_duoc):
        ung_vien = [a for a in dung_duoc if a.weekly_available(bay_gio)]
    else:
        ung_vien = [a for a in dung_duoc if a.tokens_available()]
    ung_vien = [a for a in ung_vien if a.id not in dang_dung]
    if not hasattr(dp, "_yts_phu"):
        dp._yts_phu = []
    can = min(SO_LUONG_PHU_TOI_DA, len([a for a in store.accounts if a.enabled]) - 1)
    while len(dp._yts_phu) < can:
        dp._yts_phu.append(_tao_luong_phu(dp, len(dp._yts_phu) + 2))
    for p in dp._yts_phu:
        r, cong = p["runner"], p["cong"]
        if r.running:
            continue
        if not ung_vien:
            cong.ma = None
            r.retired = True
            continue
        tk = ung_vien.pop(0)
        if cong.ma != tk.id:
            cong.ma = tk.id
            p["client"].set_profile(ql.profile_for(tk))
        _dang_giu.add(tk.id)
        r.retired = False
        r.set_batch_size(dp.muse.batch_size)
        if dp.muse.csv_path is not None and r.csv_path != dp.muse.csv_path:
            r.set_project(str(dp.muse.csv_path), start_log=False)


def _va_dieu_phoi():
    d = sys.modules[_M_DIEU_PHOI]
    lop = d.ChatVideoDispatcher
    if getattr(lop, "_yts_da_va", False):
        return
    goc_resume_idle = lop._resume_idle

    def runners(self):
        phu = [p["runner"] for p in _phu(self) if p["cong"].ma]
        if self.mode == d.MODE_MUSE:
            return [self.muse] + phu
        if self.mode == d.MODE_META:
            return [self.meta]
        return [self.muse] + phu + [self.meta]

    def running(self):
        return any(r.running for r in _tat_ca(self))

    def set_batch_size(self, size):
        for r in _tat_ca(self):
            r.set_batch_size(size)

    def set_project(self, csv_path):
        self.muse.set_project(csv_path)
        for r in _tat_ca(self)[1:]:
            r.set_project(csv_path, start_log=False)

    def enqueue(self, jobs, allow_resubmit=False):
        dang_tao = {id(j) for r in _tat_ca(self) for j in r._batch}
        jobs = [j for j in jobs if id(j) not in dang_tao]
        _phan_tai_khoan(self)
        ds = self.runners()
        self._user_stopped = False
        them = ds[0].enqueue(jobs, allow_resubmit=allow_resubmit)
        for r in ds[1:]:
            r.retired = False
            r.resume()
        _dong_bo_giu(self)
        so_muse = sum(1 for r in ds if r is not self.meta)
        if them and so_muse > 1:
            self.log_message.emit("INFO", "Chạy song song %d tài khoản Muse%s: luồng nào rảnh thì lấy batch kế; "
                                  "một tài khoản hết hạn mức thì các luồng khác làm nốt."
                                  % (so_muse, " + Meta AI" if self.meta in ds else ""))
        elif them and len(ds) > 1:
            self.log_message.emit("INFO", "Chạy song song Muse + Meta AI: bên nào rảnh thì lấy batch kế; "
                                  "một bên hết hạn mức thì bên kia làm nốt.")
        self._sync_running()
        return them

    def stop(self):
        self._user_stopped = True
        for r in _tat_ca(self):
            r.stop()
        self._sync_running()

    def shutdown(self):
        self._user_stopped = True
        for r in _tat_ca(self):
            r.shutdown()

    def active_count(self):
        return sum(r.active_count() for r in _tat_ca(self))

    def provider_of(self, job):
        for r in _tat_ca(self):
            if job in r._batch:
                return r.spec.name
        return ""

    def _resume_idle(self):
        _phan_tai_khoan(self)
        kq = goc_resume_idle(self)
        _dong_bo_giu(self)
        return kq

    # `running` của app gốc là property (local_api đọc `chat_video.running` không có ngoặc).
    if isinstance(lop.__dict__.get("running"), property):
        running = property(running)
    for ten, ham in (("runners", runners), ("running", running), ("set_batch_size", set_batch_size),
                     ("set_project", set_project), ("enqueue", enqueue), ("stop", stop), ("shutdown", shutdown),
                     ("active_count", active_count), ("provider_of", provider_of), ("_resume_idle", _resume_idle)):
        setattr(lop, ten, ham)
    lop._yts_da_va = True


def _va_peer_active():
    """Bộ điều phối có sẵn lúc app dựng xong: thay peer_active của 2 luồng gốc để tính cả luồng phụ."""
    qt = sys.modules.get("PySide6.QtWidgets")
    app = qt.QApplication.instance() if qt else None
    if app is None:
        return False
    d = sys.modules[_M_DIEU_PHOI]
    for w in app.topLevelWidgets():
        dp = getattr(w, "chat_video", None)
        if isinstance(dp, d.ChatVideoDispatcher):
            if getattr(dp, "_yts_peer", False):
                return True
            for r in (dp.muse, dp.meta):
                r.peer_active = (lambda rr=r, ddp=dp: _con_luong_khac(ddp, rr))
            dp._yts_peer = True
            _log("Da va peer_active cho bo dieu phoi.")
            return True
    return False


def _cho():
    try:
        for _ in range(1200):  # tối đa 10 phút
            time.sleep(0.5)
            if all(m in sys.modules for m in (_M_DIEU_PHOI, _M_RUNNER, _M_QUAN_LY, _M_CLIENT, _M_KHO)):
                break
        else:
            _log("Khong thay module Muse cua app: bo qua.")
            return
        try:
            _va_kho()
        except Exception as exc:
            _log("va kho loi: %r" % (exc,))
        _va_quan_ly()
        _va_dieu_phoi()
        _log("Da va Muse song song (toi da %d tai khoan cung luc)." % (SO_LUONG_PHU_TOI_DA + 1))
        from PySide6 import QtCore
        qt = sys.modules.get("PySide6.QtWidgets")
        for _ in range(600):
            time.sleep(0.5)
            app = qt.QApplication.instance() if qt else None
            if app is not None:
                QtCore.QTimer.singleShot(0, app, _bao_ve(_lap_peer))
                return
    except Exception as exc:
        _log("cho loi: %r" % (exc,))


def _lap_peer():
    from PySide6 import QtCore, QtWidgets
    if not _va_peer_active():
        QtCore.QTimer.singleShot(1000, QtWidgets.QApplication.instance(), _bao_ve(_lap_peer))
        return
    _va_trang_tai_khoan()
    dong_ho = QtCore.QTimer(QtWidgets.QApplication.instance())
    dong_ho.setInterval(2000)
    dong_ho.timeout.connect(_bao_ve(_va_nut_dang_nhap))
    dong_ho.start()
    _giu.append(dong_ho)
    _va_nut_dang_nhap()


_giu = []


# --------------------------------------------------------------------------- trang Tài khoản > Muse
def _va_trang_tai_khoan():
    """Trạng thái "hết hạn mức tuần" của Muse vẫn tạo được video bằng tokens (status chỉ ra weekly_out khi còn
    tokens; hết cả tokens mới là all_out) → hiện là ĐANG DÙNG ĐƯỢC, không báo "chưa có tài khoản nào dùng được"."""
    w = sys.modules.get("ui.pages.accounts_wiring")
    if w is None or not isinstance(getattr(w, "_MUSE_STATUS", None), dict):
        _log("Khong thay _MUSE_STATUS: bo qua sua trang thai.")
        return
    w._MUSE_STATUS["weekly_out"] = (w.STATE_OK, "Hết tuần · dùng tokens")
    _log("Da sua trang thai weekly_out = dung duoc (tokens).")


_cua_so_dn = {}  # id tài khoản Muse -> cửa sổ đăng nhập đang mở


def _ql_muse():
    from PySide6 import QtWidgets
    d = sys.modules[_M_DIEU_PHOI]
    for w in QtWidgets.QApplication.instance().topLevelWidgets():
        dp = getattr(w, "chat_video", None)
        if isinstance(dp, d.ChatVideoDispatcher):
            return _ql_cua(dp)
    return None


def _duong_di(account_id):
    """(chữ, có proxy không): tài khoản này đang ra mạng bằng đường nào."""
    try:
        import _yts_muse_proxy_lam as lam
        import _yts_proxy_chung as ch
        v = lam.doc_bang().get(account_id)
        if isinstance(v, dict) and v.get("host"):
            return "proxy riêng %s %s" % (v["host"], v.get("nuoc", "")), True
        p = ch._dang() if ch.ap_cho("muse") else None
        if p:
            return "proxy chung %s %s" % (p["host"], p.get("ten_nuoc", "")), True
        if lam._mac_dinh:
            return "proxy SOCKS5 của app", True
    except Exception as exc:
        _log("duong di loi: %r" % (exc,))
        return "chưa rõ", False
    return "KHÔNG có proxy (IP Việt Nam)", False


def _dang_tao_video():
    from PySide6 import QtWidgets
    for w in QtWidgets.QApplication.instance().topLevelWidgets():
        dp = getattr(w, "chat_video", None)
        if dp is not None and getattr(dp, "running", False):
            return True
    return False


def _thanh_dang_nhap(view, tk, url):
    """Thanh trên cửa sổ 🌐: đăng nhập MỚI ngay qua proxy của tài khoản (12/12/2026).
    Cookie lấy từ Chrome thường là phiên tạo ở IP Việt Nam, đem chạy qua IP Mỹ thì trang Muse báo lỗi."""
    from PySide6 import QtCore, QtWidgets
    thanh = QtWidgets.QWidget()
    thanh.setStyleSheet("QWidget{background:#0e1624;color:#e6e8ef;}"
                        "QPushButton{background:#4f46e5;color:white;border:0;border-radius:6px;padding:7px 14px;font-weight:700;}")
    h = QtWidgets.QHBoxLayout(thanh)
    h.setContentsMargins(12, 8, 12, 8)
    chu = QtWidgets.QLabel("Đang đi qua: " + _duong_di(tk.id)[0])
    nut = QtWidgets.QPushButton("Đăng nhập mới")
    thanh.nut_moi = nut
    nut.setToolTip("Xoá phiên cũ của riêng tài khoản này trong app rồi mở trang đăng nhập Muse.")
    cach = QtWidgets.QPushButton("Cách sửa lỗi")
    cach.setStyleSheet("background:#1f2a44;")
    cach.clicked.connect(lambda _=False: _bao_ve(_bang_huong_dan)(thanh.window()))
    h.addWidget(chu, 1)
    h.addWidget(cach)
    h.addWidget(nut)

    def bam():
        duong, co = _duong_di(tk.id)
        chu.setText("Đang đi qua: " + duong)
        if _dang_tao_video():
            QtWidgets.QMessageBox.information(thanh, "Đăng nhập mới", "App đang tạo video. Chờ xong rồi làm.")
            return
        hoi = "Xoá phiên đăng nhập cũ của %s trong app rồi đăng nhập lại?\n\nĐang đi qua: %s" % (tk.name, duong)
        if not co:
            hoi += "\n\n⚠ Chưa có proxy: phiên mới sẽ dính IP Việt Nam. Nên gắn proxy trước."
        if QtWidgets.QMessageBox.question(thanh, "Đăng nhập mới", hoi) != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        _xoa_phien(view, url)

    nut.clicked.connect(lambda _=False: _bao_ve(bam)())
    return thanh


_LOI_PHIEN = ("đã xảy ra lỗi", "something went wrong", "chưa đăng nhập", "not logged in")


def _nuoc_proxy(account_id):
    """Mã nước của proxy tài khoản đang đi ("" = chưa rõ / không có proxy)."""
    try:
        import _yts_muse_proxy_lam as lam
        import _yts_proxy_chung as ch
        v = lam.doc_bang().get(account_id)
        if isinstance(v, dict) and v.get("host"):
            return str(v.get("nuoc") or "").upper()
        p = ch._dang() if ch.ap_cho("muse") else None
        return str((p or {}).get("nuoc") or "").upper()
    except Exception:
        return ""


def _la_trang_loi(chu):
    """Trang chỉ có một dòng báo lỗi (trang Muse bình thường hay đoạn chat có chữ "lỗi" thì dài hơn nhiều)."""
    c = " ".join(str(chu or "").split()).lower()
    return 0 < len(c) < 160 and any(x in c for x in _LOI_PHIEN)


_HUONG_DAN = """<h2 style="color:#ffffff;margin:0 0 6px 0">Cách sửa lỗi Muse</h2>
<p style="color:#9fb0d0;margin:0 0 10px 0">Dùng khi gặp “Đã xảy ra lỗi”, “Chưa đăng nhập” hoặc “chưa khả dụng ở khu vực”.</p>
<p><b style="color:#7dd3fc">1. Xem proxy có được Muse nhận không.</b> Vào <b>Cài Đặt → Proxy</b>, bấm <b>Kiểm tra proxy</b>.
Proxy ghi nước Mỹ vẫn có thể bị Muse từ chối.</p>
<p><b style="color:#7dd3fc">2. Hiện “Muse từ chối” thì dán proxy Mỹ khác</b> vào ô Thêm proxy rồi bấm <b>Thêm và kiểm tra</b>.
Dòng nào hiện <b style="color:#4ade80">“Muse nhận ✓”</b> là dùng được, app tự chuyển sang dòng đó. Tài khoản không hỏng, không cần đăng nhập lại.</p>
<p><b style="color:#7dd3fc">3. Proxy được nhận mà vẫn lỗi:</b> trang Tài Khoản → 🌐 → nút tím <b>“Đăng nhập mới”</b>,
gõ mail và mã ngay trong cửa sổ đó. Không dán cookie từ Chrome thường.</p>
<p><b style="color:#7dd3fc">4. Báo “khu vực” khi tạo video:</b> bấm dấu + mở đoạn chat mới rồi gửi lại. Vẫn báo thì làm bước 3, lúc proxy đang “Muse nhận ✓”.</p>
<p style="color:#fcd34d"><b>Vẫn lỗi?</b> Chụp cả màn hình trang Cài Đặt → Proxy gửi quản lý.</p>"""


def _muse_tu_choi(account_id):
    """Proxy tài khoản đang đi có bị Muse từ chối IP không (kết quả chấm gần nhất)."""
    try:
        import _yts_proxy_chung as ch
        p, _rieng = ch._proxy_cua_tk(account_id)
        return bool(p) and p.get("muse") == "tu_choi"
    except Exception:
        return False


def _cham_lai(account_id):
    try:
        import threading
        import _yts_proxy_chung as ch
        threading.Thread(target=ch._an_toan, args=(ch.tu_cham, account_id), daemon=True).start()
    except Exception as exc:
        _log("cham lai loi: %r" % (exc,))


def _bang_huong_dan(cua):
    """Bảng "Cách sửa lỗi": không chặn cửa sổ, mở lần nữa thì đưa bảng cũ lên trước."""
    from PySide6 import QtCore, QtWidgets
    cu = cua.findChild(QtWidgets.QDialog, "yts_huong_dan")
    if cu is None:
        cu = QtWidgets.QDialog(cua)
        cu.setObjectName("yts_huong_dan")
        cu.setWindowTitle("Cách sửa lỗi đăng nhập Muse")
        cu.setStyleSheet("QDialog{background:#0e1624;}QLabel{color:#e6e8ef;font-size:14px;background:transparent;}"
                         "QPushButton{background:#4f46e5;color:white;border:0;border-radius:6px;padding:9px 20px;font-weight:700;}")
        cot = QtWidgets.QVBoxLayout(cu)
        cot.setContentsMargins(22, 18, 22, 16)
        nhan = QtWidgets.QLabel(_HUONG_DAN)
        nhan.setTextFormat(QtCore.Qt.TextFormat.RichText)
        nhan.setWordWrap(True)
        nhan.setFixedWidth(600)
        cot.addWidget(nhan)
        dong = QtWidgets.QPushButton("Đã hiểu")
        dong.clicked.connect(lambda _=False: cu.hide())
        cot.addWidget(dong, 0, QtCore.Qt.AlignmentFlag.AlignRight)
        cu.setModal(False)
    cu.show()
    cu.raise_()
    return cu


def _bao_loi_phien(cua, view, tk, nut_moi):
    """Muse báo "Đã xảy ra lỗi" / "Chưa đăng nhập" → hiện dải đỏ chỉ rõ phải làm gì (12/12/2026)."""
    from PySide6 import QtCore, QtWidgets
    dai = QtWidgets.QWidget()
    dai.setStyleSheet("QWidget{background:#7f1d1d;color:#ffffff;font-size:14px;}"
                      "QPushButton{background:#ffffff;color:#7f1d1d;border:0;border-radius:6px;padding:10px 18px;font-weight:800;}")
    h = QtWidgets.QHBoxLayout(dai)
    h.setContentsMargins(14, 12, 14, 12)
    chu = QtWidgets.QLabel()
    chu.setWordWrap(True)
    nut = QtWidgets.QPushButton("Đăng nhập lại ngay")

    def dang_nhap_lai(_=False):
        bang = cua.findChild(QtWidgets.QDialog, "yts_huong_dan")
        if bang is not None:
            bang.hide()             # không che trang gõ mail
        nut_moi.click()
    nut.clicked.connect(dang_nhap_lai)
    h.addWidget(chu, 1)
    h.addWidget(nut)
    dai.hide()
    dem = {"n": 0, "da_mo": False}

    def xem(noi_dung):
        dem["n"] = dem["n"] + 1 if _la_trang_loi(noi_dung) else 0
        if dem["n"] < 2:            # phải thấy 2 lần liền, tránh trang đang nạp dở
            if dem["n"] == 0:
                dai.hide()
            return
        co, nuoc = _duong_di(tk.id)[1], _nuoc_proxy(tk.id)
        if dem["n"] % 12 == 2:      # hỏi Muse xem có phải do proxy; được nhận cái khác thì app tự chuyển
            _cham_lai(tk.id)
        bi_chan = _muse_tu_choi(tk.id)
        nut.setVisible(not bi_chan)
        if bi_chan:
            chu.setText("Muse TỪ CHỐI IP của proxy này. Tài khoản không hỏng, đăng nhập lại cũng không hết. "
                        "Vào Cài Đặt → Proxy, dán proxy Mỹ khác, dòng nào hiện “Muse nhận ✓” là dùng được.")
        elif not co:
            chu.setText("Tài khoản này CHƯA có proxy. Dán proxy Mỹ vào ô Proxy dưới tên tài khoản, "
                        "rồi bấm nút bên phải để đăng nhập.")
        elif nuoc and nuoc != "US":
            chu.setText("Proxy đang ở nước %s. Nên đổi sang proxy Mỹ (US), rồi bấm nút bên phải "
                        "để đăng nhập." % nuoc)
        else:
            chu.setText("Muse không nhận phiên đăng nhập cũ. Bấm nút bên phải rồi gõ mail và mã ngay trong cửa sổ này. "
                        "Bấm “Thử lại” không hết. Đăng nhập lại mà vẫn lỗi thì đổi proxy Mỹ khác.")
        if not dai.isVisible():
            _log("Trang Muse bao loi phien (%s), da hien huong dan." % (nuoc or "khong ro nuoc"))
        dai.show()
        if not dem["da_mo"] and dem["n"] >= 5:        # tự bật bảng hướng dẫn một lần cho mỗi lần mở cửa sổ
            dem["da_mo"] = True
            _bang_huong_dan(cua)

    gio = QtCore.QTimer(cua)
    gio.timeout.connect(lambda: view.page().toPlainText(_bao_ve(xem)))
    gio.start(2500)
    return dai


def _xoa_phien(view, url):
    from PySide6 import QtCore
    trang = view.page()
    hs = trang.profile()
    trang.runJavaScript("try{localStorage.clear();sessionStorage.clear();indexedDB.databases().then(function(a){"
                        "a.forEach(function(b){indexedDB.deleteDatabase(b.name);});});}catch(e){}")

    def xoa():
        hs.cookieStore().deleteAllCookies()
        hs.clearHttpCache()
        QtCore.QTimer.singleShot(1200, view, lambda: view.load(QtCore.QUrl(url)))
    QtCore.QTimer.singleShot(500, view, xoa)


def _bat_tat_dang_nhap(account_id):
    """Nút 🌐 của một tài khoản Muse: mở cửa sổ trình duyệt RIÊNG của tài khoản đó để đăng nhập lại / xem;
    bấm lần nữa (hoặc bấm X) thì tắt. Không đổi tài khoản đang dùng, dùng được cả khi đang tạo video."""
    from PySide6 import QtCore, QtWidgets
    from PySide6.QtWebEngineCore import QWebEnginePage
    from PySide6.QtWebEngineWidgets import QWebEngineView
    cu = _cua_so_dn.get(account_id)
    if cu is not None:
        try:
            if cu.isVisible():
                cu.close()
                return
        except RuntimeError:
            pass
        _cua_so_dn.pop(account_id, None)
    ql = _ql_muse()
    tk = ql.store.get(account_id) if ql else None
    if tk is None:
        return
    cua = QtWidgets.QWidget()
    cua.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, True)
    cua.setAttribute(QtCore.Qt.WidgetAttribute.WA_QuitOnClose, False)
    view = QWebEngineView(cua)
    view.setPage(QWebEnginePage(ql.profile_for(tk), view))
    cua.setWindowTitle("Muse — %s (bấm 🌐 lần nữa hoặc đóng cửa sổ để tắt)" % tk.name)
    cua.resize(1200, 900)
    url = getattr(sys.modules.get("providers.muse"), "MUSE_HOME_URL", None) or "https://www.muse.ai/"
    cot = QtWidgets.QVBoxLayout(cua)
    cot.setContentsMargins(0, 0, 0, 0)
    cot.setSpacing(0)
    thanh = _thanh_dang_nhap(view, tk, url)
    cot.addWidget(thanh)
    cot.addWidget(_bao_loi_phien(cua, view, tk, thanh.nut_moi))
    cot.addWidget(view, 1)
    view.load(QtCore.QUrl(url))

    def dong(_=None, ma=account_id):
        _cua_so_dn.pop(ma, None)
        try:
            tk2 = ql.store.get(ma)
            if tk2 is not None and getattr(tk2, "cookie_invalid", False):
                ql.reset_status(ma)  # vừa đăng nhập lại: quên lỗi cookie, lần chạy sau đọc lại hạn mức
            ql.accounts_changed.emit()
        except Exception as exc:
            _log("dong cua so dang nhap loi: %r" % (exc,))
        _log("Da tat cua so dang nhap Muse %s." % ma)
    cua.destroyed.connect(dong)
    _cua_so_dn[account_id] = cua
    cua.show()
    cua.raise_()
    cua.activateWindow()
    _log("Da mo cua so dang nhap Muse %s." % tk.name)


def _va_nut_dang_nhap():
    """Thay hành động nút 🌐 ở bảng tài khoản Muse (bản gốc: đổi tài khoản đang dùng + mở tab đăng nhập, bị chặn
    khi đang tạo video)."""
    hub = sys.modules.get("ui.pages.accounts_hub")
    if hub is None:
        return
    from PySide6 import QtWidgets
    for w in QtWidgets.QApplication.instance().topLevelWidgets():
        for panel in w.findChildren(hub._ServicePanel):
            spec = getattr(panel, "spec", None)
            if spec is None or getattr(spec, "key", "") != "muse" or getattr(spec, "_yts_va", False):
                continue
            spec.on_login = _bao_ve(_bat_tat_dang_nhap)
            spec._yts_va = True
            panel._signature = None  # vẽ lại bảng để nút dùng hành động mới
            panel.refresh()
            _log("Da thay nut dang nhap o bang tai khoan Muse.")


_thread.start_new_thread(_cho, ())
