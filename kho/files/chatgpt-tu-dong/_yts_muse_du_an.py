# -*- coding: utf-8 -*-
"""Nhiều PHIM (bảng) cùng tạo cảnh Muse một lúc, mỗi phim một nhóm tài khoản (13/12/2026).

Nằm trên _yts_muse_song_song: mỗi tài khoản Muse dùng được = một luồng riêng giữ cố định tài khoản đó. Mọi luồng
chung một hàng chờ của app, nhưng mỗi luồng chỉ NHÌN THẤY cảnh của phim được chia cho tài khoản của nó.

Chia tài khoản (chia()):
- Phim anh tự chọn tài khoản → dùng đúng các tài khoản đó.
- Phim để tự động → chia các tài khoản còn trống theo số cảnh còn phải tạo, phim nào cũng có ít nhất một.
- Nhiều phim hơn tài khoản → các phim dùng chung xoay vòng. Phim xong thì tài khoản sang phim khác.
Còn token là chạy, không chờ hạn mức tuần.

Cửa vào duy nhất từ bảng: POST /video/them-prompt với {"du_an": tên phim, ...}
  {"prompts": [...], "du_an": "...", "tai_khoan": [id, ...], "dich_vu": "muse"}  thêm cảnh (được cả khi đang chạy)
  {"lenh": "dung", "du_an": "..."}                  bỏ cảnh đang chờ của riêng phim đó (cảnh đang tạo vẫn về)
  {"lenh": "chon-tk", "du_an": "...", "tai_khoan": [...]}   đổi nhóm tài khoản giữa chừng
  {"lenh": "xem"}                                   phim nào đang giữ tài khoản nào
"""
import sys
import time

_viec = {}      # id(việc) -> (việc, phim)
_chon = {}      # phim -> [mã tài khoản anh chọn] ; không có = tự động
_quyen = {}     # mã tài khoản -> tập phim được làm
_dau = {"moc": None}


def phim_cua(job):
    v = _viec.get(id(job))
    return v[1] if v and v[0] is job else ""


# --------------------------------------------------------------------------- chia tài khoản (hàm thuần, thử được ngoài app)
def chia(tai_khoan, con_lai, chon, cu=None):
    """tai_khoan: [mã] dùng được · con_lai: {phim: số cảnh chờ} · chon: {phim: [mã]} · cu: cách chia đang có
    → {mã: {phim, ...}}"""
    cu = cu or {}
    ra = {}
    tu_dong = []
    for p in con_lai:
        rieng = [m for m in (chon.get(p) or []) if m in tai_khoan]
        if rieng:
            for m in rieng:
                ra.setdefault(m, set()).add(p)
        else:
            tu_dong.append(p)
    trong = [m for m in tai_khoan if m not in ra]
    if not tu_dong or not trong:
        return ra
    if len(trong) < len(tu_dong):
        for i, p in enumerate(tu_dong):
            ra.setdefault(trong[i % len(trong)], set()).add(p)
        return ra
    tong = sum(max(con_lai[p], 1) for p in tu_dong)
    du = len(trong) - len(tu_dong)
    phan = {p: 1 + int(du * max(con_lai[p], 1) / tong) for p in tu_dong}
    le = sorted(tu_dong, key=lambda p: -((du * max(con_lai[p], 1) / tong) % 1))
    for i in range(len(trong) - sum(phan.values())):
        phan[le[i % len(le)]] += 1
    # Giữ nguyên tài khoản đang làm phim nào thì làm tiếp phim đó, khỏi phải mở đoạn chat mới.
    for p in tu_dong:
        for m in list(trong):
            if phan[p] and p in cu.get(m, ()):
                ra[m] = {p}
                trong.remove(m)
                phan[p] -= 1
    for p in tu_dong:
        for _ in range(phan[p]):
            ra[trong.pop(0)] = {p}
    return ra


