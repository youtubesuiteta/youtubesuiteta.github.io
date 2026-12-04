"""Bộ tự cập nhật Youtube Suite AI (bản của anh Trương Thế Anh).

Mỗi lần mở app qua Mo-Youtube-Suite.bat: so phiên bản với kho cập nhật, tải các file
mới/đổi (kiểm sha256), thay vào, rồi mở app. Không bao giờ đụng vào thư mục data/.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

APP = Path(__file__).resolve().parent
TRANG_THAI = APP / ".phien_ban.json"
TAM = APP / ".dang-tai"


def doc_cau_hinh():
    p = APP / "cap_nhat.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def lay(nguon: str, rel: str) -> bytes:
    if nguon.startswith(("http://", "https://")):
        url = nguon.rstrip("/") + "/" + urllib.request.quote(rel) if rel else nguon
        if "github.io" in url:   # bỏ qua bản lưu tạm (cache) của GitHub Pages
            url += ("&" if "?" in url else "?") + "t=" + str(int(time.time()))
        req = urllib.request.Request(url, headers={"User-Agent": "YoutubeSuite-cap-nhat"})
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.read()
    return (Path(nguon) / rel).read_bytes()


def app_dang_chay() -> bool:
    try:
        urllib.request.urlopen("http://127.0.0.1:8772/", timeout=1)
        return True
    except Exception as e:
        return getattr(e, "code", None) is not None   # có trả lời HTTP (vd 401) = đang chạy


def cap_nhat():
    cfg = doc_cau_hinh()
    nguon = cfg.get("nguon", "").strip()
    if not nguon:
        print("Chưa đặt nguồn cập nhật (cap_nhat.json) — bỏ qua.")
        return
    try:
        mf = json.loads(lay(nguon, "manifest.json"))
    except Exception as e:
        print("Không kiểm được bản mới (mất mạng?) — dùng bản đang có.", e)
        return

    cu = json.loads(TRANG_THAI.read_text(encoding="utf-8")) if TRANG_THAI.exists() else {}
    files_cu = cu.get("files", {})
    if cu.get("phien_ban") == mf["phien_ban"]:
        print("Đang ở bản mới nhất:", mf["phien_ban"])
        return
    if app_dang_chay() and "--bo-kiem-app" not in sys.argv:
        print("App đang mở — tắt app rồi mở lại để cập nhật bản", mf["phien_ban"])
        return

    can_tai = []
    for rel, tt in mf["files"].items():
        p = APP / rel
        if (files_cu.get(rel, {}).get("sha256") != tt["sha256"]
                or not p.exists() or p.stat().st_size != tt["size"]):
            can_tai.append(rel)

    tong = sum(mf["files"][r]["size"] for r in can_tai)
    print(f"Cập nhật lên bản {mf['phien_ban']}: {len(can_tai)} file ({tong / 1e6:.1f} MB)")
    loi = []
    for i, rel in enumerate(can_tai, 1):
        if rel.split("/")[0] == "data":
            continue
        try:
            url = mf["files"][rel].get("url")
            du_lieu = lay(url, "") if url else lay(nguon, "files/" + rel)
            if hashlib.sha256(du_lieu).hexdigest() != mf["files"][rel]["sha256"]:
                raise ValueError("sai mã kiểm tra")
            tam = TAM / rel
            tam.parent.mkdir(parents=True, exist_ok=True)
            tam.write_bytes(du_lieu)
            dich = APP / rel
            dich.parent.mkdir(parents=True, exist_ok=True)
            os.replace(tam, dich)
            print(f"  [{i}/{len(can_tai)}] {rel}")
        except Exception as e:
            loi.append(rel)
            print(f"  LỖI {rel}: {e}")

    # xoá file bản cũ không còn trong bản mới (chỉ file do bộ cập nhật cài, không đụng data/)
    for rel in set(files_cu) - set(mf["files"]):
        if rel.split("/")[0] != "data":
            (APP / rel).unlink(missing_ok=True)

    shutil.rmtree(TAM, ignore_errors=True)
    files_moi = {r: t for r, t in mf["files"].items() if r not in loi}
    for r in loi:   # file lỗi: giữ trạng thái cũ để lần sau tải lại
        if r in files_cu:
            files_moi[r] = files_cu[r]
    TRANG_THAI.write_text(json.dumps(
        {"phien_ban": mf["phien_ban"] if not loi else cu.get("phien_ban", ""), "files": files_moi},
        ensure_ascii=False), encoding="utf-8")
    print("Xong." if not loi else f"Còn {len(loi)} file lỗi, lần mở sau sẽ thử lại.")


def mo_app():
    pyw = APP / "python" / "pythonw.exe"
    cong_cu = APP / "chatgpt-tu-dong" / "chatgpt_tu_dong.py"
    if pyw.exists() and cong_cu.exists():
        subprocess.Popen([str(pyw), str(cong_cu)], cwd=str(APP))
    exe = APP / "YoutubeSuiteAI.exe"
    if exe.exists() and not app_dang_chay():
        subprocess.Popen([str(exe)], cwd=str(APP))


if __name__ == "__main__":
    try:
        cap_nhat()
    finally:
        if "--khong-mo" not in sys.argv:
            mo_app()
