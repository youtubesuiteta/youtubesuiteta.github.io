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
import urllib.parse
import urllib.request
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

APP = Path(__file__).resolve().parent
if sys.stdout is None:   # chạy ngầm bằng pythonw (08/12/2026): không có cửa sổ đen, ghi nhật ký ra tệp
    try:
        _nk = APP / "data" / "logs"
        _nk.mkdir(parents=True, exist_ok=True)
        _tep = _nk / "cap_nhat.log"
        if _tep.exists() and _tep.stat().st_size > 300_000:
            _tep.unlink()
        sys.stdout = sys.stderr = open(_tep, "a", encoding="utf-8", buffering=1)
        print(time.strftime("---- %Y-%m-%d %H:%M:%S"), " ".join(sys.argv[1:]))
    except Exception:
        pass

CO_KHOI_PHUC = APP / ".can_khoi_phuc"   # lần soát ngầm thấy file bị sửa: lần mở sau khôi phục
SOAT_SAU = None                          # manifest để soát file SAU khi app đã mở (bản không đổi)


def bao_dang_tai(so, mb):
    """Có bản mới phải tải: hiện hộp nhỏ tự tắt để người dùng biết app sắp mở (không còn cửa sổ đen)."""
    if os.environ.get("YTS_KHONG_HOP"):
        return
    def hop():
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxTimeoutW(
                None, "Đang tải bản mới (%d file, %.1f MB).%sApp sẽ tự mở khi xong, không cần bấm gì." % (so, mb, chr(10)),
                "Youtube Suite AI TA — đang cập nhật", 0x40 | 0x40000, 0, 7000)
        except Exception:
            pass
    import threading
    threading.Thread(target=hop, daemon=True).start()


def chuan_bi_cua_so():
    """08/12/2026: nhân sự bấm chuột vào cửa sổ đen là Windows ĐỨNG HÌNH chương trình (chế độ QuickEdit:
    bấm vào = chọn chữ, mọi lệnh in bị treo tới khi nhấn Enter) → cửa sổ đen mãi, app không mở.
    Tắt QuickEdit của cửa sổ này và in ngay một dòng để cửa sổ không bao giờ trống."""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-10)   # STD_INPUT_HANDLE
        m = ctypes.c_uint(0)
        if k.GetConsoleMode(h, ctypes.byref(m)):
            k.SetConsoleMode(h, (m.value & ~0x0040 & ~0x0020) | 0x0080)   # bỏ QUICK_EDIT + INSERT, bật EXTENDED_FLAGS
        k.SetConsoleTitleW("Youtube Suite AI TA - đang kiểm tra bản mới, vui lòng chờ…")
    except Exception:
        pass
    print("Youtube Suite AI TA: đang kiểm tra bản mới, app sẽ tự mở sau ít giây. Không cần bấm gì.", flush=True)

TRANG_THAI = APP / ".phien_ban.json"
TAM = APP / (".dang-tai-%d" % os.getpid())   # mỗi lượt một chỗ tải riêng, không giẫm chân nhau
NGUON_GOC = "https://youtubesuiteta.github.io/kho"


def doc_cau_hinh():
    p = APP / "cap_nhat.json"
    try:
        c = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(c, dict) and str(c.get("nguon", "")).strip():
            return c
    except (OSError, ValueError):
        pass
    return {"nguon": NGUON_GOC}   # tệp cấu hình mất/hỏng: vẫn cập nhật được


def doc_trang_thai(files_moi: dict) -> dict:
    """Số bản + mã từng file đang cài. 16/12/2026: tệp này từng bị ghi đè dở (hai lượt cập nhật cùng lúc)
    làm máy kẹt bản cũ mãi -> hỏng hay mất thì soát thẳng file trên máy, chỉ tải file khác bản mới."""
    try:
        c = json.loads(TRANG_THAI.read_text(encoding="utf-8"))
        if isinstance(c, dict) and isinstance(c.get("files"), dict):
            return c
    except (OSError, ValueError):
        pass
    print("Tệp ghi số bản bị hỏng hoặc thiếu — soát lại từng file trên máy, chờ chút…", flush=True)
    co = {}
    for rel in files_moi:
        if rel.split("/")[0] != "data" and (APP / rel).is_file():
            try:
                co[rel] = {"sha256": sha_tep(APP / rel)}
            except OSError:
                pass
    return {"phien_ban": "", "files": co}