class HangRieng:
    """Cửa sổ nhìn vào hàng chờ chung: luồng của tài khoản `ma` chỉ thấy cảnh của phim nó được chia."""

    def __init__(self, goc, ma):
        self.goc, self.ma, self.ghim = goc, ma, None

    def _ds(self):
        q = _quyen.get(self.ma) or ()
        if self.ghim is not None:
            q = (self.ghim,) if self.ghim in q else ()
        return [j for j in self.goc if phim_cua(j) in q]

    def _bo(self, ds):
        bo = {id(j) for j in ds}
        self.goc[:] = [j for j in self.goc if id(j) not in bo]

    def __len__(self):
        return len(self._ds())

    def __iter__(self):
        return iter(self._ds())

    def __contains__(self, job):
        return any(j is job for j in self.goc)

    def __getitem__(self, i):
        return self._ds()[i]

    def __delitem__(self, i):
        self._bo(self._ds()[i] if isinstance(i, slice) else [self._ds()[i]])

    def __setitem__(self, i, ds):
        ds = list(ds)
        if i == slice(None, 0):          # trả cảnh về đầu hàng
            self.goc[:0] = ds
        elif i == slice(None, None):     # bỏ các cảnh đã có tệp
            giu = {id(j) for j in ds}
            self._bo([j for j in self._ds() if id(j) not in giu])
        else:
            raise TypeError("khong ho tro")

    def append(self, job):
        self.goc.append(job)

    def clear(self):
        self._bo(self._ds())


# --------------------------------------------------------------------------- gắn vào bộ điều phối của app
def _ss():
    import _yts_muse_song_song as ss
    return ss


def _dang_lam(dp):
    ss = _ss()
    return [j for r in ss._tat_ca(dp) for j in r._batch]


def _dung_duoc(dp):
    ss = _ss()
    ql = ss._ql_cua(dp)
    gio = time.time()
    return [a for a in ql.store.accounts if a.enabled and not getattr(a, "cookie_invalid", False)
            and not ss._cooling_goc(ql, a.id, gio) and (a.weekly_available(gio) or a.tokens_available())]


def tinh_lai(dp, ep=False):
    """Chia lại khi danh sách phim / tài khoản dùng được / lựa chọn của anh đổi."""
    con = {}
    for j in dp._queue:
        con[phim_cua(j)] = con.get(phim_cua(j), 0) + 1
    tk = [a.id for a in _dung_duoc(dp)]
    moc = (tuple(sorted(con)), tuple(tk), repr(sorted((p, v) for p, v in _chon.items() if p in con)))
    if ep or moc != _dau["moc"]:
        _dau["moc"] = moc
        moi = chia(tk, con, _chon, _quyen)
        _quyen.clear()
        _quyen.update(moi)
        _ss()._log("Chia Muse: " + "; ".join("%s = %d tai khoan / %d canh" % (
            p or "(khong ten)", sum(1 for s in moi.values() if p in s), n) for p, n in con.items()))
    song = {id(j) for j in dp._queue} | {id(j) for j in _dang_lam(dp)}
    if len(_viec) > 3000:
        for k in [k for k in _viec if k not in song]:
            _viec.pop(k, None)
    return tk


def phan_luong(dp, ep=False):
    """Dựng / đánh thức luồng cho mọi tài khoản đang có việc. Trả số luồng vừa bật."""
    ss = _ss()
    ql = ss._ql_cua(dp)
    if ql is None:
        return 0
    tinh_lai(dp, ep)
    if not hasattr(dp, "_yts_phu"):
        dp._yts_phu = []
    bat = 0
    for ma in list(_quyen):
        p = next((x for x in dp._yts_phu if x["cong"].ma == ma), None)
        if p is None:
            if not HangRieng(dp._queue, ma):
                continue
            p = ss._tao_luong_phu(dp, len(dp._yts_phu) + 1)
            p["cong"].ma = ma
            p["client"].set_profile(ql.profile_for(ql.store.get(ma)))
            p["runner"]._queue = HangRieng(dp._queue, ma)
            p["runner"].peer_active = lambda: True    # luồng hỏng chỉ tự rút lui, không xoá cảnh đang chờ
            dp._yts_phu.append(p)
        r = p["runner"]
        if r.running:
            continue
        r.retired = False
        r._queue.ghim = None
        r.set_batch_size(dp.muse.batch_size)
        if dp.muse.csv_path is not None and r.csv_path != dp.muse.csv_path:
            r.set_project(str(dp.muse.csv_path), start_log=False)
        if r._queue and r.resume():
            bat += 1
    return bat


def them_viec(dp, jobs, phim, allow_resubmit=False):
    """Thay ChatVideoDispatcher.enqueue: thêm vào hàng chung rồi chia lại."""
    co = {id(j) for j in dp._queue} | {id(j) for j in _dang_lam(dp)}
    dp._user_stopped = False
    them = 0
    for j in jobs:
        if id(j) in co:
            continue
        _viec[id(j)] = (j, phim)
        j.status, j.error, j.allow_resubmit = "pending", "", allow_resubmit
        dp._queue.append(j)
        dp.job_changed.emit(j)
        them += 1
    chay_tiep(dp, ep=True)
    return them


