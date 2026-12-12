# -*- coding: utf-8 -*-
"""Tạo video / ảnh bằng GenSuite (gensuite.site) cho trang "Quy trình video" — thêm 11/12/2026.

Chạy NGẦM trong Chrome riêng của tài khoản GenSuite đã đăng nhập (mục Tài Khoản → Tài khoản GenSuite).
Không bấm giao diện: gọi đúng các hàm mà trang Image Studio của GenSuite tự dùng (import lại module của trang
ngay trong thẻ), nên phiên đăng nhập và mã truy cập không rời khỏi thẻ.

    import gensuite_tao as gs
    p = gs.Phien()                       # chọn tài khoản, mở thẻ, lấy dự án + bảng giá
    ma = p.tao_video("a lion walking", "muse", "16:9", 10)      # TRỪ CREDIT ngay khi gửi
    while not (tt := p.viec_video(ma))["xong"]: time.sleep(6)
    du_lieu, duoi = p.tai_video(ma)

Mỗi lần tạo trừ credit của tài khoản (Muse 1.500/clip, ảnh 600–2.000 tuỳ mẫu và độ nét — xem bang_gia).
"""
import base64
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chatgpt_tu_dong as c  # noqa: E402

URL = "https://gensuite.site/app/image-studio"
TEN_DU_AN = "Youtube Suite"
TEP_MAU = c.APP_DIR / "data" / "gensuite_mau.json"

_KHUNG = r"""(async () => { try {
  const vc = await import("/services/videoCreateService.ts");
  const im = await import("/services/imageStudioService.ts");
  const bi = await import("/services/billingService.ts");
  const T = %s;
  const ra = await (async () => { %s })();
  return JSON.stringify({ok: true, ra: ra === undefined ? null : ra});
} catch (e) { return JSON.stringify({ok: false, loi: String((e && e.message) || e)}); } })()"""

_JS_BANG_GIA = r"""
const [v, a, cr, sc] = await Promise.all([
  vc.getVideoModelsCatalog(), im.getImageCatalog("vi"),
  bi.getMyCredits().catch(() => null), vc.getVideoCapacity("muse").catch(() => null)]);
return {
  video: (v.models || []).map(m => ({id: m.id, ten: m.label, gia: (m.pricingCredits || {}).base,
    gia_rieng: (m.pricingCredits || {}).byVariant || {}, bao_tri: !!m.maintenance || m.enabled === false,
    giay: (m.capabilities || {}).durations || [], ti_le: (m.capabilities || {}).aspect_ratios || [],
    anh_tc: (m.capabilities || {}).max_reference_images || 0})),
  anh: (a.models || []).map(m => ({id: m.id, ten: m.label, gia: (m.pricingCredits || {}).generate || {},
    gia_sua: (m.pricingCredits || {}).edit || {}, bao_tri: !!m.maintenance || m.enabled === false,
    ti_le: m.aspectRatios || [], net: m.resolutions || [], anh_tc: m.supportsEdit ? (m.maxEditImages || 0) : 0})),
  credit: cr,
  cho_toi_da: sc ? Math.max(1, (sc.pendingLimit || 5) - (sc.outstandingCount || 0)) : 1,
};"""

_JS_DU_AN = r"""
let ds = await im.listImageProjects("vi");
let p = ds.find(x => x.name === T.ten);
if (!p) {
  try {
    const r = await im.createImageProject(T.ten, "vi");
    p = r && (r.project || r);
    if (!p || !p.id) { ds = await im.listImageProjects("vi"); p = ds.find(x => x.name === T.ten); }
  } catch (e) { p = ds[0]; }   // gói không cho thêm dự án: dùng tạm dự án đầu tiên đang có
}
if (!p || !p.id) throw new Error("Không tạo được dự án trên GenSuite.");
return p.id;"""

_JS_TAO_VIDEO = r"""
const p = {projectId: T.du_an, videoModel: T.mau, prompts: [T.lenh], ratio: T.ti_le, durationSeconds: T.giay, outputCount: 1};
if (T.anh && T.anh.length) p.referenceImageUrls = T.anh;
const r = await vc.createVideo(p);
const ds = Array.isArray(r.items) && r.items.length ? r.items : [r];
const ma = ds[0] && (ds[0].id || ds[0].taskId);
if (!ma) throw new Error("GenSuite nhận lệnh nhưng không trả mã việc.");
return ma;"""

