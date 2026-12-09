# -*- coding: utf-8 -*-
"""NGĂN RIÊNG TỪNG TÀI KHOẢN trên một máy (09/12/2026, anh Thế Anh: "mỗi tài khoản có phần thông tin riêng,
chỉ khi dùng tài khoản đó mới có thông tin đấy").

Dữ liệu tài khoản (danh sách tài khoản, proxy, hồ sơ Muse/Chrome đã đăng nhập...) nằm ở data/ khi tài khoản đang dùng.
Đăng xuất: cất nguyên vào data/tai_khoan/<mã tài khoản>/  → máy trống.
Đăng nhập tài khoản khác: cất ngăn cũ, mở ngăn của tài khoản mới (nếu máy này từng có), rồi đồng bộ từ máy chủ về.
Việc chuyển ngăn phải làm lúc app ĐÃ TẮT (app đang giữ tệp) → ghi kế hoạch vào data/dangnhap/doi_ngan.json,
bộ chuyển (doi_ngan.py) chờ app tắt, chuyển, rồi mở lại app. Chỉ dùng os.replace (đổi tên trên cùng ổ): không chép, không xoá.
"""
import json
import os
import time
from pathlib import Path

APP = Path(os.environ.get("YTS_APP_DATA") or r"D:\não\YoutubeSuite\data")
MUC = ["muse_accounts.json", "muse_proxy.json", "chrome_tk.json", "chrome_tk_cai_dat.json",
       "generation_settings.json", "google_flow_api.json", "anh_dinh_kem.json", "anh_dinh_kem",
       "muse_profiles", "muse_profile", "meta_profile", "browser_profile", "google_flow_profile",
       "chrome_tk", "chrome_rieng", "dangnhap/dongbo_trang_thai.json"]


def kho():
    return APP / "tai_khoan"


def tep_chu():
    return APP / "dangnhap" / "chu_may.json"


def tep_ke_hoach():
    return APP / "dangnhap" / "doi_ngan.json"


def _doc(p, md=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return md


def _ghi(p, d):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tam = p.with_name(p.name + ".tam")
    tam.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tam, p)


def chu():
    """Tài khoản đang giữ ngăn dữ liệu trên máy này: {"uid","email"} hoặc None."""
    c = _doc(tep_chu())
    return c if isinstance(c, dict) and c.get("uid") else None


def dat_chu(c):
    if c:
        _ghi(tep_chu(), c)
    else:
        try:
            tep_chu().unlink()
        except OSError:
            pass


def ke_hoach():
    return _doc(tep_ke_hoach())


def co_du_lieu() -> bool:
    for m in MUC:
        p = APP / m
        if p.is_file() and p.stat().st_size > 2:
            return True
        if p.is_dir() and any(p.iterdir()):
            return True
    return False


def _an_toan(ten: str) -> str:
    ten = str(ten)
    if not ten or "/" in ten or "\\" in ten or ".." in ten:
        raise ValueError("tên ngăn lạ")
    return ten


def cat(ten: str) -> int:
    """Cất mọi mục đang ở data/ vào ngăn `ten`. Trả số mục đã cất."""
    dich = kho() / _an_toan(ten)
    so = 0
    for m in MUC:
        p = APP / m
        if not p.exists():
            continue
        d = dich / m
        d.parent.mkdir(parents=True, exist_ok=True)
        if d.exists():   # ngăn đã có mục này (hiếm): giữ bản cũ, đổi tên chứ không xoá
            os.replace(d, d.with_name(d.name + ".cu-" + time.strftime("%Y%m%d-%H%M%S")))
        os.replace(p, d)
        so += 1
    return so


def lay(ten: str) -> int:
    """Mở ngăn `ten` ra data/. Trả số mục đã mở."""
    goc = kho() / _an_toan(ten)
    so = 0
    for m in MUC:
        p = goc / m
        if not p.exists():
            continue
        d = APP / m
        d.parent.mkdir(parents=True, exist_ok=True)
        if d.exists():   # không được đè: dời mục đang có sang ngăn _thua
            t = kho() / "_thua" / time.strftime("%Y%m%d-%H%M%S") / m
            t.parent.mkdir(parents=True, exist_ok=True)
            os.replace(d, t)
        os.replace(p, d)
        so += 1
    try:
        for x in sorted(goc.rglob("*"), reverse=True):
            if x.is_dir() and not any(x.iterdir()):
                x.rmdir()
        if not any(goc.iterdir()):
            goc.rmdir()
    except OSError:
        pass
    return so


def thuc_hien(kh: dict) -> list:
    """Làm theo kế hoạch {"buoc": [{"cat": ten} | {"lay": ten}], "chu": {...} | None}."""
    nk = []
    for b in kh.get("buoc", []):
        if "cat" in b:
            nk.append("cat %s: %d muc" % (b["cat"], cat(b["cat"])))
        elif "lay" in b:
            nk.append("lay %s: %d muc" % (b["lay"], lay(b["lay"])))
    dat_chu(kh.get("chu"))
    try:
        tep_ke_hoach().unlink()
    except OSError:
        pass
    return nk


def sau_dang_nhap(uid: str, email: str, may_chu_trong) -> bool:
    """Gọi ngay khi tài khoản `uid` đăng nhập. Trả True nếu phải tắt app để chuyển ngăn.
    may_chu_trong(): máy chủ chưa có dữ liệu nào của tài khoản này."""
    c = chu()
    moi = {"uid": uid, "email": email}
    if c and c["uid"] == uid:
        return False
    rieng = (kho() / uid).exists()
    chua_ro = (kho() / "_chua_ro").exists()
    buoc = []
    if c:                                   # máy đang chứa dữ liệu của tài khoản khác: cất đi
        buoc.append({"cat": c["uid"]})
    elif co_du_lieu():                      # máy cũ, dữ liệu chưa có chủ
        if not rieng and not chua_ro and may_chu_trong():
            dat_chu(moi)                    # tài khoản mới tinh trên máy của chính mình: nhận luôn dữ liệu máy
            return False
        buoc.append({"cat": "_chua_ro"})    # không phải của tài khoản này: cất riêng, không trộn
    if rieng:
        buoc.append({"lay": uid})
    elif chua_ro and not c and not buoc and may_chu_trong():
        buoc.append({"lay": "_chua_ro"})    # dữ liệu cũ của máy chờ chủ: tài khoản mới đầu tiên nhận
    if not buoc:
        dat_chu(moi)
        return False
    _ghi(tep_ke_hoach(), {"buoc": buoc, "chu": moi, "luc": time.strftime("%Y-%m-%d %H:%M:%S")})
    return True


def sau_dang_xuat() -> bool:
    """Gọi khi đăng xuất. Trả True nếu phải tắt app để cất ngăn."""
    c = chu()
    if not c:
        return False
    _ghi(tep_ke_hoach(), {"buoc": [{"cat": c["uid"]}], "chu": None, "luc": time.strftime("%Y-%m-%d %H:%M:%S")})
    return True