def chay_tiep(dp, ep=False):
    ss = _ss()
    if dp._user_stopped or not dp._queue:
        dp._sync_running()
        return
    d = sys.modules[ss._M_DIEU_PHOI]
    bat = phan_luong(dp, ep) if dp.mode != d.MODE_META else 0
    if dp.mode in (d.MODE_META, d.MODE_BOTH):
        dp.meta.retired = False if ep else dp.meta.retired
        bat += bool(dp.meta.resume())
    if not bat and not any(r.running for r in ss._tat_ca(dp)):
        ql = ss._ql_cua(dp)
        gio = time.time()
        cho = [a for a in ql.store.accounts if a.enabled and not getattr(a, "cookie_invalid", False)
               and ss._cooling_goc(ql, a.id, gio)] if dp.mode != d.MODE_META else []
        if cho:      # mọi tài khoản đang tạm nghỉ: giữ hàng chờ, một phút sau thử lại
            from PySide6 import QtCore
            if not getattr(dp, "_yts_hen", False):
                dp._yts_hen = True

                def lai():
                    dp._yts_hen = False
                    ss._bao_ve(chay_tiep)(dp, True)
                QtCore.QTimer.singleShot(60000, dp, lai)
        else:
            bo = list(dp._queue)
            dp._queue.clear()
            ss._log("Khong con tai khoan Muse dung duoc: bo %d canh dang cho." % len(bo))
            for j in bo:
                j.status = "pending"
                dp.job_changed.emit(j)
    dp._sync_running()


def va_runner():
    """Sửa lớp MuseRunner cho các luồng có hàng riêng: mỗi phim một đoạn chat; hỏng thì tài khoản nghỉ 5 phút."""
    ss = _ss()
    lop = sys.modules[ss._M_RUNNER].MuseRunner
    if getattr(lop, "_yts_du_an", False):
        return
    mo_goc, gui_goc, bo_goc = lop._open_chat_or_send, lop._submit, lop._give_up

    def _open_chat_or_send(self, *a, **k):
        h = self._queue
        if isinstance(h, HangRieng):
            h.ghim = None
            if len(h):
                p = phim_cua(h[0])
                if p != getattr(self, "_yts_phim", None):
                    self._chat_sent = -1      # đổi phim thì mở đoạn chat mới, khỏi lẫn nhân vật
                    self._yts_phim = p
                h.ghim = p
        return mo_goc(self, *a, **k)

    def _submit(self, jobs, *a, **k):
        if isinstance(self._queue, HangRieng):
            self._queue.ghim = None
        return gui_goc(self, jobs, *a, **k)

    def _give_up(self, message, *a, **k):
        if isinstance(self._queue, HangRieng):
            self._queue.ghim = None
            try:
                dp = _bo_dieu_phoi()
                ql = ss._ql_cua(dp)
                ma = self._queue.ma
                if not ss._cooling_goc(ql, ma, time.time()):
                    ql._cooldown[ma] = time.time() + 300
            except Exception as exc:
                ss._log("cho nghi loi: %r" % (exc,))
        return bo_goc(self, message, *a, **k)

    lop._open_chat_or_send, lop._submit, lop._give_up = _open_chat_or_send, _submit, _give_up
    lop._yts_du_an = True


def _bo_dieu_phoi():
    from PySide6 import QtWidgets
    d = sys.modules[_ss()._M_DIEU_PHOI]
    for w in QtWidgets.QApplication.instance().topLevelWidgets():
        dp = getattr(w, "chat_video", None)
        if isinstance(dp, d.ChatVideoDispatcher):
            return dp
    return None


# --------------------------------------------------------------------------- API
def _them_dong(studio, trang, prompts):
    """Thêm dòng vào CSV hàng chờ khi app ĐANG chạy, giữ nguyên các việc cũ (load_csv của app sẽ tạo lại hết)."""
    dong = [(j.asset_id, j.prompt) for j in trang.jobs]
    co = {a for a, _ in dong}
    so, moi = len(dong) + 1, []
    for p in prompts:
        while "P%03d" % so in co:
            so += 1
        ma = "P%03d" % so
        co.add(ma)
        moi.append(ma)
        dong.append((ma, p))
    studio._write_batch(dong)
    nap = sys.modules["ui.pages.studio_page"].load_veo3_jobs
    them = [j for j in nap(studio.batch_csv) if j.asset_id in set(moi)]
    trang.jobs.extend(them)
    for ham in ("_populate_table", "_rebuild_cards", "_sync_controls"):
        try:
            getattr(trang, ham)()
        except Exception as exc:
            _ss()._log("ve lai trang Muse loi %s: %r" % (ham, exc))
    studio.refresh()
    return them


