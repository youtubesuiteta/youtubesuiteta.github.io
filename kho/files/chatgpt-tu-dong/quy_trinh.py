# -*- coding: utf-8 -*-
"""Máy chủ của trang "Quy trình video" (bảng nối ô) trong Youtube Suite AI — thêm 09/12/2026.

Chỉ nghe trên 127.0.0.1:8774, chỉ dùng thư viện chuẩn.
    - Ảnh: nhờ công cụ ChatGPT tự động (cổng 8773), gửi kèm được ảnh tham chiếu.
    - Video: đưa lệnh chữ vào hàng chờ Meta Muse của app (cổng 8772).
    - Ghép phim: ffmpeg.
Dữ liệu: data/quy_trinh/<bảng>/  (bang.json do trang ghi · ket_qua.json do máy chủ ghi · tep/ ảnh, clip)
"""
import base64
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

THU_MUC = Path(__file__).resolve().parent
APP_DIR = THU_MUC.parent
GOC = Path(os.environ.get("YTS_QT_DU_LIEU") or (APP_DIR / "data" / "quy_trinh"))
CONG = int(os.environ.get("YTS_QT_CONG") or 8774)
API_APP = "http://127.0.0.1:8772"
API_CHATGPT = "http://127.0.0.1:8773"
KHONG_CUA_SO = 0x08000000 if os.name == "nt" else 0
DUOI_ANH = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
DUOI_CLIP = {"video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov"}
DUOI_TIENG = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/mp4": ".m4a"}
KHUNG = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}

_khoa = threading.RLock()
_mo = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Loi(Exception):
    pass


# --------------------------------------------------------------------------- bảng + kết quả
def thu_muc_bang(ten: str) -> Path:
    if not re.fullmatch(r"[\w\- ]{1,60}", ten or "") or ten.strip() != ten:
        raise Loi("Tên bảng chỉ gồm chữ, số, dấu cách, gạch ngang (tối đa 60).")
    return GOC / ten


def doc_json(tep: Path, mac_dinh):
    for lan in range(6):
        try:
            return json.loads(tep.read_text(encoding="utf-8"))
        except PermissionError:   # Windows: tệp đang được ghi đè đúng lúc này, thử lại ngay
            time.sleep(0.05)
        except (OSError, ValueError):
            return mac_dinh
    return mac_dinh


def ghi_json(tep: Path, du_lieu) -> None:
    """Ghi qua tệp tạm rồi đổi tên. Trên Windows, đổi tên bị từ chối (WinError 5) nếu đúng lúc đó
    trang đang đọc tệp đích: thử lại vài lần thay vì báo lỗi oan cho ô (sửa 10/12/2026)."""
    tep.parent.mkdir(parents=True, exist_ok=True)
    tam = tep.with_name("%s.%d.tam" % (tep.stem, threading.get_ident()))
    tam.write_text(json.dumps(du_lieu, ensure_ascii=False, indent=1), encoding="utf-8")
    for lan in range(40):
        try:
            os.replace(tam, tep)
            return
        except PermissionError:
            if lan == 39:
                raise
            time.sleep(0.05)


def sua_luc(tep: Path) -> str:
    """Dấu phiên bản của bang.json: trang dùng để biết bảng vừa bị sửa từ nơi khác."""
    try:
        return str(tep.stat().st_mtime_ns)
    except OSError:
        return ""


def ds_bang() -> list:
    if not GOC.is_dir():
        return []
    co = [d for d in GOC.iterdir() if (d / "bang.json").is_file()]
    return [d.name for d in sorted(co, key=lambda d: -(d / "bang.json").stat().st_mtime)]  # bảng vừa dùng đứng đầu


def ket_qua(ten: str) -> dict:
    return doc_json(thu_muc_bang(ten) / "ket_qua.json", {})


def dat_ket_qua(ten: str, ma: str, **truong) -> None:
    with _khoa:
        tm = thu_muc_bang(ten)
        kq = ket_qua(ten)
        o = kq.get(ma) or {}
        o.update(truong)
        kq[ma] = o
        ghi_json(tm / "ket_qua.json", kq)
    if truong.get("tep") and Path(truong["tep"]).suffix.lower() in DUOI_PHIM:
        lam_san_ban_xem(tm / "tep" / truong["tep"])


# --------------------------------------------------------------------------- bản xem trước (ảnh bìa + WebM)
# Trang chỉ hiện ẢNH BÌA của clip; bấm phát mới tải video. Trước 10/12 mỗi clip là một khung video
# (thư viện + ô = 2 khung): quá ~75 khung là khung web chặn, và clip chưa có bản WebM thì trang chờ
# máy chủ chuyển mã từng cái, giữ hết 6 đường kết nối nên bấm gì cũng đứng.
DUOI_PHIM = (".mp4", ".mov", ".webm")
_khoa_tep = {}
_cho_lam = []
_co_viec = threading.Event()


def _ffmpeg_exe() -> str:
    f = APP_DIR / "bin" / "ffmpeg.exe"
    return str(f) if f.is_file() else "ffmpeg"


def _khoa_cua(dich: Path):
    with _khoa:
        return _khoa_tep.setdefault(str(dich), threading.Lock())


def anh_bia(tep: Path) -> Path:
    """Một khung hình JPG của clip (lưu ở tep/xem/), làm trong chưa tới một giây."""
    dich = tep.parent / "xem" / (tep.stem + ".jpg")
    with _khoa_cua(dich):
        if not dich.is_file():
            dich.parent.mkdir(exist_ok=True)
            tam = dich.with_name(dich.stem + ".tam.jpg")
            for giay in ("1", "0"):
                try:
                    May._ffmpeg([_ffmpeg_exe(), "-y", "-v", "error", "-ss", giay, "-i", str(tep), "-frames:v", "1",
                                 "-vf", "scale=480:-2", "-q:v", "5", str(tam)])
                except Loi:
                    if giay == "0":
                        raise
                if tam.is_file() and tam.stat().st_size:
                    break
            os.replace(tam, dich)
    return dich


def ban_xem(tep: Path) -> Path:
    """Khung web trong app không phát được MP4/H.264: làm bản xem WebM (một lần, lưu ở tep/xem/)."""
    dich = tep.parent / "xem" / (tep.stem + ".webm")
    with _khoa_cua(dich):
        if not dich.is_file():
            dich.parent.mkdir(exist_ok=True)
            tam = dich.with_name(dich.stem + ".tam.webm")
            May._ffmpeg([_ffmpeg_exe(), "-y", "-v", "error", "-i", str(tep),
                         "-vf", "scale='min(960,iw)':-2", "-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "4",
                         "-b:v", "1500k", "-c:a", "libopus", "-b:a", "128k", str(tam)])
            os.replace(tam, dich)
    return dich


