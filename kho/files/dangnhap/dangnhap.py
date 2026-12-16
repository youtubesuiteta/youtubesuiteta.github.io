# -*- coding: utf-8 -*-
"""Đăng nhập / đăng ký cho Youtube Suite AI (bản nhân sự) — viết 10/12/2026, CHƯA phát hành.

Máy chủ cục bộ 127.0.0.1:8776, nói chuyện với Supabase (gói Free) qua REST. Cấu hình ở data/config.json:
    {"url": "https://xxxx.supabase.co", "anon_key": "..."}      # chỉ dùng khoá anon/publishable, KHÔNG bao giờ service_role
Phiên đăng nhập lưu ở data/session.json (chỉ trên máy này).
"""
import hashlib
import json
import os
import socket
import sys
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

THU_MUC = Path(__file__).resolve().parent
sys.path.insert(0, str(THU_MUC))
import dongbo  # noqa: E402
import ngan  # noqa: E402
DU_LIEU = Path(os.environ.get("YTS_DN_DU_LIEU") or (THU_MUC / "data"))
CONG = int(os.environ.get("YTS_DN_CONG") or 8776)
BAN = "0.3.3"   # trùng _PHIEN_BAN của _yts_dangnhap: khác nhau thì app tắt máy chủ cũ, bật máy chủ mới
LOI_DICH = {
    "invalid login credentials": "Email hoặc mật khẩu không đúng.",
    "email not confirmed": "Email chưa được xác nhận. Mở thư xác nhận rồi đăng nhập lại.",
    "user already registered": "Email này đã có tài khoản. Hãy đăng nhập.",
    "signup is disabled": "Hiện chưa mở đăng ký tài khoản mới.",
    "email rate limit exceeded": "Gửi quá nhiều lần, thử lại sau ít phút.",
    "over_email_send_rate_limit": "Gửi quá nhiều lần, thử lại sau ít phút.",
}


class Loi(Exception):
    pass