_JS_VIEC_VIDEO = r"""
const t = await vc.getVideoTask(T.id);
return {status: t.status || "", loi: t.error || t.errorMessage || t.failReason || "",
  ra: (t.outputs || []).map((x, i) => ({status: x.status || "", so: x.index || i + 1, url: x.downloadUrl || x.previewUrl || x.url || ""})),
  url: t.downloadUrl || t.previewUrl || ""};"""

_JS_URL_VIDEO = r"""
try { return await vc.getDirectVideoOutputUrl(T.id, T.so || 1); } catch (e) { return ""; }"""

_JS_TAO_ANH = r"""
const p = {projectId: T.du_an, prompt: T.lenh, modelId: T.mau, aspectRatio: T.ti_le, imageCount: 1, characterIds: [],
  referenceImageDataUrls: T.anh || [], idempotencyKey: crypto.randomUUID(), locale: "vi"};
if (T.net) p.resolution = T.net;
const r = await im.submitImageJob(p);
if (!r || !r.jobId) throw new Error("GenSuite nhận lệnh nhưng không trả mã việc.");
return r.jobId;"""

_JS_VIEC_ANH = r"""
const j = await im.getImageJob(T.id, "vi");
const g = j.generation || null;
return {status: j.status || "", loi: j.error || "", tien_do: j.progress || 0,
  gen: g ? {id: g.id, url: (g.imageUrls || [])[0] || "", tru: g.creditsCharged || 0} : null};"""

# Tải qua chính trang (khi đường dẫn thẳng không tải được): giữ tệp trong thẻ rồi đọc ra từng khúc 3 MB.
_JS_GIU_VIDEO = r"""
const b = await vc.downloadProjectVideoOutput(T.id, T.so || 1);
window.__yts_tep = b; return {co: b.size, loai: b.type || ""};"""
_JS_GIU_ANH = r"""
let b = null, loi = null;
for (const so of [0, 1]) { try { b = await im.downloadImageGenerationImage(T.id, so, "vi"); break; } catch (e) { loi = e; } }
if (!b) throw loi || new Error("Không tải được ảnh.");
window.__yts_tep = b; return {co: b.size, loai: b.type || ""};"""
_JS_KHUC = r"""
const buf = new Uint8Array(await window.__yts_tep.slice(T.tu, T.den).arrayBuffer());
let s = ""; for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
return btoa(s);"""

_DICH_LOI = {
    "INSUFFICIENT_CREDITS": "GenSuite không đủ credit.",
    "insufficient_credits": "GenSuite không đủ credit.",
    "Failed to fetch": "Chrome riêng của GenSuite không gọi được máy chủ GenSuite (mạng / VPN).",
}


class LoiGS(RuntimeError):
    pass


def _nghin(so) -> str:
    return "{:,}".format(int(so)).replace(",", ".")


def cac_tai_khoan() -> list:
    """Tài khoản GenSuite đang bật và đã đăng nhập; tài khoản đang chọn đứng đầu."""
    ds = [t for t in c.doc_tk() if t.get("dich_vu") == "gensuite" and t.get("bat", True)
          and t.get("dang_nhap") == "HOẠT ĐỘNG"]
    dang = c.doc_cd_tk("gensuite").get("dang_dung")
    ds.sort(key=lambda t: t["id"] != dang)
    return ds


def _mo_the(tk: dict) -> dict:
    cong = tk["cong"]
    if not c.cdp_song(cong):
        c.mo_chrome(False, c.THU_MUC_TK / tk["id"], cong, URL)
    for lan in range(20):
        the = next((x for x in c._cac_the(cong) if c._la_gensuite(x.get("url", ""))), None)
        if the:
            return the
        if lan == 3:  # Chrome chạy mà không có thẻ GenSuite: mở thêm (cửa sổ đang hiện thì không ẩn nó đi)
            if c._dang_hien(cong):
                c.requests.put(f"http://127.0.0.1:{cong}/json/new?{URL}", timeout=10, proxies=c.KHONG_PROXY)
            else:
                c._tao_the(cong, URL, hien=False)
        time.sleep(1.5)
    raise LoiGS("Không mở được trang GenSuite trong Chrome riêng của “%s”." % tk.get("ten", ""))