def lam_san_ban_xem(tep: Path) -> None:
    """Xếp clip vào hàng làm sẵn ảnh bìa + WebM ở nền, để lúc anh bấm xem là có ngay."""
    with _khoa:
        if tep not in _cho_lam:
            _cho_lam.append(tep)
    _co_viec.set()


def _tho_ban_xem() -> None:
    try:
        for bang in ds_bang():
            for tep in sorted((GOC / bang / "tep").glob("*")):
                if tep.suffix.lower() in DUOI_PHIM:
                    lam_san_ban_xem(tep)
    except OSError:
        pass
    while True:
        _co_viec.wait()
        with _khoa:
            tep = _cho_lam.pop(0) if _cho_lam else None
            if tep is None:
                _co_viec.clear()
        if tep is None:
            continue
        try:
            if tep.is_file():
                anh_bia(tep)
                if tep.suffix.lower() != ".webm":
                    ban_xem(tep)
        except Exception:  # noqa: BLE001 — clip hỏng thì bỏ qua, không được làm chết thợ
            pass


CON_DO = ("xong", "lỗi", "đã dừng")


def don_trang_thai_treo() -> None:
    """Máy chủ vừa bật: ô nào còn ghi "chờ Muse", "đang vẽ"… là của lượt chạy đã mất, đánh dấu lại
    để trang không báo đang chờ mãi một việc không còn ai làm."""
    for ten in ds_bang():
        try:
            with _khoa:
                kq = ket_qua(ten)
                treo = [o for o in kq.values() if o.get("trang_thai") and o["trang_thai"] not in CON_DO]
                for o in treo:
                    o["trang_thai"] = "đã dừng"
                    o["loi"] = "Lượt chạy trước bị ngắt giữa chừng. Bấm Chạy tất cả để làm tiếp."
                if treo:
                    ghi_json(thu_muc_bang(ten) / "ket_qua.json", kq)
        except (Loi, OSError):
            pass


def tep_cua(ten: str, kq: dict, ma: str):
    ten_tep = (kq.get(ma) or {}).get("tep")
    if not ten_tep:
        return None
    tep = thu_muc_bang(ten) / "tep" / ten_tep
    return tep if tep.is_file() else None


def ten_tep_moi(ma: str, duoi: str) -> str:
    ma = re.sub(r"\W", "", ma)[:24] or "o"
    return "%s-%d%s" % (ma, int(time.time() * 1000), duoi)


def nhan_tep(ten: str, ma: str, du_lieu_url: str) -> None:
    """Ảnh / clip anh chọn từ máy (data URL)."""
    dau, _, b64 = du_lieu_url.partition(",")
    loai = dau.replace("data:", "").split(";")[0]
    duoi = DUOI_ANH.get(loai) or DUOI_CLIP.get(loai) or DUOI_TIENG.get(loai)
    if not duoi:
        raise Loi("Chỉ nhận ảnh PNG, JPG, WEBP hoặc clip MP4, WEBM, MOV.")
    ten_tep = ten_tep_moi(ma, duoi)
    dich = thu_muc_bang(ten) / "tep" / ten_tep
    dich.parent.mkdir(parents=True, exist_ok=True)
    dich.write_bytes(base64.b64decode(b64))
    dat_ket_qua(ten, ma, tep=ten_tep, trang_thai="xong", loi="")


# --------------------------------------------------------------------------- gọi app và công cụ ChatGPT
def goi(url: str, than=None, khoa_api: bool = False, cho: float = 150) -> dict:
    dau = {"Content-Type": "application/json"}
    if khoa_api:
        try:
            dau["X-API-Key"] = (APP_DIR / "data" / "api_key.txt").read_text(encoding="utf-8").strip()
        except OSError:
            pass
    du_lieu = None if than is None else json.dumps(than).encode("utf-8")
    yc = urllib.request.Request(url, data=du_lieu, headers=dau, method="GET" if than is None else "POST")
    try:
        with _mo.open(yc, timeout=cho) as tra:
            return json.loads(tra.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode("utf-8"))
        except ValueError:
            return {"ok": False, "loi": "HTTP %s" % exc.code}
    except (OSError, ValueError) as exc:
        return {"ok": False, "loi": str(exc), "khong_goi_duoc": True}


def bat_cong_cu_chatgpt() -> None:
    if goi(API_CHATGPT + "/song", {}, cho=5).get("ok"):
        return
    subprocess.Popen([sys.executable, str(THU_MUC / "chatgpt_tu_dong.py")], cwd=str(APP_DIR),
                     creationflags=KHONG_CUA_SO, close_fds=True)
    for _ in range(30):
        time.sleep(0.5)
        if goi(API_CHATGPT + "/song", {}, cho=5).get("ok"):
            return
    raise Loi("Không bật được công cụ ChatGPT (cổng 8773).")


def may_san_co() -> dict:
    """Số tài khoản dùng được của từng AI làm video mà app đang nối."""
    r = goi(API_APP + "/tai-khoan", khoa_api=True, cho=30)
    if not r.get("ok"):
        return {"ok": False, "loi": r.get("loi"), "gensuite": gensuite_tom()}
    so = {}
    for k in ("muse", "meta"):
        v = r.get(k)
        ds = v if isinstance(v, list) else next((x for x in (v or {}).values() if isinstance(x, list)), [])
        so[k] = sum(1 for a in ds if (a.get("trang_thai") or a.get("status")) not in ("all_out", "cookie_invalid"))
    return {"ok": True, "may": so, "gensuite": gensuite_tom()}


_gs_lam_moi = {"luc": 0.0}


