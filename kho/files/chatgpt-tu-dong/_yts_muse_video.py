# -*- coding: utf-8 -*-
"""Lấy video Muse theo giao diện mới (12/12/2026).
Muse không còn để sẵn thẻ <video> trong câu trả lời: chỉ có ảnh + nhãn, bấm vào mới mở khung xem và nạp file.
App cũ chờ thẻ video nên treo 15 phút rồi báo "Quá 15 phút chưa có video".
Ở đây: khi app soi câu trả lời mà thấy ô chưa có dữ liệu thì bấm mở, giữ lại file trong bộ nhớ trang, đóng khung xem."""
import _yts_muse_proxy_lam as lam

_JS_LAY = r"""
const __kho = (window.__ytsBlob = window.__ytsBlob || {});
const __ten = (w) => { const m = String(w.getAttribute("aria-label") || "").match(/\S+\.(mp4|webm|mov)/i); return m ? m[0] : ""; };
const __khungXem = () => [...document.querySelectorAll("[data-hatch-video-wrapper]")].filter((w) => !w.closest('[data-message-item="true"]'));
const __cho = (ms) => new Promise((r) => setTimeout(r, ms));
const __dong = async () => {
  for (let i = 0; i < 4 && __khungXem().length; i++) {
    const k = __khungXem()[0];
    const hop = k.closest('[role="dialog"]') || document.body;
    const nut = [...hop.querySelectorAll("button")].find((b) => /^(đóng|close)/i.test(b.getAttribute("aria-label") || b.innerText || ""));
    if (nut && i % 2 === 0) nut.click();
    else (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, bubbles: true, cancelable: true }));
    await __cho(700);
  }
  return !__khungXem().length;
};
const __lay = (w) => {
  const ten = __ten(w);
  if (!ten) return "";
  const o = (__kho[ten] = __kho[ten] || { lan: 0, luc: 0, url: "" });
  if (o.url) return o.url;
  if (window.__ytsDangMo || o.lan >= 12 || Date.now() - o.luc < 8000) return "";
  o.lan++; o.luc = Date.now(); window.__ytsDangMo = ten;
  (async () => {
    try {
      await __dong();
      w.click();
      // Có tài khoản: khung xem đưa ảnh động xem trước (webp) trước, file video thật tới sau → chỉ nhận đúng video.
      let b = null; const daXem = new Set(); let nhatKy = "";
      for (let i = 0; i < 90 && !b; i++) {
        await __cho(500);
        const k = __khungXem()[0];
        const goc = (k && k.closest('[role="dialog"]')) || k;
        const ds = k ? [k.getAttribute("data-hatch-video-src")] : [];
        if (goc) for (const v of goc.querySelectorAll("video, video source")) ds.push(v.currentSrc, v.src);
        for (const s of ds) {
          if (!s || daXem.has(s)) continue;
          daXem.add(s);
          try {
            const x = await (await fetch(s)).blob();
            const h = new Uint8Array(await x.slice(0, 12).arrayBuffer());
            const mp4 = h[4] === 0x66 && h[5] === 0x74 && h[6] === 0x79 && h[7] === 0x70;
            const webm = h[0] === 0x1a && h[1] === 0x45 && h[2] === 0xdf && h[3] === 0xa3;
            nhatKy += " [" + s.slice(0, 5) + " " + x.type + " " + x.size + "]";
            if ((mp4 || webm) && x.size >= 20000) { b = x; break; }
          } catch (e) { nhatKy += " [" + s.slice(0, 5) + " " + e + "]"; }
        }
        if (!b && i === 16 && goc) {           // vẫn chỉ là ảnh xem trước: bấm phát
          const phat = [...goc.querySelectorAll("button,[role=button]")].find((n) => /phát|play/i.test(n.getAttribute("aria-label") || ""));
          nhatKy += " nut:" + [...goc.querySelectorAll("button,[role=button]")].map((n) => n.getAttribute("aria-label") || n.innerText).join(",").slice(0, 200);
          (phat || k).click();
        }
      }
      if (!b) { console.error("[YTS] chua lay duoc video:" + nhatKy); throw new Error("khung xem chua co file"); }
      o.url = URL.createObjectURL(b);
      o.co = b.size;
    } catch (e) { o.loi = String((e && e.message) || e); }
    finally { o.dong = await __dong(); window.__ytsDangMo = ""; o.luc = Date.now(); }
    // Bấm mãi khung xem không mở: nạp lại đoạn chat (tối đa 3 lần mỗi clip) rồi bấm lại, khỏi treo cả tài khoản (13/12/2026).
    if (!o.url && o.lan >= 3) {
      const kh = "yts_nap_" + ten, n = +(sessionStorage.getItem(kh) || 0);
      if (n < 3) { sessionStorage.setItem(kh, n + 1); console.error("[YTS] nap lai trang lan " + (n + 1)); location.reload(); }
    }
  })();
  return "";
};
"""


def _chen(js, cu, moi):
    """Chèn phần lấy file; mã app khác bản đã biết thì để nguyên."""
    if js.count(cu) != 1 or js.count("try {\n") < 1:
        lam._log("nhan video muse: ma app khac, khong va duoc.")
        return js
    return js.replace(cu, moi).replace("try {\n", _JS_LAY + "try {\n", 1)


def va(m):
    """m = providers.muse.muse_client."""
    import providers.muse.dom_scripts as sc   # m có thể chưa nạp xong nên không lấy m.scripts
    if getattr(sc, "_yts_lay", False):
        return
    sc._yts_lay = True
    poll_cu, tai_cu = sc.poll_js, sc.start_download_js

    def poll_js(key):
        return _chen(poll_cu(key), "has_src: Boolean(v && (v.currentSrc || v.src)),",
                     "has_src: Boolean((v && (v.currentSrc || v.src)) || __lay(c)),")

    def start_download_js(key, index, token):
        return _chen(tai_cu(key, index, token), 'if (!src) return reply(false, "no_src", "Video chưa có dữ liệu");',
                     'if (!src) src = __lay(wrapper);\nif (!src) return reply(false, "no_src", "Video chưa có dữ liệu");'
                     ).replace('const src = video ?', 'let src = video ?')

    sc.poll_js, sc.start_download_js = poll_js, start_download_js
    lam._log("Da va cach lay video Muse (bam mo khung xem).")