def doc_json(tep: Path, mac_dinh):
    try:
        return json.loads(tep.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return mac_dinh


def ghi_json(tep: Path, du_lieu) -> None:
    tep.parent.mkdir(parents=True, exist_ok=True)
    tam = tep.with_suffix(".tam")
    tam.write_text(json.dumps(du_lieu, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tam, tep)


def cau_hinh() -> dict:
    c = doc_json(THU_MUC / "config.json", {}) or doc_json(DU_LIEU / "config.json", {})
    if not c.get("url") or not c.get("anon_key"):
        return {}
    if "service_role" in json.dumps(c).lower():
        raise Loi("Cấu hình có khoá service_role. Chỉ được dùng khoá anon/publishable.")
    return c


def ma_may() -> str:
    """Mã máy ổn định (không lộ thông tin thật): băm của tên máy + địa chỉ MAC."""
    return hashlib.sha256(("%s|%012x" % (socket.gethostname(), uuid.getnode())).encode()).hexdigest()[:16]


def goi(cd: str, phuong_thuc="POST", du_lieu=None, token=None, tham_so=None, them_header=None):
    import requests
    c = cau_hinh()
    if not c:
        raise Loi("Chưa cấu hình máy chủ tài khoản (data/config.json).")
    h = {"apikey": c["anon_key"], "Content-Type": "application/json"}
    h["Authorization"] = "Bearer " + (token or c["anon_key"])
    h.update(them_header or {})
    try:
        r = requests.request(phuong_thuc, c["url"].rstrip("/") + cd, headers=h, params=tham_so,
                             data=json.dumps(du_lieu) if du_lieu is not None else None, timeout=20)
    except Exception as exc:
        raise Loi("Không kết nối được máy chủ. Kiểm tra mạng. (%s)" % str(exc)[:80])
    try:
        j = r.json() if r.content else {}
    except ValueError:
        j = {}
    if r.status_code >= 400:
        m = str(j.get("msg") or j.get("error_description") or j.get("message") or j.get("error_code") or "").lower()
        for k, v in LOI_DICH.items():
            if k in m or k in str(j.get("error_code") or "").lower():
                raise Loi(v)
        raise Loi("Máy chủ báo lỗi: " + (m[:120] or str(r.status_code)))
    return j


def ghi_nhan(token: str) -> None:
    """Báo máy chủ: tài khoản này vừa vào bằng máy này. Bị khoá thì đăng xuất và báo lỗi."""
    ok = goi("/rest/v1/rpc/ghi_nhan_dang_nhap", "POST", {"p_ma": ma_may(), "p_ten": socket.gethostname()[:60]}, token=token)
    if ok is False:
        thoat()
        raise Loi("Tài khoản đang chờ quản trị viên duyệt (hoặc đã bị khoá). Liên hệ quản trị viên.")


def luu_phien(j: dict, khoa: str = "") -> None:
    cu = doc_json(DU_LIEU / "session.json", {})
    ghi_json(DU_LIEU / "session.json", {
        "khoa": khoa or cu.get("khoa", ""),
        "access_token": j["access_token"], "refresh_token": j["refresh_token"],
        "email": (j.get("user") or {}).get("email", ""), "het_han": int(time.time()) + int(j.get("expires_in") or 3600) - 60})


def phien() -> dict:
    """Phiên còn hiệu lực (tự gia hạn bằng refresh_token); rỗng nếu chưa đăng nhập."""
    p = doc_json(DU_LIEU / "session.json", {})
    if not p.get("access_token"):
        return {}
    if p.get("het_han", 0) > time.time():
        return p
    try:
        j = goi("/auth/v1/token", "POST", {"refresh_token": p["refresh_token"]}, tham_so={"grant_type": "refresh_token"})
        luu_phien(j)
        return doc_json(DU_LIEU / "session.json", {})
    except Loi as exc:
        if str(exc).startswith("Không kết nối"):
            return p  # mất mạng: cho dùng tạm bằng phiên cũ, có mạng sẽ gia hạn lại
        return {}


def dang_ky(email: str, mat_khau: str, ho_ten: str) -> dict:
    email = email.strip().lower()
    if "@" not in email or len(mat_khau) < 8:
        raise Loi("Email không hợp lệ hoặc mật khẩu ngắn hơn 8 ký tự.")
    j = goi("/auth/v1/signup", "POST", {"email": email, "password": mat_khau, "data": {"ho_ten": ho_ten.strip()[:80]}})
    if j.get("access_token"):  # máy chủ không bắt xác nhận email
        luu_phien(j, dongbo.sinh_khoa(email, mat_khau))
        try:
            ghi_nhan(j["access_token"])
        except Loi:
            return {"ok": True, "vao_duoc": False, "thong_bao": "Đã tạo tài khoản. Đang chờ quản trị viên duyệt, duyệt xong anh/chị đăng nhập để vào dùng."}
        return {"ok": True, "vao_duoc": True, "cho_doi": vao_ngan(j)}
    return {"ok": True, "vao_duoc": False, "thong_bao": "Đã tạo tài khoản. Mở thư xác nhận trong hộp mail rồi quay lại đăng nhập."}


def dang_nhap(email: str, mat_khau: str) -> dict:
    j = goi("/auth/v1/token", "POST", {"email": email.strip().lower(), "password": mat_khau}, tham_so={"grant_type": "password"})
    luu_phien(j, dongbo.sinh_khoa(email, mat_khau))
    ghi_nhan(j["access_token"])
    return {"ok": True, "cho_doi": vao_ngan(j)}


def jwt_uid(token: str) -> str:
    import base64
    b = token.split(".")[1]; b += "=" * (-len(b) % 4)
    return json.loads(base64.urlsafe_b64decode(b))["sub"]


def cau_hoi(p: dict):
    """Câu hỏi "dữ liệu này có phải của bạn không" đang chờ (None nếu không có)."""
    try:
        return ngan.dang_hoi(jwt_uid(p["access_token"]), p.get("email", "")) if p.get("access_token") else None
    except Exception:
        return None   # lỗi ở bước hỏi không được chặn người dùng vào app


def dong_bo(day_du: bool = False) -> dict:
    p = phien()
    if not p:
        raise Loi("Chưa đăng nhập.")
    if not p.get("khoa"):
        raise Loi("Cần Đăng xuất rồi đăng nhập lại một lần để bật đồng bộ.")
    c = ngan.chu()
    if ngan.ke_hoach() or (c and c["uid"] != jwt_uid(p["access_token"])):
        raise Loi("Đang chuyển dữ liệu tài khoản, mở lại app rồi đồng bộ.")
    ghi_nhan(p["access_token"])
    return dongbo.chay(goi, p["access_token"], jwt_uid(p["access_token"]), p["khoa"], DU_LIEU, day_du)


def vai_tro() -> str:
    p = phien()
    try:
        r = goi("/rest/v1/nguoi_dung", "GET", token=p["access_token"], tham_so={"select": "vai_tro", "id": "eq." + jwt_uid(p["access_token"])})
    except Loi as exc:
        if str(exc).startswith("Không kết nối") and p.get("vai_tro"):
            return p["vai_tro"]   # mất mạng: dùng vai trò đã biết
        raise
    v = r[0]["vai_tro"] if r else "user"
    if p.get("vai_tro") != v:
        p["vai_tro"] = v
        ghi_json(DU_LIEU / "session.json", p)
    return v


def may_chu_trong(token: str) -> bool:
    try:
        return not goi("/rest/v1/kho_dong_bo", "GET", token=token, tham_so={"select": "khoa", "limit": "1"})
    except Loi:
        return False


def vao_ngan(j: dict) -> bool:
    """Sau khi đăng nhập: mở đúng ngăn dữ liệu của tài khoản này trên máy. True = phải mở lại app."""
    tk = j["access_token"]
    return ngan.sau_dang_nhap(jwt_uid(tk), (j.get("user") or {}).get("email", ""), lambda: may_chu_trong(tk))


def ds_tren_may_chu(p: dict):
    """Mã tài khoản Muse/Chrome của tài khoản này trên máy chủ (None nếu không đọc được)."""
    try:
        giu = {}
        for tep, loai in (("muse_accounts.json", "muse"), ("chrome_tk.json", "chrome")):
            r = goi("/rest/v1/kho_dong_bo", "GET", token=p["access_token"], tham_so={"select": "du_lieu", "khoa": "eq." + tep})
            if not r:
                giu[loai] = []
                continue
            x = json.loads(dongbo.giai_ma(p["khoa"], r[0]["du_lieu"]).decode("utf-8"))
            giu[loai] = [a.get("id") for a in (x.get("accounts", []) if loai == "muse" else x)]
        return giu
    except Exception:
        return None


def thoat() -> bool:
    """Đăng xuất. True = phải mở lại app để cất ngăn dữ liệu của tài khoản này."""
    p = doc_json(DU_LIEU / "session.json", {})
    giu = None
    c = ngan.chu()
    if p.get("access_token") and p.get("khoa") and c and c.get("uid") == jwt_uid(p["access_token"]) and not ngan.ke_hoach():
        giu = ds_tren_may_chu(p)   # chỉ khi đúng chủ ngăn đăng xuất (09/12: lần chuyển dở từng dời nhầm hồ sơ)
    if p.get("access_token"):
        try:
            goi("/auth/v1/logout", "POST", token=p["access_token"])
        except Loi:
            pass
    try:
        (DU_LIEU / "session.json").unlink()
    except OSError:
        pass
    return ngan.sau_dang_xuat(giu)


class XuLy(BaseHTTPRequestHandler):
    def log_message(self, *_a):
        pass

    def _hop_le(self) -> bool:
        may = (self.headers.get("Host") or "").split(":")[0]
        if may not in ("127.0.0.1", "localhost"):
            return False
        nguon = self.headers.get("Origin")
        return nguon is None or nguon in ("http://127.0.0.1:%d" % CONG, "http://localhost:%d" % CONG)

    def _gui(self, ma, than, loai):
        self.send_response(ma)
        self.send_header("Content-Type", loai)
        self.send_header("Content-Length", str(len(than)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(than)

    def _json(self, d, ma=200):
        self._gui(ma, json.dumps(d, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        if not self._hop_le():
            return self._json({"ok": False}, 403)
        duong = self.path.split("?")[0]
        try:
            if duong == "/":
                return self._gui(200, (THU_MUC / "dangnhap.html").read_bytes(), "text/html; charset=utf-8")
            if duong == "/vao":
                return self._gui(200, "<body style='background:#0b0c18;color:#aab1d4;font:15px Segoe UI;padding:30px'>Đã đăng nhập. Đang vào ứng dụng…</body>".encode("utf-8"), "text/html; charset=utf-8")
            if duong == "/api/kiem":
                p = phien()
                if not p:
                    return self._json({"ok": True, "hop_le": False})
                try:
                    ghi_nhan(p["access_token"])
                    return self._json({"ok": True, "hop_le": True})
                except Loi as exc:
                    return self._json({"ok": True, "hop_le": False, "loi": str(exc)})
            if duong == "/api/vai-tro":
                return self._json({"ok": True, "vai_tro": vai_tro()})
            if duong == "/quan-tri":
                return self._gui(200, (THU_MUC / "quantri.html").read_bytes(), "text/html; charset=utf-8")
            if duong == "/api/qt/cho":
                p = phien()
                r = goi("/rest/v1/nguoi_dung", "GET", token=p["access_token"], tham_so={"select": "email", "da_duyet": "eq.false"})
                return self._json({"ok": True, "cho": len(r), "ds": [x["email"] for x in r][:5]})
            if duong == "/api/qt/ds":
                p = phien()
                nd = goi("/rest/v1/nguoi_dung", "GET", token=p["access_token"], tham_so={"select": "id,email,ho_ten,vai_tro,bi_khoa,da_duyet,tao_luc,lan_cuoi", "order": "tao_luc.asc"})
                md = goi("/rest/v1/may_dung", "GET", token=p["access_token"], tham_so={"select": "user_id,ma_may,ten_may,lan_cuoi"})
                for u in nd:
                    u["may"] = [m for m in md if m["user_id"] == u["id"]]
                return self._json({"ok": True, "ds": nd})
            if duong == "/api/me":
                p = phien()
                h = cau_hoi(p)
                return self._json({"ok": True, "dang_nhap": bool(p) and not h, "hoi": h, "email": p.get("email", ""), "cho_doi": bool(ngan.ke_hoach()),
                                   "may_chu": bool(cau_hinh()), "ma_may": ma_may()})
        except Loi as exc:
            return self._json({"ok": False, "loi": str(exc)})
        self._json({"ok": False, "loi": "Không có trang này."}, 404)

    def do_POST(self):
        if not self._hop_le() or "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._json({"ok": False, "loi": "Từ chối."}, 403)
        try:
            t = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8") or "{}")
            d = self.path.split("?")[0]
            if d == "/song":
                return self._json({"ok": True, "ban": BAN, "thu_muc": str(DU_LIEU)})
            if d == "/api/dang-ky":
                return self._json(dang_ky(str(t.get("email", "")), str(t.get("mat_khau", "")), str(t.get("ho_ten", ""))))
            if d == "/api/dang-nhap":
                return self._json(dang_nhap(str(t.get("email", "")), str(t.get("mat_khau", ""))))
            if d == "/api/tra-loi":
                p = phien()
                if not p:
                    raise Loi("Chưa đăng nhập.")
                return self._json({"ok": True, "cho_doi": ngan.tra_loi(jwt_uid(p["access_token"]), bool(t.get("cua_toi")))})
            if d == "/api/quen":
                goi("/auth/v1/recover", "POST", {"email": str(t.get("email", "")).strip().lower()})
                return self._json({"ok": True, "thong_bao": "Nếu email có tài khoản, thư đặt lại mật khẩu đã được gửi."})
            if d == "/api/dong-bo":
                return self._json(dong_bo(bool(t.get("day_du"))))
            if d == "/api/qt/duyet":
                p = phien()
                goi("/rest/v1/nguoi_dung", "PATCH", {"da_duyet": True, "bi_khoa": False}, token=p["access_token"], tham_so={"id": "eq." + str(t.get("id"))})
                return self._json({"ok": True})
            if d == "/api/qt/khoa":
                p = phien()
                if jwt_uid(p["access_token"]) == str(t.get("id")):
                    raise Loi("Không thể tự khoá chính mình.")
                goi("/rest/v1/nguoi_dung", "PATCH", {"bi_khoa": bool(t.get("khoa"))}, token=p["access_token"], tham_so={"id": "eq." + str(t.get("id"))})
                return self._json({"ok": True})
            if d == "/api/mo-lai":
                return self._json({"ok": True, "cho_doi": ngan.mo_lai()})
            if d == "/api/dang-xuat":
                return self._json({"ok": True, "cho_doi": thoat()})
        except (Loi, ValueError) as exc:
            return self._json({"ok": False, "loi": str(exc)})
        self._json({"ok": False, "loi": "Không có lệnh này."}, 404)


def main() -> int:
    DU_LIEU.mkdir(parents=True, exist_ok=True)
    try:   # máy đã đăng nhập từ bản cũ (chưa có ngăn): dữ liệu đang có là của tài khoản đang đăng nhập
        p = doc_json(DU_LIEU / "session.json", {})
        if p.get("access_token") and not ngan.chu() and not ngan.ke_hoach() and not ngan.tep_hoi().exists():
            ngan.dat_chu({"uid": jwt_uid(p["access_token"]), "email": p.get("email", "")})
    except Exception:
        pass
    try:
        ThreadingHTTPServer.allow_reuse_address = False   # Windows: True cho nhiều máy chủ cùng giữ một cổng
        may_chu = ThreadingHTTPServer(("127.0.0.1", CONG), XuLy)
    except OSError:
        return 0
    try:
        may_chu.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