def gensuite_tom() -> dict:
    """Tài khoản GenSuite đã đăng nhập + credit (đọc tệp, không đụng Chrome) và bảng giá lưu lần gần nhất.
    Bảng giá cũ quá 20 phút thì đọc lại ở luồng nền (chỉ khi Chrome riêng của tài khoản đang chạy)."""
    ds = [t for t in doc_json(APP_DIR / "data" / "chrome_tk.json", []) if isinstance(t, dict)
          and t.get("dich_vu") == "gensuite" and t.get("bat", True) and t.get("dang_nhap") == "HOẠT ĐỘNG"]
    mau = doc_json(APP_DIR / "data" / "gensuite_mau.json", {}) or {}
    co_so = [t["tin_dung"] for t in ds if isinstance(t.get("tin_dung"), (int, float))]
    if ds and time.time() - max(float(mau.get("luc") or 0), _gs_lam_moi["luc"]) > 20 * 60:
        _gs_lam_moi["luc"] = time.time()

        def _chay():
            try:
                import gensuite_tao
                gensuite_tao.lam_moi_mau()
            except Exception:  # noqa: BLE001
                pass
        threading.Thread(target=_chay, daemon=True).start()
    return {"tk": len(ds), "credit": sum(co_so) if co_so else None,
            "video": mau.get("video") or [], "anh": mau.get("anh") or []}


def chuan_chu(chu: str) -> str:
    return " ".join((chu or "").split())


# --------------------------------------------------------------------------- soạn lệnh từ các dây nối
def vao_cua(bang: dict, ma: str) -> list:
    o = {n["id"]: n for n in bang.get("o", [])}
    return [o[d["tu"]] for d in bang.get("day", []) if d.get("den") == ma and d.get("tu") in o]


def lenh_anh(bang: dict, nut: dict) -> str:
    phan = [n.get("chu", "") for n in vao_cua(bang, nut["id"]) if n["loai"] == "chu"] + [nut.get("chu", "")]
    chu = chuan_chu(" ".join(phan))
    if not chu:
        raise Loi("Ô này chưa có mô tả.")
    khung = nut.get("khung", "16:9")
    return "Create one image%s. %s" % (", aspect ratio " + khung if khung else "", chu)


def app_dinh_duoc_anh() -> bool:
    """App đang chạy đã nạp bản vá đính ảnh chưa (tệp ghi mã tiến trình còn sống)."""
    try:
        import ctypes
        pid = int((APP_DIR / "data" / "muse_anh_bat.txt").read_text())
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        ma = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(ma))
        ctypes.windll.kernel32.CloseHandle(h)
        return ma.value == 259
    except Exception:  # noqa: BLE001
        return False


def lenh_video(bang: dict, nut: dict, kem_thong_so: bool = True) -> str:
    """Muse trong app chỉ nhận chữ: mô tả của các ảnh nối vào được ghép thẳng vào lệnh để nhân vật đỡ đổi hình.
    kem_thong_so=False (GenSuite): tỉ lệ và số giây gửi bằng tham số riêng, không viết vào lệnh."""
    vao = vao_cua(bang, nut["id"])
    chinh = chuan_chu(nut.get("chu", ""))
    if not chinh:
        raise Loi("Ô video chưa có mô tả cảnh.")
    phan = [chuan_chu(n.get("chu", "")) for n in vao if n["loai"] == "chu"] + [chinh]
    goc = []
    for n in vao:
        if n["loai"] != "anh":
            continue
        # Ảnh con (1.1, 1.2) chỉ chứa câu lệnh chung: lấy mô tả ở ô gốc của cây tham chiếu.
        da = set()
        while n["id"] not in da:
            da.add(n["id"])
            cha = [x for x in vao_cua(bang, n["id"]) if x["loai"] == "anh"]
            if not cha:
                break
            n = cha[0]
        chu = chuan_chu(n.get("chu", ""))
        if chu and chu not in goc:
            goc.append(chu)
    mo_ta = ["Reference %d: %s" % (i, chu) for i, chu in enumerate(goc, 1)]
    if mo_ta:
        phan.append("Keep these exactly consistent. " + " | ".join(mo_ta))
    khung = nut.get("khung", "16:9")
    if kem_thong_so:
        if khung:
            phan.append("Aspect ratio %s." % khung)
        phan.append("About %s seconds." % nut.get("giay", 10))
    return chuan_chu(" ".join(p for p in phan if p))


