# -*- coding: utf-8 -*-
"""Đọc lời bằng AI84 (ai84.pro) qua Chrome riêng của app, chạy ngầm — cho ô "Giọng đọc" của bảng nối ô.

    python -c "import ai84_doc; ai84_doc.doc('Xin chào', 'Viết Linh', Path('ra.mp3'))"
Dùng tài khoản AI84 đã đăng nhập trong mục "Tài khoản Chrome" của app; mỗi lần đọc trừ tín dụng (~1/ký tự).
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

import websocket

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chatgpt_tu_dong as c  # noqa: E402

GIONG_MAC_DINH = "Viết Linh"
_NUT = "[...document.querySelectorAll('button')].find(b=>b.offsetParent&&b.innerText.trim()===%s)"
_O_CHU = "[...document.querySelectorAll('textarea')].find(x=>x.offsetParent)"
_O_TIM = "[...document.querySelectorAll('input')].find(i=>i.offsetParent&&i.placeholder.startsWith('Tìm kiếm'))"
_LICH_SU = """(()=>{const ra=[];for(const e of document.querySelectorAll('[data-item-id]')){
const k=Object.keys(e).find(k=>k.startsWith('__reactFiber'));if(!k)continue;const thay=new Set();let s='';
try{s=JSON.stringify(e[k].memoizedProps,(n,v)=>{if(n==='_owner'||n==='_store')return;if(typeof v==='function'||v instanceof Node)return;
if(v&&typeof v==='object'){if(thay.has(v))return;thay.add(v)}return v})}catch(x){}
const u=s.match(/"audio_url":"([^"]+)"/);ra.push({id:e.dataset.itemId,chu:(e.innerText||'').slice(0,400),url:u?u[1]:null})}
return JSON.stringify(ra.slice(0,12))})()"""


class Tab(c.The):
    def __init__(self, cong: int) -> None:
        the = next(x for x in c._cac_the(cong) if c._la_ai84(x.get("url", "")))
        self.ws = websocket.create_connection(the["webSocketDebuggerUrl"], timeout=60, origin="http://127.0.0.1")
        self._id = 0
        self.goi("Runtime.enable")
        try:
            self.goi("Emulation.setFocusEmulationEnabled", {"enabled": True})
        except Exception:  # noqa: BLE001
            pass

    def bam(self, phan_tu: str) -> None:
        p = self.js("(()=>{const e=%s; if(!e) return null; e.scrollIntoView({block:'center'});"
                    "const r=e.getBoundingClientRect(); return [r.x+r.width/2, r.y+r.height/2]})()" % phan_tu)
        if not p:
            raise RuntimeError("Giao diện AI84 đã đổi, không thấy nút cần bấm.")
        for loai in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.goi("Input.dispatchMouseEvent", {"type": loai, "x": p[0], "y": p[1], "button": "left", "clickCount": 1})
        time.sleep(1)

    def go(self, o: str, chu: str) -> None:
        self.bam(o)
        self.js(o + ".select()")
        self.goi("Input.insertText", {"text": chu})
        time.sleep(1.5)


def _mo_tab(tk_id: str = "") -> Tab:
    ds = [t for t in c.doc_tk() if t.get("dich_vu") == "ai84" and t.get("dang_nhap") == "HOẠT ĐỘNG"
          and (not tk_id or t["id"] == tk_id)]
    if not ds:
        raise RuntimeError("Chưa có tài khoản AI84 nào đăng nhập trong app.")
    tk = ds[0]
    cong = tk["cong"]
    if not c.cdp_song(cong):
        c.mo_chrome(False, c.THU_MUC_TK / tk["id"], cong, "https://ai84.pro/app")
        time.sleep(6)
    if not any(c._la_ai84(x.get("url", "")) for x in c._cac_the(cong)):
        c._tao_the(cong, "https://ai84.pro/app", False)
        time.sleep(6)
    return Tab(cong)


def _chon_giong(t: Tab, giong: str) -> None:
    t.bam(_NUT % json.dumps("Cài đặt"))
    dang = t.js("(()=>{const x=document.body.innerText;const i=x.indexOf('CHỌN GIỌNG NÓI');"
                "return i<0?'':x.slice(i,x.indexOf('CHỌN MÔ HÌNH',i))})()") or ""
    if giong.lower() in dang.lower():
        return
    t.bam("(()=>{const h=[...document.querySelectorAll('*')].find(e=>e.childElementCount===0&&"
          "e.textContent.trim().toUpperCase()==='CHỌN GIỌNG NÓI');let p=h;while(p&&!p.parentElement.querySelector('button'))p=p.parentElement;"
          "return p&&p.parentElement.querySelector('button')})()")
    time.sleep(3)
    t.go(_O_TIM, giong)
    time.sleep(4)
    t.bam(_NUT % json.dumps("Dùng"))
    time.sleep(2)


def _gon(chu: str) -> str:
    return " ".join(re.sub(r"\[[^\]]*\]", " ", chu).split())


def doc(chu: str, giong: str, dich: Path, cho_toi_da: float = 600, tk_id: str = "") -> Path:
    chu = chu.strip()
    if not chu:
        raise RuntimeError("Chưa có lời để đọc.")
    t = _mo_tab(tk_id)
    try:
        _chon_giong(t, giong.strip() or GIONG_MAC_DINH)
        t.bam(_NUT % json.dumps("Lịch sử"))
        time.sleep(3)
        cu = {d["id"] for d in json.loads(t.js(_LICH_SU) or "[]")}
        t.go(_O_CHU, chu)
        if (t.js(_O_CHU + ".value") or "").strip() != chu:
            raise RuntimeError("Không nhập được lời vào AI84.")
        t.bam(_NUT % json.dumps("Tạo giọng nói"))
        time.sleep(3)
        t.bam(_NUT % json.dumps("Lịch sử"))
        dau = _gon(chu)[:25]
        het = time.time() + cho_toi_da
        while time.time() < het:
            time.sleep(6)
            for d in json.loads(t.js(_LICH_SU) or "[]"):
                if d["id"] not in cu and d["url"] and dau[:12] in _gon(d["chu"]):
                    yc = urllib.request.Request(d["url"].replace("\\u0026", "&"), headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(yc, timeout=120) as tra:
                        dich.write_bytes(tra.read())
                    return dich
        raise RuntimeError("AI84 chưa trả âm thanh. Mở AI84 xem còn tín dụng không.")
    finally:
        t.dong()