def _xem(dp):
    ss = _ss()
    ten = {a.id: a.name for a in ss._ql_cua(dp).store.accounts}
    ra = {}
    for ma, ds in _quyen.items():
        for p in ds:
            ra.setdefault(p, []).append(ma)
    lam = {}
    for x in ss._phu(dp):
        for j in x["runner"]._batch:
            lam.setdefault(phim_cua(j), []).append(x["cong"].ma)
    cho = {}
    for j in dp._queue:
        cho[phim_cua(j)] = cho.get(phim_cua(j), 0) + 1
    return {"song_song": 1, "chia": ra, "dang_tao": lam, "dang_cho_phim": cho, "ten_tk": ten}


def va_api():
    ss = _ss()
    m = sys.modules["app.local_api"]
    lop = m.LocalApi
    if getattr(lop, "_yts_du_an", False):
        return

    def _do_video_add_prompts(self, body):
        dp = self.window.chat_video
        trang = self.window.muse_page
        studio = getattr(self.window, "studio_page", None)
        lenh = str(body.get("lenh") or "")
        phim = str(body.get("du_an") or "")
        tk = [str(x) for x in (body.get("tai_khoan") or [])]
        if lenh == "xem":
            return _xem(dp)
        if lenh == "chon-tk":
            _chon[phim] = tk
            chay_tiep(dp, ep=True)
            return _xem(dp)
        if lenh == "dung":
            bo = [j for j in dp._queue if phim_cua(j) == phim]
            xoa = {id(j) for j in bo}
            dp._queue[:] = [j for j in dp._queue if id(j) not in xoa]
            for j in bo:
                j.status = "pending"
                dp.job_changed.emit(j)
            chay_tiep(dp, ep=True)
            return dict(_xem(dp), da_bo=len(bo))
        prompts = body.get("prompts")
        if isinstance(prompts, str):
            prompts = [prompts]
        if not isinstance(prompts, list) or not all(isinstance(p, str) for p in prompts):
            raise m.ApiError("'prompts' phải là danh sách chuỗi.")
        prompts = [" ".join(p.split()) for p in prompts if p.strip()]
        if not prompts:
            raise m.ApiError("Chưa có prompt nào.")
        if len(prompts) > 500:
            raise m.ApiError("Tối đa 500 prompt mỗi lần gọi.")
        dich_vu = str(body.get("dich_vu") or "").strip().lower()
        mode = m._VIDEO_MODES.get(dich_vu) if dich_vu else None
        if dich_vu and mode is None:
            raise m.ApiError("'dich_vu' chỉ nhận 'muse', 'meta' hoặc 'ca-hai'.")
        ban = bool(dp.running or dp._queue)
        if mode is not None and mode != dp.mode:
            if ban:
                raise m.ApiError("Đang tạo video bằng AI khác; chờ xong rồi thêm.", 409)
            trang.mode_combo.setCurrentIndex(trang.mode_combo.findData(mode))
        cu = {id(j) for j in trang.jobs}
        if ban:
            if not studio._owns_current():
                raise m.ApiError("Đang tạo video từ một CSV khác; chờ xong rồi thêm.", 409)
            moi = _them_dong(studio, trang, prompts)
        else:
            studio.split_combo.setCurrentIndex(studio.split_combo.findData("line"))
            studio.prompt_edit.setPlainText("\n".join(prompts))
            if not studio._add_to_queue():
                raise m.ApiError(studio.status_note.text() or "Không thêm được prompt.")
            moi = trang.jobs[-len(prompts):]
        if body.get("chay", True) is not False:
            _chon[phim] = tk
            them_viec(dp, moi, phim)      # CHỈ các cảnh vừa thêm, không kéo theo cảnh cũ còn treo
        return dict(self._do_video_rows(), da_them=len(moi), da_bat_dau=bool(dp.running),
                    ma_moi=[j.asset_id for j in moi], **_xem(dp))

    lop._do_video_add_prompts = _do_video_add_prompts
    lop._yts_du_an = True
    ss._log("Da va API: nhieu phim cung luc.")