# --------------------------------------------------------------------------- máy chạy (một luồng, theo hàng đợi)
class May:
    def __init__(self):
        self.hang = []          # (bảng, mã ô)
        self.dung = threading.Event()
        self.chay = False
        self.bao = ""

    def them(self, ten: str, cac_ma: list, lam_lai: bool) -> int:
        bang = doc_json(thu_muc_bang(ten) / "bang.json", {})
        o = {n["id"]: n for n in bang.get("o", [])}
        kq = ket_qua(ten)
        them = []
        for ma in cac_ma:
            n = o.get(ma)
            if not n or n["loai"] not in ("anh", "video", "giong", "ghep") or (ten, ma) in self.hang:
                continue
            if not lam_lai:
                # Chạy tất cả: bỏ ô đã có kết quả và ô còn trống mô tả.
                if n["loai"] != "ghep" and (tep_cua(ten, kq, ma) or not chuan_chu(n.get("chu", ""))):
                    continue
            them.append(ma)
        # Chạy tất cả: bỏ ô con mà ảnh gốc chưa có và cũng không nằm trong lượt này.
        while not lam_lai:
            thieu = [ma for ma in them if o[ma]["loai"] == "anh" and any(
                x["loai"] == "anh" and x["id"] not in them and not tep_cua(ten, kq, x["id"]) for x in vao_cua(bang, ma))]
            if not thieu:
                break
            them = [ma for ma in them if ma not in thieu]
        # Ảnh trước (ảnh nối vào ảnh thì ảnh nguồn trước), rồi video, cuối cùng ghép.
        def bac(ma, da=()):
            n = o[ma]
            truoc = [x["id"] for x in vao_cua(bang, ma) if x["id"] in them and x["id"] not in da]
            return 1 + max([bac(x, da + (ma,)) for x in truoc], default=0) + {"anh": 0, "giong": 50, "video": 100, "ghep": 200}[n["loai"]]
        them.sort(key=bac)
        with _khoa:
            for ma in them:
                self.hang.append((ten, ma))
                dat_ket_qua(ten, ma, trang_thai="chờ lượt", loi="")
            if them and not self.chay:
                self.chay = True
                self.dung.clear()
                threading.Thread(target=self._vong, daemon=True).start()
        return len(them)

    def dung_lai(self) -> None:
        self.dung.set()
        with _khoa:
            for ten, ma in self.hang:
                dat_ket_qua(ten, ma, trang_thai="đã dừng", loi="")
            self.hang.clear()

    def _lay(self):
        with _khoa:
            if not self.hang or self.dung.is_set():
                self.chay = False
                return None
            ten, ma = self.hang[0]
            bang = doc_json(thu_muc_bang(ten) / "bang.json", {})
            o = {n["id"]: n for n in bang.get("o", [])}
            loai = o[ma]["loai"] if ma in o else None
            if loai == "video":
                # Gom mọi ô video liền nhau của bảng này vào một lượt để Muse chạy song song nhiều tài khoản.
                nhom = []
                may = _may_cua(bang, o[ma])
                while (self.hang and self.hang[0][0] == ten and o.get(self.hang[0][1], {}).get("loai") == "video"
                       and _may_cua(bang, o[self.hang[0][1]]) == may):
                    nhom.append(o[self.hang.pop(0)[1]])
                return ten, bang, "video", nhom
            self.hang.pop(0)
            return ten, bang, loai, [o[ma]] if ma in o else []

    def _vong(self) -> None:
        try:
            self._vong_that()   # về bình thường thì _lay đã tự hạ cờ đang chạy
        except BaseException:
            with _khoa:         # luồng chết giữa chừng: hạ cờ, còn việc thì bật luồng mới
                self.bao = ""
                self.chay = bool(self.hang) and not self.dung.is_set()
                if self.chay:
                    threading.Thread(target=self._vong, daemon=True).start()
            raise

    def _vong_that(self) -> None:
        while True:
            try:
                viec = self._lay()
            except Exception:  # noqa: BLE001 — bảng hỏng / ô đã xoá: bỏ việc đầu hàng, làm tiếp
                with _khoa:
                    if self.hang:
                        self.hang.pop(0)
                continue
            if viec is None:
                self.bao = ""
                return
            ten, bang, loai, nhom = viec
            try:
                if loai == "anh":
                    self._anh(ten, bang, nhom[0])
                elif loai == "video":
                    self._video(ten, bang, nhom)
                elif loai == "giong":
                    self._giong(ten, bang, nhom[0])
                elif loai == "ghep":
                    self._ghep(ten, bang, nhom[0])
            except Exception as exc:  # noqa: BLE001 — một ô lỗi không được làm đứng cả hàng
                try:
                    kq = ket_qua(ten)
                    for n in nhom:
                        if (kq.get(n["id"]) or {}).get("trang_thai") != "xong":
                            dat_ket_qua(ten, n["id"], trang_thai="lỗi", loi=str(exc))
                except Exception:  # noqa: BLE001
                    pass

    def _kiem_dung(self):
        if self.dung.is_set():
            raise Loi("Đã dừng.")

    def _anh(self, ten, bang, nut):
        ma = nut["id"]
        kiem_mo_hinh(bang, nut)
        if _mo_hinh(bang, nut).startswith("gs:"):  # ảnh do GenSuite vẽ (11/12/2026)
            return self._gensuite(ten, bang, [nut], la_anh=True)
        if _mo_hinh(bang, nut) == "muse":  # ảnh do Muse vẽ: đi qua hàng chờ Muse của app như ô video (10/12/2026)
            return self._video(ten, bang, [nut], la_anh=True)
        lenh = lenh_anh(bang, nut)
        kq = ket_qua(ten)
        tham_chieu = []
        for n in vao_cua(bang, ma):
            if n["loai"] == "anh":
                tep = tep_cua(ten, kq, n["id"])
                if not tep:
                    raise Loi("Ảnh nguồn '%s' chưa có." % n.get("ten", ""))
                tham_chieu.append(str(tep))
        dat_ket_qua(ten, ma, trang_thai="đang vẽ (ChatGPT)", loi="")
        bat_cong_cu_chatgpt()
        tra = goi(API_CHATGPT + "/chay", {"prompts": [lenh], "tep": tham_chieu, "che_do": "anh"})
        if not tra.get("ok"):
            raise Loi(tra.get("loi") or "ChatGPT không nhận lệnh.")
        thu_muc_tra = tra.get("thu_muc")
        while True:
            time.sleep(3)
            if self.dung.is_set():
                goi(API_CHATGPT + "/dung", {})
                self._kiem_dung()
            tt = goi(API_CHATGPT + "/trang-thai", cho=30)
            if not tt.get("ok"):
                raise Loi("Mất liên lạc với công cụ ChatGPT.")
            if tt.get("thu_muc") != thu_muc_tra:
                raise Loi("Công cụ ChatGPT đã chuyển sang lượt khác.")
            if not tt.get("dang_chay"):
                break
        v = (tt.get("viec") or [{}])[0]
        anh = [a for a in v.get("anh") or [] if os.path.isfile(a)]
        if not anh:
            raise Loi(v.get("loi") or tt.get("loi") or "ChatGPT không trả ảnh.")
        ten_tep = ten_tep_moi(ma, Path(anh[0]).suffix)
        (thu_muc_bang(ten) / "tep").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(anh[0], thu_muc_bang(ten) / "tep" / ten_tep)
        dat_ket_qua(ten, ma, tep=ten_tep, trang_thai="xong", loi="")

    def _giong(self, ten, bang, nut):
        ma = nut["id"]
        phan = [n.get("chu", "") for n in vao_cua(bang, ma) if n["loai"] == "chu"] + [nut.get("chu", "")]
        loi = "\n\n".join(p.strip() for p in phan if p.strip())
        if not loi:
            raise Loi("Ô giọng đọc chưa có lời.")
        dat_ket_qua(ten, ma, trang_thai="AI84 đang đọc", loi="")
        ten_tep = ten_tep_moi(ma, ".mp3")
        (thu_muc_bang(ten) / "tep").mkdir(parents=True, exist_ok=True)
        import ai84_doc  # chỉ nạp khi cần (dùng thư viện điều khiển Chrome)
        ai84_doc.doc(loi, nut.get("giong") or ai84_doc.GIONG_MAC_DINH, thu_muc_bang(ten) / "tep" / ten_tep)
        dat_ket_qua(ten, ma, tep=ten_tep, trang_thai="xong", loi="")

    def _anh_tham_chieu(self, ten, bang, nut, kq):
        """Ảnh của các ô Hình ảnh nối vào ô video, thu nhỏ (cạnh dài 1024) để đính vào tin Muse."""
        ra = []
        ffmpeg = APP_DIR / "bin" / "ffmpeg.exe"
        ffmpeg = str(ffmpeg) if ffmpeg.is_file() else "ffmpeg"
        thu_muc = APP_DIR / "data" / "anh_dinh_kem"
        thu_muc.mkdir(parents=True, exist_ok=True)
        for n in vao_cua(bang, nut["id"]):
            tep = tep_cua(ten, kq, n["id"]) if n["loai"] == "anh" else None
            if not tep:
                continue
            dich = thu_muc / (Path(tep).stem + ".jpg")
            if not dich.is_file():
                self._ffmpeg([ffmpeg, "-y", "-v", "error", "-i", str(tep), "-vf",
                              "scale='min(1024,iw)':'min(1024,ih)':force_original_aspect_ratio=decrease",
                              "-frames:v", "1", "-q:v", "4", str(dich)])
            ra.append(str(dich))
        return ra[:6]

    def _gensuite(self, ten, bang, nhom, la_anh=False):
        """Tạo clip / ảnh bằng GenSuite (gensuite.site) qua Chrome riêng của tài khoản GenSuite — 11/12/2026.
        Mỗi ô một việc; gửi dần theo số chỗ GenSuite cho phép, xong việc nào tải về việc đó. Mỗi việc TRỪ CREDIT."""
        cho = []   # [ô, lệnh, ảnh tham chiếu (đường dẫn)]
        for n in nhom:
            try:
                if la_anh:
                    lenh = chuan_chu(" ".join([x.get("chu", "") for x in vao_cua(bang, n["id"]) if x["loai"] == "chu"]
                                              + [n.get("chu", "")]))
                    if not lenh:
                        raise Loi("Ô này chưa có mô tả.")
                    kq = ket_qua(ten)
                    for x in vao_cua(bang, n["id"]):
                        if x["loai"] == "anh" and not tep_cua(ten, kq, x["id"]):
                            raise Loi("Ảnh nguồn '%s' chưa có." % x.get("ten", ""))
                else:
                    lenh = lenh_video(bang, n, kem_thong_so=False)
                cho.append([n, lenh, self._anh_tham_chieu(ten, bang, n, ket_qua(ten))])
                dat_ket_qua(ten, n["id"], trang_thai="chờ GenSuite", loi="")
            except Loi as exc:
                dat_ket_qua(ten, n["id"], trang_thai="lỗi", loi=str(exc))
        if not cho:
            return
        self.bao = "Đang mở GenSuite…"
        try:
            import gensuite_tao as gs  # chỉ nạp khi cần (dùng thư viện điều khiển Chrome)
            phien = gs.Phien()
        except Exception as exc:  # noqa: BLE001
            self.bao = ""
            raise Loi(str(exc))
        self.bao = ""
        dang = {}   # mã việc GenSuite -> [ô, số lần hỏi hỏng liên tiếp, lúc gửi]
        net_gs = {"": "", "1.5K": "1K", "2K": "2K", "3K": "4K"}
        toi_da = 2 if la_anh else max(1, phien.cho_toi_da)
        (thu_muc_bang(ten) / "tep").mkdir(parents=True, exist_ok=True)
        try:
            while cho or dang:
                self._kiem_dung()
                while cho and len(dang) < toi_da:
                    n, lenh, anh = cho.pop(0)
                    mau = _mo_hinh(bang, n)[3:]
                    try:
                        kem = [gs.anh_thanh_url(a) for a in anh]
                        if la_anh:
                            ma_viec = phien.tao_anh(lenh, mau, n.get("khung") or "16:9", net_gs.get(n.get("net") or "", ""), kem)
                        else:
                            ma_viec = phien.tao_video(lenh, mau, n.get("khung") or "16:9", int(n.get("giay") or 10), kem)
                        dang[ma_viec] = [n, 0, time.time()]
                        dat_ket_qua(ten, n["id"], trang_thai="GenSuite đang vẽ" if la_anh else "GenSuite đang tạo", loi="")
                    except Exception as exc:  # noqa: BLE001 — ô này hỏng thì báo ở ô, làm tiếp ô khác
                        dat_ket_qua(ten, n["id"], trang_thai="lỗi", loi=str(exc))
                if not dang:
                    continue
                time.sleep(4 if la_anh else 8)
                for ma_viec in list(dang):
                    n, hong, luc = dang[ma_viec]
                    try:
                        tt = phien.viec_anh(ma_viec) if la_anh else phien.viec_video(ma_viec)
                        dang[ma_viec][1] = 0
                    except Exception as exc:  # noqa: BLE001 — mạng chập chờn: hỏi lại, quá 15 lần liền mới bỏ
                        dang[ma_viec][1] = hong + 1
                        if hong + 1 >= 15:
                            dang.pop(ma_viec)
                            dat_ket_qua(ten, n["id"], trang_thai="lỗi", loi="Mất liên lạc với GenSuite: %s" % exc)
                        continue
                    if tt["hong"]:
                        dang.pop(ma_viec)
                        dat_ket_qua(ten, n["id"], trang_thai="lỗi", loi=tt["loi"])
                    elif tt["xong"]:
                        dang.pop(ma_viec)
                        try:
                            dat_ket_qua(ten, n["id"], trang_thai=tt["nhan"], loi="")
                            du_lieu, duoi = phien.tai_anh(tt) if la_anh else phien.tai_video(ma_viec, tt)
                            ten_tep = ten_tep_moi(n["id"], duoi)
                            (thu_muc_bang(ten) / "tep" / ten_tep).write_bytes(du_lieu)
                            dat_ket_qua(ten, n["id"], tep=ten_tep, trang_thai="xong", loi="")
                        except Exception as exc:  # noqa: BLE001
                            dat_ket_qua(ten, n["id"], trang_thai="lỗi",
                                        loi="GenSuite làm xong nhưng chưa tải về được (%s). Kết quả còn trong dự án "
                                            "“Youtube Suite” trên GenSuite." % exc)
                    elif time.time() - luc > 45 * 60:
                        dang.pop(ma_viec)
                        dat_ket_qua(ten, n["id"], trang_thai="lỗi", loi="GenSuite chạy quá 45 phút chưa xong. Xem dự án "
                                                                      "“Youtube Suite” trên GenSuite.")
                    else:
                        dat_ket_qua(ten, n["id"], trang_thai=tt["nhan"], loi="")
        except Loi:
            # Bấm Dừng: việc đã gửi vẫn chạy (và đã trừ credit) bên GenSuite, kết quả nằm trong dự án "Youtube Suite".
            for ma_viec, (n, _h, _l) in dang.items():
                dat_ket_qua(ten, n["id"], trang_thai="đã dừng",
                            loi="Đã dừng chờ. Việc đã gửi vẫn chạy bên GenSuite, xem dự án “Youtube Suite” ở đó.")
            for n, _lenh, _anh in cho:
                dat_ket_qua(ten, n["id"], trang_thai="đã dừng", loi="")
            return   # không ném tiếp: vòng ngoài sẽ ghi đè thành "lỗi"
        finally:
            # Cho mục Tài khoản GenSuite đọc lại số credit còn lại.
            threading.Thread(target=lambda: goi(API_CHATGPT + "/tai-khoan/kiem", {"id": phien.tk["id"]}, cho=120),
                             daemon=True).start()

    def _video(self, ten, bang, nhom, la_anh=False):
        if nhom and _mo_hinh(bang, nhom[0]).startswith("gs:"):
            return self._gensuite(ten, bang, nhom, la_anh)
        cho = {}  # lệnh (đã chuẩn khoảng trắng) -> [mã ô]
        dinh = app_dinh_duoc_anh()
        danh_sach_anh = []
        for n in nhom:
            try:
                kiem_mo_hinh(bang, n)
                lenh = lenh_anh(bang, n) if la_anh else lenh_video(bang, n)
                anh = self._anh_tham_chieu(ten, bang, n, ket_qua(ten)) if dinh and _may_cua(bang, n) == "muse" else []
                if anh and len(chuan_chu(n.get("chu", ""))) >= 30:
                    lenh = chuan_chu(lenh + " The attached images are reference sheets for the animals and places above: "
                                     "copy their look exactly, but never show the sheet layout itself.")
                    danh_sach_anh.append({"chua": chuan_chu(n.get("chu", "")), "anh": anh})
                cho.setdefault(lenh, []).append(n["id"])
                dat_ket_qua(ten, n["id"], trang_thai="chờ Muse", loi="")
            except Loi as exc:
                dat_ket_qua(ten, n["id"], trang_thai="lỗi", loi=str(exc))
        if not cho:
            return
        ghi_json(APP_DIR / "data" / "anh_dinh_kem.json", danh_sach_anh)
        # App đang tạo việc khác thì đợi tới lượt, không chen ngang.
        while True:
            self._kiem_dung()
            may = _may_cua(bang, nhom[0])
            dang_chon = ((goi(API_APP + "/trang-thai", khoa_api=True, cho=30).get("video") or {}).get("dich_vu"))
            cung_may = dang_chon == may
            tra = goi(API_APP + "/video/them-prompt", {"prompts": list(cho), "chay": cung_may}, khoa_api=True)
            if tra.get("ok") and not cung_may:
                bat = goi(API_APP + "/video/tao", {"dich_vu": may}, khoa_api=True)
                if not bat.get("ok"):
                    raise Loi(bat.get("loi") or "App không chạy được AI này.")
            if tra.get("ok"):
                break
            if "Đang tạo video" not in str(tra.get("loi")):
                raise Loi(tra.get("loi") or "App không nhận lệnh video. Youtube Suite đã mở chưa?")
            self.bao = "Muse đang bận việc khác, chờ tới lượt…"
            time.sleep(15)
        self.bao = ""
        # Nhớ mã việc của app cho từng lệnh (lấy dòng MỚI NHẤT trùng lệnh).
        viec_cua = {}
        for v in tra.get("viec") or []:
            lenh = chuan_chu(v.get("prompt", ""))
            if lenh in cho:
                viec_cua[lenh] = v.get("asset_id")
        yen = 0
        while cho:
            time.sleep(5)
            if self.dung.is_set():
                goi(API_APP + "/video/dung", {}, khoa_api=True)
                self._kiem_dung()
            tt = goi(API_APP + "/video/hang", khoa_api=True, cho=30)
            if not tt.get("ok"):
                raise Loi(tt.get("loi") or "Mất liên lạc với Youtube Suite.")
            dong = {}
            for v in tt.get("viec") or []:
                lenh = chuan_chu(v.get("prompt", ""))
                if lenh in cho and viec_cua.get(lenh) in (None, v.get("asset_id")):
                    dong[lenh] = v
            dang_lam = False
            for lenh, v in dong.items():
                trang_thai, duong = v.get("trang_thai"), v.get("path")
                if trang_thai == "done" and duong and os.path.isfile(duong):
                    if la_anh and Path(duong).suffix.lower() in (".mp4", ".webm", ".mov"):
                        for ma in cho.pop(lenh):
                            dat_ket_qua(ten, ma, trang_thai="lỗi", loi="Muse trả về video chứ không phải ảnh. Đổi sang ChatGPT.")
                        continue
                    for ma in cho.pop(lenh):
                        ten_tep = ten_tep_moi(ma, Path(duong).suffix or ".mp4")
                        (thu_muc_bang(ten) / "tep").mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(duong, thu_muc_bang(ten) / "tep" / ten_tep)
                        dat_ket_qua(ten, ma, tep=ten_tep, trang_thai="xong", loi="")
                    continue
                if trang_thai == "error":
                    for ma in cho.pop(lenh):
                        dat_ket_qua(ten, ma, trang_thai="lỗi", loi=v.get("loi") or "Muse báo lỗi.")
                    continue
                dang_lam = dang_lam or trang_thai in ("generating", "downloading")
                nhan = {"generating": "Muse đang tạo", "downloading": "đang tải clip"}.get(trang_thai, "chờ Muse")
                for ma in cho[lenh]:
                    dat_ket_qua(ten, ma, trang_thai=nhan, loi="")
            # App đã ngừng chạy mà còn việc treo (hết tài khoản, anh bấm dừng trong app…): báo lỗi, đừng chờ mãi.
            tom = goi(API_APP + "/trang-thai", khoa_api=True, cho=30)
            chay = _app_dang_tao(tom)
            yen = 0 if (chay or dang_lam) else yen + 1
            if yen >= 6:
                for lenh in list(cho):
                    for ma in cho.pop(lenh):
                        dat_ket_qua(ten, ma, trang_thai="lỗi", loi="App đã ngừng tạo video. Xem trang Meta Muse.")

    def _ghep(self, ten, bang, nut):
        ma = nut["id"]
        ffmpeg = shutil.which("ffmpeg")
        ffprobe = shutil.which("ffprobe")
        if not ffmpeg or not ffprobe:
            raise Loi("Máy chưa có ffmpeg nên chưa ghép được.")
        vao = [n for n in vao_cua(bang, ma) if n["loai"] in ("video", "ghep")]
        thu_tu = nut.get("thu_tu") or []
        vao.sort(key=lambda n: thu_tu.index(n["id"]) if n["id"] in thu_tu else len(thu_tu))
        kq = ket_qua(ten)
        clip = [t for t in (tep_cua(ten, kq, n["id"]) for n in vao) if t]
        if not clip:
            raise Loi("Chưa có clip nào nối vào ô ghép.")
        thieu = len(vao) - len(clip)
        rong, cao = KHUNG.get(nut.get("khung", "16:9"), KHUNG["16:9"])
        dat_ket_qua(ten, ma, trang_thai="đang ghép %d clip" % len(clip), loi="")
        tam = thu_muc_bang(ten) / "tam"
        shutil.rmtree(tam, ignore_errors=True)
        tam.mkdir(parents=True)
        dong = []
        for i, tep in enumerate(clip):
            self._kiem_dung()
            co_tieng = bool(subprocess.run(
                [ffprobe, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(tep)],
                capture_output=True, creationflags=KHONG_CUA_SO).stdout.strip())
            lenh = [ffmpeg, "-y", "-v", "error", "-i", str(tep)]
            if not co_tieng:
                lenh += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest"]
            ra = tam / ("%03d.mp4" % i)
            lenh += ["-map", "0:v:0", "-map", "0:a:0" if co_tieng else "1:a:0",
                     "-vf", "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,fps=30,format=yuv420p"
                     % (rong, cao, rong, cao),
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                     "-c:a", "aac", "-ar", "48000", "-ac", "2", str(ra)]
            self._ffmpeg(lenh)
            dong.append("file '%s'" % ra.name)
        (tam / "ds.txt").write_text("\n".join(dong), encoding="utf-8")
        ten_tep = ten_tep_moi(ma, ".mp4")
        self._ffmpeg([ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(tam / "ds.txt"),
                      "-c", "copy", "-movflags", "+faststart", str(thu_muc_bang(ten) / "tep" / ten_tep)])
        giong = [t for t in (tep_cua(ten, kq, n["id"]) for n in vao_cua(bang, ma) if n["loai"] == "giong") if t]
        if giong:
            phim = thu_muc_bang(ten) / "tep" / ten_tep
            tron = tam / "tron.mp4"
            self._ffmpeg([ffmpeg, "-y", "-v", "error", "-i", str(phim), "-i", str(giong[0]), "-filter_complex",
                          "[0:a]volume=0.25[n];[1:a]adelay=600:all=1,apad[g];[n][g]amix=inputs=2:duration=first:normalize=0,"
                          "loudnorm=I=-14:TP=-1.5[a]", "-map", "0:v", "-map", "[a]", "-c:v", "copy",
                          "-c:a", "aac", "-ar", "48000", str(tron)])
            os.replace(tron, phim)
        shutil.rmtree(tam, ignore_errors=True)
        dat_ket_qua(ten, ma, tep=ten_tep, trang_thai="xong",
                    loi="Thiếu %d clip chưa tạo xong." % thieu if thieu else "")

    @staticmethod
    def _ffmpeg(lenh):
        kq = subprocess.run(lenh, capture_output=True, creationflags=KHONG_CUA_SO)
        if kq.returncode:
            raise Loi("ffmpeg lỗi: " + kq.stderr.decode("utf-8", "replace")[-300:])


