# -*- coding: utf-8 -*-
"""Đồng bộ dữ liệu Youtube Suite giữa các máy (10/12/2026, CHƯA phát hành).
Mã hoá phía máy bằng khoá sinh từ mật khẩu (Supabase chỉ thấy chuỗi mã hoá). Chỉ thêm/gộp: ghi đè tệp máy này thì sao lưu trước.
Không đồng bộ ảnh lớn, hồ sơ Chrome, cookie (làm sau)."""
import base64, gzip, hashlib, hmac, json, os, shutil, time
from pathlib import Path

APP = Path(os.environ.get("YTS_APP_DATA") or r"D:\não\YoutubeSuite\data")
VNC = Path(os.environ.get("YTS_VNC_DATA") or r"D:\não\VNC-rieng\data")
HO_SO_QT = ("browser_profile", "meta_profile", "muse_profile", "google_flow_profile")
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
    mp = APP / "muse_profiles"
    if mp.is_dir():
        for h in mp.iterdir():
            if (h / "Cookies").is_file():
                d["cookie/muse/%s/Cookies" % h.name] = h / "Cookies"
    for ten in HO_SO_QT:   # hồ sơ trình duyệt trong app (Envato/Footage, Meta, Muse cũ, Google Flow): cookie không mã hoá theo máy
        if (APP / ten / "Cookies").is_file():
            d["cookie/qt/%s/Cookies" % ten] = APP / ten / "Cookies"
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


TEP_DS = ("muse_accounts.json", "chrome_tk.json")   # danh sách tài khoản


def _lay_ds(x):
    return [a for a in ((x.get("accounts") or []) if isinstance(x, dict) else (x or [])) if isinstance(a, dict) and a.get("id")]


def _thay_ds(goc, ds):
    """Trả danh sách mới theo khuôn của `goc`, giữ các mục khác."""
    if not isinstance(goc, dict):
        return ds
    x = dict(goc); x["accounts"] = ds
    ids = [a["id"] for a in ds]
    if x.get("current_id") not in ids:
        x["current_id"] = ids[0] if ids else None
    return x


def gop_tai_khoan(lb: bytes, rb: bytes, cu, nen, rieng):
    """Gộp danh sách tài khoản (16/12/2026: KHÔNG BAO GIỜ bỏ tài khoản đang có trên máy chỉ vì máy chủ không còn nó).
    nen = mã tài khoản ở lần đồng bộ trước (None nếu chưa rõ); rieng = mã chỉ giữ ở máy này.
    Trả (nội dung cho máy, nội dung cho máy chủ, nen mới, rieng mới)."""
    l, x = json.loads(lb.decode("utf-8")), json.loads(rb.decode("utf-8"))
    L, R = _lay_ds(l), _lay_ds(x)
    li, ri = {a["id"]: a for a in L}, {a["id"]: a for a in R}
    if nen is None and cu is not None:   # lần đầu sau khi lên bản mới: suy từ dấu cũ
        nen = list(li) if cu == _bam(lb) else (list(ri) if cu == _bam(rb) else None)
    nen = set(nen or [])
    # có ở máy, máy chủ không còn: trước đây từng có trên máy chủ = bị gỡ ở nơi khác -> giữ ở máy này, không đẩy ngược
    giu = {i for i in li if i not in ri and (i in nen or i in set(rieng or []))}
    bo = {i for i in ri if i not in li and i in nen}   # người dùng đã xoá trên máy này
    xa_thang = cu is not None and cu == _bam(lb)       # máy này không đổi gì từ lần trước: thông tin máy chủ mới hơn
    may = [ri[a["id"]] if xa_thang and a["id"] in ri else a for a in L] + [a for a in R if a["id"] not in li and a["id"] not in bo]
    xa = [a for a in may if a["id"] not in giu]
    goc = x if xa_thang else l
    m, y = _thay_ds(goc, may), _thay_ds(goc, xa)
    if isinstance(m, dict) and l.get("current_id") in {a["id"] for a in may}:
        m["current_id"] = l["current_id"]
    b = lambda v: json.dumps(v, ensure_ascii=False, indent=1).encode("utf-8")
    return (lb if m == l else b(m)), (rb if y == x else b(y)), [a["id"] for a in xa], sorted(giu)


