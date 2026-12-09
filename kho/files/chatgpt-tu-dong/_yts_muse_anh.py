# -*- coding: utf-8 -*-
"""Đính ẢNH THAM CHIẾU vào tin gửi Muse trong Youtube Suite AI (thêm 09/12/2026).

App gốc chỉ gõ chữ rồi gửi. Bảng nối ô ghi tệp data/anh_dinh_kem.json:
    [{"chua": "<đoạn chữ riêng của cảnh>", "anh": ["D:/.../a.jpg", ...]}, ...]
Tin nào chứa đoạn "chua" thì module này đưa các ảnh đó vào ô soạn tin của muse.ai rồi mới để app gõ chữ và gửi.
Không đính được thì BÁO LỖI cảnh đó (không gửi chữ suông, đỡ tốn lượt). Tin khác giữ nguyên như cũ.

Nạp cùng các module _yts_* từ base_library.zip (python gan_nut_vao_app.py, khi app đã tắt).
"""
import sys
import time
import _thread

_M_CLIENT = "providers.muse.muse_client"
TOI_DA_ANH = 6
CHO_TAI_ANH_MS = 7000

JS_DINH = r"""
(() => {
  const tep = __TEP__;
  const o = document.querySelector("[data-hatch-composer-input-row] textarea");
  if (!o) return JSON.stringify({ok:false, message:"không thấy ô soạn tin"});
  const vung = () => { let p = o; for (let i = 0; i < 6 && p.parentElement; i++) p = p.parentElement; return p; };
  const dem = () => vung().querySelectorAll("img, [data-testid*='attachment'], [aria-label*='Xóa'], [aria-label*='Remove']").length;
  const dt = new DataTransfer();
  for (const t of tep) {
    const s = atob(t.b64), a = new Uint8Array(s.length);
    for (let i = 0; i < s.length; i++) a[i] = s.charCodeAt(i);
    dt.items.add(new File([a], t.ten, {type: "image/jpeg"}));
  }
  const cac = [...document.querySelectorAll("input[type=file]")];
  const vao = cac.find((i) => /image|\*/.test(i.accept || "*")) || cac[0];
  const truoc = dem();
  let cach;
  if (vao) {
    vao.files = dt.files;
    vao.dispatchEvent(new Event("change", {bubbles: true}));
    cach = "input";
  } else {
    o.focus();
    o.dispatchEvent(new ClipboardEvent("paste", {clipboardData: dt, bubbles: true, cancelable: true}));
    cach = "dan";
  }
  window.__ytsAnh = {truoc};
  return JSON.stringify({ok:true, message:cach, data:{truoc, input: cac.map((i) => i.accept)}});
})()
"""

JS_KIEM = r"""
(() => {
  const o = document.querySelector("[data-hatch-composer-input-row] textarea");
  let p = o; for (let i = 0; p && i < 6 && p.parentElement; i++) p = p.parentElement;
  const sau = p ? p.querySelectorAll("img, [data-testid*='attachment'], [aria-label*='Xóa'], [aria-label*='Remove']").length : 0;
  const truoc = (window.__ytsAnh || {}).truoc || 0;
  return JSON.stringify({ok: sau > truoc, message: "ảnh " + truoc + " -> " + sau, data: {sau, truoc}});
})()
"""


def _goc_app():
    import os
    return os.path.dirname(os.path.abspath(sys.executable))


def _log(chu):
    try:
        import os
        with open(os.path.join(_goc_app(), "data", "logs", "muse_anh.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + str(chu) + "\n")
    except Exception:
        pass


def _anh_cua(tin):
    """Các tệp ảnh cần đính cho tin này (rỗng = gửi như cũ)."""
    import json
    import os
    try:
        with open(os.path.join(_goc_app(), "data", "anh_dinh_kem.json"), encoding="utf-8") as f:
            ds = json.load(f)
    except Exception:
        return []
    gon = " ".join(str(tin).split())
    ra = []
    for muc in ds:
        chua = " ".join(str(muc.get("chua", "")).split())
        if len(chua) >= 30 and chua in gon:
            ra += [p for p in muc.get("anh", []) if p not in ra and os.path.isfile(p)]
    return ra[:TOI_DA_ANH]


def _va():
    import base64
    import json
    import os
    lop = sys.modules[_M_CLIENT].MuseClient
    if getattr(lop, "_yts_anh", False):
        return
    goc = lop.send_message

    def send_message(self, message, key, callback):
        try:
            anh = _anh_cua(message)
        except Exception as exc:
            _log("doc danh sach anh loi: %r" % (exc,))
            anh = []
        if not anh:
            return goc(self, message, key, callback)
        from PySide6 import QtCore
        tep = []
        for p in anh:
            with open(p, "rb") as f:
                tep.append({"ten": os.path.basename(p), "b64": base64.b64encode(f.read()).decode()})

        def doc(ket_qua):
            try:
                d = json.loads(ket_qua) if isinstance(ket_qua, str) else (ket_qua or {})
                return bool(d.get("ok")), str(d.get("message")), d.get("data")
            except Exception:
                return False, str(ket_qua)[:200], None

        def kiem(ket_qua, loi=None):
            ok, tin, du_lieu = doc(ket_qua)
            _log("kiem dinh anh: %s %s %s %s" % (ok, tin, du_lieu, loi or ""))
            if ok:
                return goc(self, message, key, callback)
            callback(False, "Không đính được ảnh tham chiếu vào Muse (%s)." % (loi or tin))

        def da_dinh(ket_qua, loi=None):
            ok, tin, du_lieu = doc(ket_qua)
            _log("dinh %d anh: %s %s %s %s" % (len(anh), ok, tin, du_lieu, loi or ""))
            if not ok:
                return callback(False, "Không đính được ảnh tham chiếu vào Muse (%s)." % (loi or tin))
            QtCore.QTimer.singleShot(CHO_TAI_ANH_MS, lambda: self.run(JS_KIEM, kiem))

        # MuseClient.run(script, callback, timeout_ms)
        self.run(JS_DINH.replace("__TEP__", json.dumps(tep)), da_dinh, 30000)

    lop.send_message = send_message
    lop._yts_anh = True
    with open(os.path.join(_goc_app(), "data", "muse_anh_bat.txt"), "w") as f:
        f.write(str(os.getpid()))  # bảng nối ô đọc để biết app đang chạy đã đính được ảnh
    _log("Da va MuseClient.send_message: dinh anh tham chieu.")


def _cho():
    try:
        for _ in range(1200):
            time.sleep(0.5)
            if _M_CLIENT in sys.modules and hasattr(sys.modules[_M_CLIENT], "MuseClient"):
                _va()
                return
        _log("Khong thay MuseClient: bo qua.")
    except Exception as exc:
        _log("va loi: %r" % (exc,))


_thread.start_new_thread(_cho, ())