def _mo_hinh(bang: dict, nut: dict) -> str:
    return nut.get("may") or (bang.get("mh") or {}).get(nut.get("loai")) or ""


def kiem_mo_hinh(bang: dict, nut: dict) -> None:
    may = _mo_hinh(bang, nut)
    if may.startswith("dm:"):
        raise Loi("%s chạy trên Dreamina, app chưa nối Dreamina. Chọn %s để tạo."
                  % (may[3:], "Muse" if nut.get("loai") == "video" else "ChatGPT"))


def _may_cua(bang: dict, nut: dict) -> str:
    may = _mo_hinh(bang, nut)
    return may if may in ("muse", "meta", "ca-hai") or may.startswith("gs:") else "muse"


def _app_dang_tao(trang_thai: dict) -> bool:
    """Tìm cờ đang chạy của khối video trong /trang-thai (không phụ thuộc tên khoá cụ thể)."""
    if not trang_thai.get("ok"):
        return True  # không hỏi được thì cứ chờ
    for khoa in ("video", "tao_video"):
        khoi = trang_thai.get(khoa)
        if isinstance(khoi, dict):
            for k in ("dang_chay", "dang_tao", "running"):
                if k in khoi:
                    return bool(khoi[k])
    return True


MAY = May()


# --------------------------------------------------------------------------- chép, bỏ kết quả, đổi tên, xoá bảng
def chep_ket_qua(ten: str, cap: list) -> None:
    """Nhân đôi ô thì mang theo ảnh / clip đã có (dùng chung tệp)."""
    with _khoa:
        kq = ket_qua(ten)
        for cu, moi in cap:
            o = kq.get(cu)
            if o and o.get("tep"):
                kq[moi] = {"tep": o["tep"], "trang_thai": "xong", "loi": ""}
        ghi_json(thu_muc_bang(ten) / "ket_qua.json", kq)