def _tai_url(url: str) -> bytes:
    yc = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(yc, timeout=300) as tra:
        return tra.read()


def _duoi(du_lieu: bytes, mac_dinh: str) -> str:
    if du_lieu[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if du_lieu[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if du_lieu[:4] == b"RIFF" and du_lieu[8:12] == b"WEBP":
        return ".webp"
    if du_lieu[4:8] == b"ftyp":
        return ".mp4"
    if du_lieu[:4] == b"\x1aE\xdf\xa3":
        return ".webm"
    return mac_dinh


def anh_thanh_url(tep) -> str:
    """Tệp ảnh trên máy → data URL để gửi kèm làm ảnh tham chiếu."""
    tep = Path(tep)
    loai = {".png": "image/png", ".webp": "image/webp"}.get(tep.suffix.lower(), "image/jpeg")
    return "data:%s;base64,%s" % (loai, base64.b64encode(tep.read_bytes()).decode("ascii"))


class Phien:
    """Một lượt làm việc với MỘT tài khoản GenSuite (tài khoản đang chọn, hoặc tài khoản đầu tiên dùng được)."""

    def __init__(self, tai_khoan: dict | None = None) -> None:
        ds = [tai_khoan] if tai_khoan else cac_tai_khoan()
        if not ds:
            raise LoiGS("Chưa có tài khoản GenSuite nào đăng nhập. Vào Tài Khoản → Tài khoản GenSuite để thêm.")
        self.tk = ds[0]
        self._the = _mo_the(self.tk)
        self.gia = self.bang_gia()
        self.credit = self.gia.get("credit")
        self.cho_toi_da = int(self.gia.get("cho_toi_da") or 1)
        self.du_an = self._js(_JS_DU_AN, {"ten": TEN_DU_AN})

    # ------------------------------------------------------------------ gọi vào thẻ
    def _js(self, than: str, tham: dict | None = None, cho: float = 90):
        bieu_thuc = _KHUNG % (json.dumps(tham or {}), than)
        loi = None
        for lan in range(2):
            try:
                tra = json.loads(c._js_the(self._the, bieu_thuc, timeout=cho) or "{}")
                break
            except Exception as exc:  # noqa: BLE001 — thẻ vừa tải lại / Chrome vừa bật lại: tìm lại thẻ, thử lần nữa
                loi = exc
                self._the = _mo_the(self.tk)
                time.sleep(3)
        else:
            raise LoiGS("Mất liên lạc với Chrome riêng của GenSuite: %s" % loi)
        if not tra.get("ok"):
            chu = str(tra.get("loi") or "GenSuite báo lỗi.")
            if "Failed to fetch dynamically imported module" in chu or "error loading dynamically" in chu.lower():
                chu = "GenSuite đã đổi cách chạy trang, phần nối cần sửa lại."
            raise LoiGS(_DICH_LOI.get(chu, chu))
        return tra.get("ra")

    # ------------------------------------------------------------------ bảng giá, credit
    def bang_gia(self) -> dict:
        gia = self._js(_JS_BANG_GIA)
        try:
            TEP_MAU.write_text(json.dumps({**gia, "luc": time.time()}, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
        return gia

    def mau_video(self, ma: str) -> dict:
        m = next((x for x in self.gia.get("video") or [] if x["id"] == ma), None)
        if not m:
            raise LoiGS("GenSuite hiện không có mẫu video “%s”. Mở bảng chọn mô hình và chọn lại." % ma)
        if m.get("bao_tri"):
            raise LoiGS("Mẫu %s trên GenSuite đang bảo trì." % m["ten"])
        return m

    def mau_anh(self, ma: str) -> dict:
        m = next((x for x in self.gia.get("anh") or [] if x["id"] == ma), None)
        if not m:
            raise LoiGS("GenSuite hiện không có mẫu ảnh “%s”. Mở bảng chọn mô hình và chọn lại." % ma)
        if m.get("bao_tri"):
            raise LoiGS("Mẫu %s trên GenSuite đang bảo trì." % m["ten"])
        return m

    def _du_credit(self, can) -> None:
        if can and self.credit is not None and self.credit < can:
            raise LoiGS("GenSuite không đủ credit: cần %s, tài khoản “%s” còn %s."
                        % (_nghin(can), self.tk.get("tai_khoan") or self.tk.get("ten", ""), _nghin(self.credit)))

    # ------------------------------------------------------------------ video
    def tao_video(self, lenh: str, mau: str, ti_le: str = "16:9", giay: int = 10, anh: list | None = None) -> str:
        """Gửi lệnh tạo MỘT clip. Trả mã việc. TRỪ CREDIT ngay khi GenSuite nhận lệnh."""
        m = self.mau_video(mau)
        if ti_le not in (m.get("ti_le") or [ti_le]):
            ti_le = (m.get("ti_le") or ["16:9"])[0]
        ds_giay = sorted(m.get("giay") or [giay])
        giay = next((g for g in ds_giay if g >= int(giay or 0)), ds_giay[-1])
        gia = (m.get("gia_rieng") or {}).get("%ds" % giay, m.get("gia"))
        self._du_credit(gia)
        anh = (anh or [])[:int(m.get("anh_tc") or 0)]
        tham = {"du_an": self.du_an, "mau": mau, "lenh": lenh[:5000], "ti_le": ti_le, "giay": giay, "anh": anh}
        try:
            ma = self._js(_JS_TAO_VIDEO, tham, cho=180)
        except LoiGS as exc:
            if not anh or not any(k in str(exc).lower() for k in ("tham chiếu", "reference", "ảnh đầu vào", "image_")):
                raise
            ma = self._js(_JS_TAO_VIDEO, {**tham, "anh": []}, cho=180)  # mẫu từ chối ảnh kèm: gửi lại chỉ có chữ
        if self.credit is not None and gia:
            self.credit -= gia
        return ma

    def viec_video(self, ma: str) -> dict:
        t = self._js(_JS_VIEC_VIDEO, {"id": ma})
        ra = t.get("ra") or []
        if t["status"] in ("failed", "cancelled"):
            return {"xong": False, "hong": True, "loi": t.get("loi") or "GenSuite báo tạo video thất bại.", "nhan": "lỗi"}
        dang = any(x["status"] in ("queued", "processing") for x in ra)
        if t["status"] == "success" and not dang:
            if ra and all(x["status"] in ("failed", "cancelled") for x in ra):
                return {"xong": False, "hong": True, "loi": "GenSuite báo tạo video thất bại.", "nhan": "lỗi"}
            return {"xong": True, "hong": False, "loi": "", "nhan": "đang tải clip",
                    "so": (ra[0]["so"] if ra else 1), "url": (ra[0]["url"] if ra else "") or t.get("url") or ""}
        nhan = {"queued": "GenSuite: chờ lượt", "processing": "GenSuite đang tạo"}.get(t["status"], "GenSuite đang tạo")
        return {"xong": False, "hong": False, "loi": "", "nhan": nhan}

    def tai_video(self, ma: str, tt: dict | None = None):
        """(dữ liệu, đuôi tệp) của clip đã xong."""
        so = (tt or {}).get("so") or 1
        for url in (self._js(_JS_URL_VIDEO, {"id": ma, "so": so}), (tt or {}).get("url")):
            if url:
                try:
                    du_lieu = _tai_url(url)
                    if len(du_lieu) > 10000:
                        return du_lieu, _duoi(du_lieu, ".mp4")
                except OSError:
                    pass
        return self._tai_qua_the(_JS_GIU_VIDEO, {"id": ma, "so": so}, ".mp4")

    # ------------------------------------------------------------------ ảnh
    def tao_anh(self, lenh: str, mau: str, ti_le: str = "16:9", net: str = "", anh: list | None = None) -> str:
        """Gửi lệnh tạo MỘT ảnh. Trả mã việc. Trừ credit khi GenSuite làm xong."""
        m = self.mau_anh(mau)
        ds_tl = m.get("ti_le") or [ti_le]
        if ti_le not in ds_tl:
            ti_le = {"2:3": "3:4", "3:2": "4:3", "21:9": "16:9", "1:2": "9:16"}.get(ti_le, "")
            ti_le = ti_le if ti_le in ds_tl else ("16:9" if "16:9" in ds_tl else ds_tl[0])
        ds_net = m.get("net") or []
        net = net if net in ds_net else (ds_net[0] if ds_net else "")
        anh = (anh or [])[:int(m.get("anh_tc") or 0)]
        gia = ((m.get("gia_sua") if anh else None) or m.get("gia") or {}).get(net)
        self._du_credit(gia)
        ma = self._js(_JS_TAO_ANH, {"du_an": self.du_an, "mau": mau, "lenh": lenh[:5000], "ti_le": ti_le,
                                    "net": net, "anh": anh}, cho=180)
        if self.credit is not None and gia:
            self.credit -= gia
        return ma

    def viec_anh(self, ma: str) -> dict:
        j = self._js(_JS_VIEC_ANH, {"id": ma})
        if j["status"] in ("failed", "cancelled"):
            return {"xong": False, "hong": True, "loi": j.get("loi") or "GenSuite báo tạo ảnh thất bại.", "nhan": "lỗi"}
        if j["status"] == "done":
            if not j.get("gen"):
                return {"xong": False, "hong": True, "loi": j.get("loi") or "GenSuite không trả ảnh.", "nhan": "lỗi"}
            return {"xong": True, "hong": False, "loi": "", "nhan": "đang tải ảnh", "gen": j["gen"]}
        return {"xong": False, "hong": False, "loi": "", "nhan": "GenSuite đang vẽ %d%%" % int(j.get("tien_do") or 0)}

    def tai_anh(self, tt: dict):
        gen = tt["gen"]
        if gen.get("url"):
            try:
                du_lieu = _tai_url(gen["url"])
                if len(du_lieu) > 2000:
                    return du_lieu, _duoi(du_lieu, ".png")
            except OSError:
                pass
        return self._tai_qua_the(_JS_GIU_ANH, {"id": gen["id"]}, ".png")

    # ------------------------------------------------------------------ chung
    def _tai_qua_the(self, js_giu: str, tham: dict, duoi: str):
        thong_tin = self._js(js_giu, tham, cho=600)
        co, khuc, phan = int(thong_tin["co"]), 3 * 1024 * 1024, []
        for tu in range(0, co, khuc):
            phan.append(base64.b64decode(self._js(_JS_KHUC, {"tu": tu, "den": min(tu + khuc, co)}, cho=120)))
        du_lieu = b"".join(phan)
        try:
            c._js_the(self._the, "delete window.__yts_tep")
        except Exception:  # noqa: BLE001
            pass
        if len(du_lieu) < 1000:
            raise LoiGS("GenSuite trả tệp rỗng.")
        return du_lieu, _duoi(du_lieu, duoi)

    def con_credit(self):
        """Đọc lại số credit thật của tài khoản (không trừ gì)."""
        self.credit = self._js("return await bi.getMyCredits();")
        return self.credit


def mau_da_luu() -> dict:
    """Bảng giá lưu lần gần nhất (không đụng Chrome) — cho bảng chọn mô hình hiện nhanh."""
    try:
        return json.loads(TEP_MAU.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def lam_moi_mau() -> dict:
    """Đọc lại bảng giá + credit nếu có tài khoản mà Chrome riêng của nó ĐANG chạy (không tự bật Chrome)."""
    for tk in cac_tai_khoan():
        if c.cdp_song(tk["cong"]) and any(c._la_gensuite(x.get("url", "")) for x in c._cac_the(tk["cong"])):
            p = Phien.__new__(Phien)
            p.tk, p._the = tk, _mo_the(tk)
            return p.bang_gia()
    return {}