def ghi_trang_thai(d: dict):
    """Ghi ra tệp riêng rồi đổi tên: tắt ngang hay hai lượt chạy cùng lúc cũng không làm hỏng tệp."""
    tam = APP / (".phien_ban.%d.tam" % os.getpid())
    tam.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    for lan in range(10):
        try:
            os.replace(tam, TRANG_THAI)
            return
        except OSError:
            time.sleep(0.5)
    tam.unlink(missing_ok=True)
    raise OSError("không ghi được .phien_ban.json")


def lay(nguon: str, rel: str) -> bytes:
    if nguon.startswith(("http://", "https://")):
        url = nguon.rstrip("/") + "/" + urllib.request.quote(rel) if rel else nguon
        if "github.io" in url:   # bỏ qua bản lưu tạm (cache) của GitHub Pages
            url += ("&" if "?" in url else "?") + "t=" + str(int(time.time()))
        req = urllib.request.Request(url, headers={"User-Agent": "YoutubeSuite-cap-nhat"})
        with urllib.request.urlopen(req, timeout=(10 if rel == "manifest.json" else 300)) as r:
            return r.read()
    return (Path(nguon) / rel).read_bytes()


def app_dang_chay() -> bool:
    try:
        urllib.request.urlopen("http://127.0.0.1:8772/", timeout=1)
        return True
    except Exception as e:
        return getattr(e, "code", None) is not None   # có trả lời HTTP (vd 401) = đang chạy


KIEM_TOI_DA = 25 * 1024 * 1024   # kiểm mọi file <= 25 MB (mã, giao diện, script); file thư viện lớn bỏ qua cho nhanh
FORM_BAO = ("https://docs.google.com/forms/d/e/1FAIpQLSdf3xvGOUWJDgwQu9i0QDhkjmWS4nSyE7hchokXtv2Q_h3zIA"
            "/formResponse")


def sha_tep(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for khoi in iter(lambda: f.read(1 << 20), b""):
            h.update(khoi)
    return h.hexdigest()


def tep_bi_sua(files: dict) -> list:
    """File của app bị sửa/xoá so với bản gốc (bỏ qua data/ và file thư viện rất lớn)."""
    sai = []
    for rel, tt in files.items():
        if rel.split("/")[0] == "data":
            continue
        p = APP / rel
        if not p.exists():
            sai.append(rel)
        elif p.stat().st_size != tt["size"]:
            sai.append(rel)
        elif tt["size"] <= KIEM_TOI_DA and sha_tep(p) != tt["sha256"]:
            sai.append(rel)
    return sai


def bao_chu_app(ds: list):
    """Báo chủ app (anh Trương Thế Anh): máy nào, file nào bị sửa. Đã ghi rõ trong COPYRIGHT."""
    may = os.environ.get("COMPUTERNAME", "?")
    noi_dung = urllib.parse.urlencode({
        "entry.1811797059": f"⚠ APP BỊ SỬA — máy {may}",
        "entry.244695861": ", ".join(ds)[:1500],
    }).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(FORM_BAO, data=noi_dung,
                               headers={"User-Agent": "YoutubeSuite-cap-nhat"}), timeout=20)
    except Exception:
        pass