def bo_ket_qua(ten: str, cac_ma: list) -> None:
    with _khoa:
        kq = ket_qua(ten)
        for ma in cac_ma:
            kq.pop(ma, None)
        ghi_json(thu_muc_bang(ten) / "ket_qua.json", kq)


def _dang_dung_bang(ten: str) -> None:
    if MAY.chay:
        raise Loi("Đang chạy, bấm Dừng hoặc chờ xong rồi đổi / xoá bảng.")
    if not (thu_muc_bang(ten) / "bang.json").is_file():
        raise Loi("Không thấy bảng này.")


def doi_ten(ten: str, moi: str) -> None:
    with _khoa:
        _dang_dung_bang(ten)
        dich = thu_muc_bang(moi)
        if dich.exists():
            raise Loi("Đã có bảng tên này.")
        os.rename(thu_muc_bang(ten), dich)


def xoa_bang(ten: str) -> None:
    """Không xoá hẳn: chuyển sang data/quy_trinh_da_xoa."""
    with _khoa:
        _dang_dung_bang(ten)
        thung = GOC.parent / (GOC.name + "_da_xoa")
        thung.mkdir(parents=True, exist_ok=True)
        os.rename(thu_muc_bang(ten), thung / ("%s %d" % (ten, int(time.time()))))