def _bam(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class TepMay:
    """Một tệp trên máy này."""
    def __init__(self, p: Path):
        self.p = p

    def doc(self):
        return self.p.read_bytes() if self.p.is_file() else None

    def gio(self):
        return self.p.stat().st_mtime if self.p.is_file() else None

    def ghi(self, b: bytes, sao: Path, k: str):
        if self.p.is_file():
            d = sao / k; d.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(self.p, d)
        self.p.parent.mkdir(parents=True, exist_ok=True)
        if self.p.name == "Cookies":   # tệp cookie Chromium: bỏ nhật ký cũ để không lẫn với bản mới
            try:
                self.p.with_name("Cookies-journal").unlink()
            except OSError:
                pass
        tam = self.p.with_name(self.p.name + ".tam"); tam.write_bytes(b); os.replace(tam, self.p)


class CookieChrome:
    """Cookie đăng nhập của một tài khoản Chrome riêng (AI84, ChatGPT, Chrome, Envato, Storyblocks, Epidemic).
    Chrome mã hoá tệp cookie theo từng máy Windows nên không chép tệp: đọc/nạp qua cổng điều khiển Chrome."""
    def __init__(self, ma: str, day_du: bool, thu: Path = None):
        self.ma, self.day_du = ma, day_du
        self.thu = thu or (APP / "chrome_tk" / ma)

    def _dang_chay(self):
        """Cổng điều khiển nếu Chrome của hồ sơ này đang chạy, ngược lại None."""
        return _chrome_dang_chay().get(str(self.thu).lower().rstrip(chr(92) + "/"))

    def _mo(self):
        """Trả (cổng, có phải em tự mở không). None nếu không được mở lúc này."""
        c = self._dang_chay()
        if c:
            return c, False
        if not self.day_du:
            return None
        import socket, subprocess
        s = socket.socket(); s.bind(("127.0.0.1", 0)); cong = s.getsockname()[1]; s.close()
        chrome = next((p for p in (os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
                                   os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
                                   os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")) if os.path.exists(p)), None)
        if not chrome:
            raise RuntimeError("không thấy Google Chrome")
        self.thu.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([chrome, "--user-data-dir=%s" % self.thu, "--remote-debugging-port=%d" % cong,
                          "--remote-allow-origins=http://127.0.0.1", "--no-first-run", "--no-default-browser-check",
                          "--headless=new", "about:blank"], close_fds=True, creationflags=0x08000000)
        for _ in range(60):
            if _cdp(cong, "/json/version"):
                return cong, True
            time.sleep(0.5)
        raise RuntimeError("Chrome không mở được")

    def _lam(self, ham):
        m = self._mo()
        if m is None:
            raise PermissionError("chrome dang ban")
        cong, tu_mo = m
        import websocket
        ws = websocket.create_connection(_cdp(cong, "/json/version")["webSocketDebuggerUrl"], timeout=30, origin="http://127.0.0.1")
        so = [0]

        def goi(pt, ts=None):
            so[0] += 1
            ws.send(json.dumps({"id": so[0], "method": pt, "params": ts or {}}))
            while True:
                t = json.loads(ws.recv())
                if t.get("id") == so[0]:
                    if "error" in t:
                        raise RuntimeError(t["error"].get("message"))
                    return t.get("result", {})
        try:
            return ham(goi)
        finally:
            if tu_mo:
                try:
                    goi("Browser.close")
                except Exception:
                    pass
                time.sleep(2)
            try:
                ws.close()
            except Exception:
                pass

    def doc(self):
        if not self.thu.is_dir():
            return None
        ck = self._lam(lambda goi: goi("Storage.getCookies").get("cookies", []))
        ck = sorted(ck, key=lambda c: (c.get("domain", ""), c.get("name", ""), c.get("path", "")))
        return json.dumps(ck, ensure_ascii=False, sort_keys=True).encode("utf-8")

    def gio(self):
        return None

    def ghi(self, b: bytes, sao: Path, k: str):
        giu = ("name", "value", "domain", "path", "secure", "httpOnly", "sameSite", "expires", "priority",
               "sourceScheme", "sourcePort", "partitionKey")
        ds = []
        for c in json.loads(b.decode("utf-8")):
            x = {t: c[t] for t in giu if t in c}
            if c.get("session") or not x.get("expires") or x["expires"] < 0:
                x["expires"] = time.time() + 30 * 86400   # cookie phiên: giữ 30 ngày để còn sau khi đóng Chrome
            ds.append(x)
        self._lam(lambda goi: goi("Storage.setCookies", {"cookies": ds}))


_CHAY = {"luc": 0, "ds": {}}


def _chrome_dang_chay() -> dict:
    """{thư mục hồ sơ (chữ thường): cổng điều khiển} của các Chrome đang chạy có cổng điều khiển."""
    if time.time() - _CHAY["luc"] < 20:
        return _CHAY["ds"]
    ds = {}
    try:
        import re, subprocess
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | ForEach-Object { $_.CommandLine }"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, creationflags=0x08000000)
        for dong in r.stdout.splitlines():
            if "--remote-debugging-port=" not in dong or "--type=" in dong:
                continue
            m1 = re.search(r'--user-data-dir=(?:"([^"]+)"|(\S+))', dong)
            m2 = re.search(r"--remote-debugging-port=(\d+)", dong)
            if m1 and m2:
                ds[(m1.group(1) or m1.group(2)).lower().rstrip(chr(92) + "/")] = int(m2.group(1))
    except Exception:
        pass
    _CHAY.update(luc=time.time(), ds=ds)
    return ds


def _cdp(cong, duong):
    import urllib.request
    try:
        return json.loads(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            "http://127.0.0.1:%d%s" % (cong, duong), timeout=2).read())
    except Exception:
        return None


def _cac_muc(xa: dict, day_du: bool) -> dict:
    ds = {k: TepMay(p) for k, p in danh_sach().items()}
    for k in xa:   # cookie Muse có trên máy chủ mà máy này chưa có hồ sơ đó
        if k.startswith("cookie/muse/") and k not in ds and len(k.split("/")) == 4 and ".." not in k:
            ds[k] = TepMay(APP / "muse_profiles" / k.split("/")[2] / "Cookies")
    for k in xa:
        if k.startswith("cookie/qt/") and k not in ds and k.split("/")[2] in HO_SO_QT:
            ds[k] = TepMay(APP / k.split("/")[2] / "Cookies")
    if (APP / "chrome_rieng").is_dir() or "cookie/chrome_rieng" in xa:   # Chrome riêng ChatGPT (bản đầu)
        ds["cookie/chrome_rieng"] = CookieChrome("_rieng", day_du, APP / "chrome_rieng")
    ma_tk = set()
    try:
        ma_tk = {t["id"] for t in json.loads((APP / "chrome_tk.json").read_text(encoding="utf-8")) if t.get("id")}
    except Exception:
        pass
    ma_tk |= {k.split("/")[2] for k in xa if k.startswith("cookie/chrome/") and len(k.split("/")) == 3}
    for ma in ma_tk:
        if ma and "/" not in ma and ".." not in ma and "\\" not in ma:
            ds["cookie/chrome/" + ma] = CookieChrome(ma, day_du)
    return ds


def _con_trong_ds(k: str) -> bool:
    """Cookie Muse/Chrome chỉ thuộc tài khoản app khi mã của nó còn trong danh sách đang dùng."""
    p = k.split("/")
    try:
        if p[1] == "muse":
            d = json.loads((APP / "muse_accounts.json").read_text(encoding="utf-8"))
            return p[2] in {a.get("id") for a in d.get("accounts", [])}
        if p[1] == "chrome":
            d = json.loads((APP / "chrome_tk.json").read_text(encoding="utf-8"))
            return p[2] in {x.get("id") for x in d}
    except Exception:
        return True
    return True


def chay(goi, token: str, uid: str, khoa: str, thu_muc_trang_thai: Path, day_du: bool = False) -> dict:
    tt_tep = thu_muc_trang_thai / "dongbo_trang_thai.json"
    try:
        tt = json.loads(tt_tep.read_text(encoding="utf-8"))
    except Exception:
        tt = {}
    nen, rieng = tt.setdefault("_nen", {}), tt.setdefault("_rieng", {})
    chi_may = lambda k: any(i == k.split("/")[2] for ds in rieng.values() for i in ds) if k.count("/") >= 2 else False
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
    # tệp cấu hình trước (để danh sách tài khoản Chrome có trước khi nạp cookie), cookie sau
    muc = sorted(_cac_muc(xa, day_du).items(), key=lambda kv: (kv[0].startswith("cookie/"), kv[0]))
    day, keo, gop, loi, ban = [], [], [], [], []
    for k, m in muc:
        try:
            if k.startswith("cookie/") and not _con_trong_ds(k):
                tt.pop(k, None)
                continue   # tài khoản không còn trong danh sách của tài khoản này: không đồng bộ cookie của nó
            if k.startswith("cookie/") and chi_may(k):
                tt.pop(k, None)
                continue   # tài khoản chỉ giữ ở máy này: không đẩy cookie lên, không lấy cookie nơi khác đè vào
            rb = giai_ma(khoa, xa[k]["du_lieu"]) if k in xa and xa[k].get("du_lieu") else None
            cu = tt.get(k)
            if k.startswith("cookie/") and rb is None and cu is not None:
                tt.pop(k, None)
                continue   # máy chủ đã xoá mục này (tách khỏi tài khoản): không đẩy ngược lên
            if isinstance(m, CookieChrome) and rb is not None and cu == _bam(rb) and not day_du:
                continue   # cookie Chrome trên máy chủ chưa đổi; lần tự động không cần mở Chrome để đọc
            lb = m.doc()
            lh, rh = (_bam(lb) if lb is not None else None), (_bam(rb) if rb is not None else None)
            if lh == rh:
                tt[k] = lh
                if k in TEP_DS and lb is not None:
                    nen[k], rieng[k] = [a["id"] for a in _lay_ds(json.loads(lb.decode("utf-8")))], []
                continue
            ghi_may, ghi_xa = None, None
            if k in TEP_DS and lb is not None and rb is not None:
                ghi_may, ghi_xa, nen[k], rieng[k] = gop_tai_khoan(lb, rb, cu, nen.get(k), rieng.get(k))
                gop.append(k)
            elif lb is None:
                ghi_may = rb
            elif rb is None:
                ghi_xa = lb
            elif cu == lh:
                ghi_may = rb
            elif cu == rh:
                ghi_xa = lb
            else:
                try:
                    g = _gop(json.loads(lb.decode("utf-8")), json.loads(rb.decode("utf-8"))) if not k.startswith("cookie/") else None
                except Exception:
                    g = None
                if g is not None:
                    nb = json.dumps(g, ensure_ascii=False, indent=1).encode("utf-8"); ghi_may = ghi_xa = nb; gop.append(k)
                elif m.gio() is None or m.gio() > time.mktime(time.strptime(str(xa[k]["cap_nhat"])[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone:
                    ghi_xa = lb
                else:
                    ghi_may = rb
            if ghi_may is not None and ghi_may != lb:
                m.ghi(ghi_may, sao, k)
                keo.append(k)
            if ghi_xa is not None and ghi_xa != rb:
                goi("/rest/v1/kho_dong_bo", "POST", [{"user_id": uid, "khoa": k, "du_lieu": ma_hoa(khoa, ghi_xa),
                    "cap_nhat": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}], token=token,
                    them_header={"Prefer": "resolution=merge-duplicates,return=minimal"})
                day.append(k)
            tt[k] = _bam(ghi_may if ghi_may is not None else ghi_xa)
            if k in TEP_DS and not (lb is not None and rb is not None):
                nen[k] = [a["id"] for a in _lay_ds(json.loads((ghi_may or ghi_xa).decode("utf-8")))]
                rieng[k] = []
        except PermissionError:
            ban.append(k)   # app/Chrome đang giữ (hồ sơ đang mở): lần sau sẽ đồng bộ
        except Exception as exc:
            loi.append("%s: %s" % (k, str(exc)[:80]))
    thu_muc_trang_thai.mkdir(parents=True, exist_ok=True)
    tt_tep.write_text(json.dumps(tt), encoding="utf-8")
    return {"ok": not loi, "day": len(day), "keo": len(keo), "gop": len(gop), "ban": len(ban), "loi": loi, "tep_keo": keo}