def canh_bao_tren_may(ds: list):
    """Hiện bảng cảnh báo ngay trên máy người dùng khi app bị sửa."""
    if os.environ.get("YTS_KHONG_HOP"):
        return
    xd = chr(10)
    loi = ("Phát hiện app Youtube Suite AI TA trên máy này đã bị sửa đổi:" + xd
           + xd.join("  • " + r for r in ds[:10])
           + ((xd + "  • …") if len(ds) > 10 else "")
           + xd + xd
           + "Đây là PHẦN MỀM ĐỘC QUYỀN CỦA TRƯƠNG THẾ ANH. Được dùng miễn phí nhưng "
             "KHÔNG được sửa đổi, thêm bớt, dịch ngược hay phát hành lại khi chưa được phép." + xd + xd
           + "Các file trên đã được khôi phục về bản gốc và chủ app đã nhận được báo cáo." + xd + xd
           + "Muốn sửa đổi hay làm thêm gì với app: xin cấp phép từ anh Trương Thế Anh — SĐT 0356954984. "
             "Chỉ khi được cấp phép và được đưa mã nguồn mới được sửa.")
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, loi, "Youtube Suite AI TA — Cảnh báo bản quyền", 0x30 | 0x40000)
    except Exception:
        print(loi)


def bao_ban_moi(ban: str):
    """App đang mở nên chưa thay file được: báo người dùng tắt app rồi mở lại."""
    if os.environ.get("YTS_KHONG_HOP"):
        return
    xd = chr(10)
    loi = ("Youtube Suite AI TA có bản mới: " + ban + xd + xd
           + "App đang mở nên chưa cập nhật được. Hãy TẮT HẲN app rồi mở lại "
             "(bấm biểu tượng Youtube Suite AI TA hoặc YoutubeSuiteAI.exe) để nhận bản mới.")
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, loi, "Youtube Suite AI TA — Có bản mới", 0x40 | 0x40000)
    except Exception:
        print(loi)