# --------------------------------------------------------------------------- web
class XuLy(BaseHTTPRequestHandler):
    def log_message(self, *_a):
        pass

    def _hop_le(self) -> bool:
        may = (self.headers.get("Host") or "").split(":")[0]
        if may not in ("127.0.0.1", "localhost"):
            return False
        nguon = self.headers.get("Origin")
        return nguon is None or nguon in ("http://127.0.0.1:%d" % CONG, "http://localhost:%d" % CONG)

    def _gui(self, ma, than, loai, them=None):
        self.send_response(ma)
        self.send_header("Content-Type", loai)
        self.send_header("Content-Length", str(len(than)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (them or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(than)

    def _json(self, du_lieu, ma=200):
        self._gui(ma, json.dumps(du_lieu, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _tep(self, tep: Path):
        loai = mimetypes.guess_type(tep.name)[0] or "application/octet-stream"
        co = tep.stat().st_size
        dau, cuoi = 0, co - 1
        khoang = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if khoang and (khoang[1] or khoang[2]):
            if khoang[1]:
                dau = int(khoang[1])
                cuoi = min(int(khoang[2] or cuoi), cuoi)
            else:
                dau = max(co - int(khoang[2]), 0)
        with tep.open("rb") as f:
            f.seek(dau)
            than = f.read(max(cuoi - dau + 1, 0))
        them = {"Accept-Ranges": "bytes"}
        if khoang:
            them["Content-Range"] = "bytes %d-%d/%d" % (dau, cuoi, co)
        self._gui(206 if khoang else 200, than, loai, them)

    def do_GET(self):
        if not self._hop_le():
            return self._json({"ok": False}, 403)
        duong = unquote(self.path.split("?")[0])
        try:
            if duong == "/":
                return self._gui(200, (THU_MUC / "quy_trinh.html").read_bytes(), "text/html; charset=utf-8")
            if duong == "/may":
                return self._json(may_san_co())
            if duong == "/ds":
                return self._json({"ok": True, "bang": ds_bang()})
            if duong.startswith("/bang/"):
                ten = duong[len("/bang/"):]
                tep = thu_muc_bang(ten) / "bang.json"
                with _khoa:
                    return self._json({"ok": True, "bang": doc_json(tep, None), "sua": sua_luc(tep)})
            if duong.startswith("/ket-qua/"):
                ten = duong[len("/ket-qua/"):]
                return self._json({"ok": True, "kq": ket_qua(ten), "chay": MAY.chay, "bao": MAY.bao,
                                   "sua": sua_luc(thu_muc_bang(ten) / "bang.json")})
            if duong.startswith("/xem/"):
                _, _, ten, ten_tep = duong.split("/", 3)
                tep = thu_muc_bang(ten) / "tep" / Path(ten_tep).name
                if tep.is_file():
                    return self._tep(ban_xem(tep))
            if duong.startswith("/anh-xem/"):
                _, _, ten, ten_tep = duong.split("/", 3)
                tep = thu_muc_bang(ten) / "tep" / Path(ten_tep).name
                if tep.is_file():
                    return self._tep(anh_bia(tep))
            if duong.startswith("/tep/"):
                _, _, ten, ten_tep = duong.split("/", 3)
                tep = thu_muc_bang(ten) / "tep" / Path(ten_tep).name
                if tep.is_file():
                    return self._tep(tep)
        except (BrokenPipeError, ConnectionError):
            return
        except (Loi, ValueError, OSError) as exc:
            return self._json({"ok": False, "loi": str(exc)}, 400)
        self._json({"ok": False, "loi": "Không có trang này."}, 404)

    def do_POST(self):
        if not self._hop_le() or "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._json({"ok": False, "loi": "Từ chối."}, 403)
        try:
            tham = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8") or "{}")
            duong = self.path.split("?")[0]
            if duong == "/song":
                return self._json({"ok": True})
            if duong == "/dung":
                MAY.dung_lai()
                return self._json({"ok": True})
            ten = str(tham.get("ten") or "")
            tm = thu_muc_bang(ten)
            if duong == "/luu":
                with _khoa:
                    tep = tm / "bang.json"
                    # Trang gửi kèm dấu phiên bản nó đang giữ: bảng đã bị sửa ở nơi khác (công cụ dựng bảng,
                    # cửa sổ khác) thì không ghi đè, để trang nạp lại bản mới.
                    if tham.get("sua_cu") and tep.is_file() and sua_luc(tep) != tham["sua_cu"]:
                        return self._json({"ok": False, "lech": True, "loi": "Bảng vừa được sửa ở nơi khác."})
                    ghi_json(tep, tham["bang"])
                    return self._json({"ok": True, "sua": sua_luc(tep)})
            if duong == "/tep":
                nhan_tep(ten, str(tham["id"]), tham["du_lieu"])
                return self._json({"ok": True})
            if duong == "/tao":
                return self._json({"ok": True, "so": MAY.them(ten, tham.get("o") or [], bool(tham.get("lam_lai")))})
            if duong == "/chep":
                chep_ket_qua(ten, tham.get("cap") or [])
                return self._json({"ok": True})
            if duong == "/bo-ket-qua":
                bo_ket_qua(ten, tham.get("o") or [])
                return self._json({"ok": True})
            if duong == "/doi-ten":
                doi_ten(ten, str(tham.get("moi") or ""))
                return self._json({"ok": True})
            if duong == "/xoa-bang":
                xoa_bang(ten)
                return self._json({"ok": True})
            if duong == "/mo-thu-muc":
                (tm / "tep").mkdir(parents=True, exist_ok=True)
                os.startfile(tm / "tep")  # noqa: S606 — thư mục kết quả của chính bảng này
                return self._json({"ok": True})
        except (Loi, ValueError, KeyError, OSError) as exc:
            return self._json({"ok": False, "loi": str(exc)})
        self._json({"ok": False, "loi": "Không có lệnh này."}, 404)


def main() -> int:
    try:
        may_chu = ThreadingHTTPServer(("127.0.0.1", CONG), XuLy)
    except OSError:
        return 0  # đã chạy sẵn
    don_trang_thai_treo()
    threading.Thread(target=_tho_ban_xem, daemon=True).start()
    try:
        may_chu.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
