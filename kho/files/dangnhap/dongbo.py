# -*- coding: utf-8 -*-
"""Đồng bộ dữ liệu Youtube Suite giữa các máy (10/12/2026, CHƯA phát hành).
Mã hoá phía máy bằng khoá sinh từ mật khẩu (Supabase chỉ thấy chuỗi mã hoá). Chỉ thêm/gộp: ghi đè tệp máy này thì sao lưu trước.
Không đồng bộ ảnh lớn, hồ sơ Chrome, cookie (làm sau)."""
import base64, gzip, hashlib, hmac, json, os, shutil, time
from pathlib import Path

APP = Path(os.environ.get("YTS_APP_DATA") or r"D:\não\YoutubeSuite\data")
VNC = Path(os.environ.get("YTS_VNC_DATA") or r"D:\não\VNC-rieng\data")
TEP_CO_DINH = ["muse_accounts.json", "muse_proxy.json", "chrome_tk.json", "chrome_tk_cai_dat.json",
               "generation_settings.json", "google_flow_api.json", "anh_dinh_kem.json"]


def sinh_khoa(email: str, mat_khau: str) -> str:
    muoi = hashlib.sha256(("yts-dongbo|" + email.strip().lower()).encode()).digest()
    return hashlib.pbkdf2_hmac("sha256", mat_khau.encode("utf-8"), muoi, 200_000, 32).hex()


def _luong(k: bytes, nonce: bytes, n: int) -> bytes:
    out, i = b"", 0
    while len(out) < n:
        out += hmac.new(k, nonce + i.to_bytes(8, "big"), hashlib.sha256).digest(); i += 1
    return out[:n]


def ma_hoa(khoa_hex: str, du: bytes) -> str:
    k = bytes.fromhex(khoa_hex); km = hashlib.sha256(k + b"mac").digest()
    nonce = os.urandom(16); x = gzip.compress(du, 6)
    ct = bytes(a ^ b for a, b in zip(x, _luong(k, nonce, len(x))))
    return base64.b64encode(nonce + hmac.new(km, nonce + ct, hashlib.sha256).digest() + ct).decode()


def giai_ma(khoa_hex: str, s: str) -> bytes:
    k = bytes.fromhex(khoa_hex); km = hashlib.sha256(k + b"mac").digest()
    b = base64.b64decode(s); nonce, tag, ct = b[:16], b[16:48], b[48:]
    if not hmac.compare_digest(tag, hmac.new(km, nonce + ct, hashlib.sha256).digest()):
        raise ValueError("sai khoá hoặc dữ liệu hỏng")
    return gzip.decompress(bytes(a ^ b2 for a, b2 in zip(ct, _luong(k, nonce, len(ct)))))


def danh_sach() -> dict:
    """khoá logic -> đường dẫn máy này."""
    d = {}
    for t in TEP_CO_DINH:
        d[t] = APP / t
    return d


def _gop(local, remote):
    """Gộp danh sách có 'id' (máy này thắng khi trùng). None nếu không gộp được."""
    if isinstance(local, list) and isinstance(remote, list) and all(isinstance(x, dict) and "id" in x for x in local + remote):
        ids = {x["id"] for x in local}
        return local + [x for x in remote if x["id"] not in ids]
    if isinstance(local, dict) and isinstance(remote, dict):
        out, doi = dict(remote), False
        for k, v in local.items():
            if k in remote and isinstance(v, (list, dict)):
                g = _gop(v, remote[k])
                out[k] = g if g is not None else v
            else:
                out[k] = v
        return out
    return None


def _bam(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def chay(goi, token: str, uid: str, khoa: str, thu_muc_trang_thai: Path) -> dict:
    tt_tep = thu_muc_trang_thai / "dongbo_trang_thai.json"
    try:
        tt = json.loads(tt_tep.read_text(encoding="utf-8"))
    except Exception:
        tt = {}
    xa = goi("/rest/v1/kho_dong_bo", "GET", token=token, tham_so={"select": "khoa,du_lieu,cap_nhat"}) or []
    xa = {r["khoa"]: r for r in xa}
    sao = APP / "dong_bo_sao_luu" / time.strftime("%Y%m%d-%H%M%S")
    if not tt_tep.exists():   # lần đồng bộ ĐẦU TIÊN của máy này: chép nguyên danh sách tài khoản/proxy/cài đặt cũ ra chỗ an toàn
        for k0, p0 in danh_sach().items():
            try:
                if p0.is_file():
                    d0 = APP / "dong_bo_sao_luu" / "truoc-lan-dau" / k0
                    if not d0.exists():
                        d0.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(p0, d0)
            except Exception:
                pass
    day, keo, gop, loi = [], [], [], []
    for k, p in danh_sach().items():
        try:
            lb = p.read_bytes() if p.is_file() else None
            rb = None
            if k in xa and xa[k].get("du_lieu"):
                rb = giai_ma(khoa, xa[k]["du_lieu"])
            lh, rh, cu = (_bam(lb) if lb is not None else None), (_bam(rb) if rb is not None else None), tt.get(k)
            if lh == rh:
                tt[k] = lh; continue
            ghi_may, ghi_xa = None, None
            if lb is None:
                ghi_may = rb
            elif rb is None:
                ghi_xa = lb
            elif cu == lh:
                ghi_may = rb
            elif cu == rh:
                ghi_xa = lb
            else:
                try:
                    g = _gop(json.loads(lb.decode("utf-8")), json.loads(rb.decode("utf-8")))
                except Exception:
                    g = None
                if g is not None:
                    nb = json.dumps(g, ensure_ascii=False, indent=1).encode("utf-8"); ghi_may = ghi_xa = nb; gop.append(k)
                elif p.stat().st_mtime > time.mktime(time.strptime(str(xa[k]["cap_nhat"])[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone:
                    ghi_xa = lb
                else:
                    ghi_may = rb
            if ghi_may is not None and ghi_may != lb:
                if lb is not None:
                    d = sao / k; d.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(p, d)
                p.parent.mkdir(parents=True, exist_ok=True)
                tam = p.with_name(p.name + ".tam"); tam.write_bytes(ghi_may); os.replace(tam, p)
                keo.append(k)
            if ghi_xa is not None and ghi_xa != rb:
                goi("/rest/v1/kho_dong_bo", "POST", [{"user_id": uid, "khoa": k, "du_lieu": ma_hoa(khoa, ghi_xa),
                    "cap_nhat": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}], token=token,
                    them_header={"Prefer": "resolution=merge-duplicates,return=minimal"})
                day.append(k)
            tt[k] = _bam(ghi_may if ghi_may is not None else ghi_xa)
        except Exception as exc:
            loi.append("%s: %s" % (k, str(exc)[:80]))
    thu_muc_trang_thai.mkdir(parents=True, exist_ok=True)
    tt_tep.write_text(json.dumps(tt), encoding="utf-8")
    return {"ok": not loi, "day": len(day), "keo": len(keo), "gop": len(gop), "loi": loi, "tep_keo": keo}