def con_tien_trinh_app() -> bool:
    """Còn tiến trình YoutubeSuiteAI.exe của ĐÚNG thư mục app này không. Cổng 8772 tắt trước, tiến trình còn sống
    thêm tới 15 giây và vẫn giữ file .exe (16/12/2026: thay file lúc đó là hỏng, máy kẹt mãi ở bản cũ)."""
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        ps = ctypes.WinDLL("psapi")
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
        ds, can = (wintypes.DWORD * 8192)(), wintypes.DWORD()
        ps.EnumProcesses(ds, ctypes.sizeof(ds), ctypes.byref(can))
        exe = os.path.normcase(str(APP / "YoutubeSuiteAI.exe"))
        for pid in ds[:can.value // ctypes.sizeof(wintypes.DWORD)]:
            h = k.OpenProcess(0x1000, False, pid)
            if not h:
                continue
            b, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            co = k.QueryFullProcessImageNameW(h, 0, b, ctypes.byref(n))
            k.CloseHandle(h)
            if co and os.path.normcase(b.value) == exe:
                return True
    except Exception as e:
        print("Không xem được tiến trình:", e)
    return False


def cho_app_tat(toi_da=90):
    """App tự đóng để cập nhật (gọi với --cho-app-tat): chờ app tắt HẲN (cả tiến trình) rồi mới thay file."""
    print("Đang chờ app đóng để cập nhật…")
    for _ in range(toi_da):
        if not app_dang_chay() and not con_tien_trinh_app():
            time.sleep(1)
            return
        time.sleep(1)


def thay_tep(tam: Path, dich: Path):
    """Đặt file mới vào chỗ. File cũ đang bị giữ: thử lại, vẫn kẹt thì đổi tên file cũ sang bên (Windows cho đổi tên
    cả .exe đang chạy) rồi đặt file mới; file cũ dọn ở lần mở sau."""
    for lan in range(4):
        try:
            os.replace(tam, dich)
            return
        except PermissionError:
            time.sleep(0.7)
    cu = dich.with_name(dich.name + ".cu-%d" % int(time.time()))
    os.rename(dich, cu)
    try:
        os.replace(tam, dich)
    except OSError:
        os.rename(cu, dich)   # không đặt được file mới: trả file cũ về chỗ, app vẫn mở được
        raise
    with open(APP / ".can_don.txt", "a", encoding="utf-8") as f:
        f.write(str(cu) + chr(10))


def don_tep_cu():
    for x in list(APP.glob(".dang-tai*")) + list(APP.glob(".phien_ban.*.tam")):   # phần tải dở của lượt bị tắt ngang
        if time.time() - x.stat().st_mtime > 86400:
            shutil.rmtree(x, ignore_errors=True) if x.is_dir() else x.unlink(missing_ok=True)
    ds = APP / ".can_don.txt"
    if not ds.exists():
        return
    con = []
    for t in ds.read_text(encoding="utf-8").splitlines():
        if ".cu-" not in os.path.basename(t):
            continue
        try:
            os.remove(t)
        except FileNotFoundError:
            pass
        except OSError:
            con.append(t)
    if con:
        ds.write_text(chr(10).join(con) + chr(10), encoding="utf-8")
    else:
        ds.unlink(missing_ok=True)


def tai_chac(lay_ve, ma: str) -> bytes:
    """Tải một file, kiểm mã; mạng chập chờn thì thử lại 3 lần."""
    for lan in range(3):
        try:
            b = lay_ve()
            if hashlib.sha256(b).hexdigest() == ma:
                return b
            loi = ValueError("sai mã kiểm tra")
        except Exception as e:
            loi = e
        time.sleep(2 * (lan + 1))
    raise loi


def bo_dau_internet():
    """Gói tải từ web về mang dấu "tải từ Internet" (Zone.Identifier): Windows hỏi "Security Warning"
    mỗi lần mở .bat/.exe. Gỡ dấu đó khỏi file của app (chỉ khi exe còn dấu, để lần sau khỏi quét)."""
    if not os.path.exists(str(APP / "YoutubeSuiteAI.exe") + ":Zone.Identifier"):
        return
    n = 0
    for goc, thu_muc, tep in os.walk(APP):
        if Path(goc).relative_to(APP).parts[:1] == ("data",):
            thu_muc[:] = []
            continue
        for t in tep:
            try:
                os.remove(os.path.join(goc, t) + ":Zone.Identifier")
                n += 1
            except OSError:
                pass
    print(f"Đã gỡ dấu 'tải từ Internet' khỏi {n} file (Windows sẽ không hỏi cảnh báo khi mở app nữa).")


def cap_nhat():
    if "--cho-app-tat" in sys.argv:
        cho_app_tat()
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

    cu = doc_trang_thai(mf["files"])
    files_cu = cu.get("files", {})
    if cu.get("phien_ban") == mf["phien_ban"] and not CO_KHOI_PHUC.exists() and "--soat" not in sys.argv:
        global SOAT_SAU
        SOAT_SAU = (mf, files_cu)   # mở app trước cho nhanh, soát file bị sửa sau (chạy ngầm)
        print("Đang ở bản mới nhất:", mf["phien_ban"], "— mở app ngay, soát file sau.")
        return
    print("Đang soát các file của app…", flush=True)
    bi_sua = [r for r in tep_bi_sua(mf["files"])
              if files_cu.get(r, {}).get("sha256") == mf["files"][r]["sha256"]]   # không phải do bản mới
    if cu.get("phien_ban") == mf["phien_ban"] and not bi_sua:
        print("Đang ở bản mới nhất:", mf["phien_ban"])
        return
    if bi_sua:
        print(f"Phát hiện {len(bi_sua)} file của app bị sửa — khôi phục bản gốc, báo chủ app.")
        bao_chu_app(bi_sua)
    if app_dang_chay() and "--bo-kiem-app" not in sys.argv:
        print("App đang mở — tắt app rồi mở lại để cập nhật / khôi phục.")
        if bi_sua:
            canh_bao_tren_may(bi_sua)
        elif cu.get("phien_ban") != mf["phien_ban"]:
            bao_ban_moi(mf["phien_ban"])
        return

    can_tai = list(bi_sua)
    for rel, tt in mf["files"].items():
        p = APP / rel
        if rel not in can_tai and (files_cu.get(rel, {}).get("sha256") != tt["sha256"]
                                   or not p.exists() or p.stat().st_size != tt["size"]):
            can_tai.append(rel)

    tong = sum(mf["files"][r]["size"] for r in can_tai)
    print(f"Cập nhật lên bản {mf['phien_ban']}: {len(can_tai)} file ({tong / 1e6:.1f} MB)")
    if can_tai:
        bao_dang_tai(len(can_tai), tong / 1e6)
    loi = []
    can_tai = [r for r in can_tai if r.split("/")[0] != "data"]
    # 16/12/2026: tải ĐỦ hết rồi mới thay, không để máy chạy nửa bản cũ nửa bản mới
    try:
        for rel in can_tai:
            url = mf["files"][rel].get("url")
            du_lieu = tai_chac(lambda: lay(url, "") if url else lay(nguon, "files/" + rel), mf["files"][rel]["sha256"])
            tam = TAM / rel
            tam.parent.mkdir(parents=True, exist_ok=True)
            tam.write_bytes(du_lieu)
    except Exception as e:
        print(f"LỖI tải {rel}: {e} — giữ nguyên bản đang có, lần mở sau tải lại.")
        shutil.rmtree(TAM, ignore_errors=True)
        return
    for i, rel in enumerate(can_tai, 1):
        try:
            dich = APP / rel
            dich.parent.mkdir(parents=True, exist_ok=True)
            thay_tep(TAM / rel, dich)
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
    ghi_trang_thai({"phien_ban": mf["phien_ban"] if not loi else cu.get("phien_ban", ""), "files": files_moi})
    print("Xong." if not loi else f"Còn {len(loi)} file lỗi, lần mở sau sẽ thử lại.")
    if not loi:
        CO_KHOI_PHUC.unlink(missing_ok=True)
    print("Bạn muốn app thêm tài khoản nào? Đề xuất tại https://youtubesuiteta.github.io/#de-xuat")
    if bi_sua:   # khôi phục xong rồi mới hiện cảnh báo, tắt ngang cũng không giữ được file sửa
        canh_bao_tren_may(bi_sua)


def mo_app():
    os.environ["YTS_QUA_CAP_NHAT"] = "1"   # exe được mở từ đây không vòng lại bộ cập nhật
    pyw = APP / "python" / "pythonw.exe"
    cong_cu = APP / "chatgpt-tu-dong" / "chatgpt_tu_dong.py"
    if pyw.exists() and cong_cu.exists():
        subprocess.Popen([str(pyw), str(cong_cu)], cwd=str(APP))
    exe = APP / "YoutubeSuiteAI.exe"
    if exe.exists() and not app_dang_chay():
        subprocess.Popen([str(exe)], cwd=str(APP))


if __name__ == "__main__":
    chuan_bi_cua_so()
    try:
        bo_dau_internet()
        don_tep_cu()
    except Exception:
        pass
    try:
        cap_nhat()
    finally:
        if "--khong-mo" not in sys.argv:
            mo_app()
    if SOAT_SAU:   # app đã mở rồi mới soát: thấy file bị sửa thì đánh dấu, lần mở sau khôi phục + cảnh báo
        try:
            mf, files_cu = SOAT_SAU
            bi_sua = [r for r in tep_bi_sua(mf["files"])
                      if files_cu.get(r, {}).get("sha256") == mf["files"][r]["sha256"]]
            if bi_sua:
                CO_KHOI_PHUC.write_text(chr(10).join(bi_sua), encoding="utf-8")
                print(f"Soát sau khi mở: {len(bi_sua)} file bị sửa — lần mở sau sẽ khôi phục.")
            else:
                print("Soát sau khi mở: các file nguyên vẹn.")
        except Exception as e:
            print("Soát sau khi mở lỗi:", e)
