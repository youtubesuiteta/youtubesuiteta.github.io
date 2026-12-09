# -*- coding: utf-8 -*-
"""Bộ chuyển ngăn tài khoản: chờ app Youtube Suite tắt, tắt các Chrome riêng của app, chuyển ngăn theo
data/dangnhap/doi_ngan.json, rồi mở lại app.   Chạy: pythonw doi_ngan.py <thư mục app> <pid app>"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

APP_DIR = Path(sys.argv[1])
PID = int(sys.argv[2]) if len(sys.argv) > 2 else 0
os.environ["YTS_APP_DATA"] = str(APP_DIR / "data")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ngan  # noqa: E402

LOG = APP_DIR / "data" / "logs" / "dangnhap.log"
KHONG_CUA_SO = 0x08000000


def log(chu):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + "[doi ngan] " + str(chu) + "\n")
    except Exception:
        pass


def con_chay(pid):
    r = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], capture_output=True, text=True,
                       creationflags=KHONG_CUA_SO)
    return str(pid) in r.stdout


def tat_tien_trinh_giu_data():
    """Tắt Chrome riêng (hồ sơ trong data/) và máy chủ công cụ ChatGPT/AI84 của app; không đụng Chrome của người dùng."""
    goc = str(APP_DIR / "data").lower()
    lenh = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process | "
            "Where-Object { $_.Name -in @('chrome.exe','python.exe','pythonw.exe') } | "
            "ForEach-Object { '' + $_.ProcessId + '|' + $_.Name + '|' + $_.CommandLine }")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", lenh], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=KHONG_CUA_SO, timeout=60)
    giet = []
    for dong in r.stdout.splitlines():
        try:
            pid, ten, cmd = dong.split("|", 2)
        except ValueError:
            continue
        c = cmd.lower()
        if ten == "chrome.exe" and "--type=" not in c and ("--user-data-dir=" + goc) in c.replace('"', ""):
            giet.append(int(pid))
        elif ten.startswith("python") and ("chatgpt_tu_dong.py" in c or "quy_trinh.py" in c or "vnc.py" in c)                 and (str(APP_DIR).lower() in c or "vnc-rieng" in c):
            giet.append(int(pid))   # máy chủ công cụ của tài khoản cũ (ChatGPT, Quy trình, VNC)
        elif ten == "chrome.exe" and "--type=" not in c and "vnc-rieng" in c.replace('"', ""):
            giet.append(int(pid))   # Chrome hồ sơ VNC trên máy anh
    for pid in giet:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=KHONG_CUA_SO)
    log("da tat %d tien trinh giu du lieu" % len(giet))
    time.sleep(2)


def cac_app():
    """PID mọi cửa sổ YoutubeSuiteAI.exe của thư mục app này (kể cả khi người dùng lỡ mở thêm)."""
    lenh = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process -Filter \"Name='YoutubeSuiteAI.exe'\" | "
            "ForEach-Object { '' + $_.ProcessId + '|' + $_.ExecutablePath }")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", lenh], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=KHONG_CUA_SO, timeout=60)
    ra = []
    for dong in r.stdout.splitlines():
        pid, _, duong = dong.partition("|")
        if pid.strip().isdigit() and str(APP_DIR).lower() in duong.lower():
            ra.append(int(pid))
    return ra


def giu_khoa():
    """Chỉ MỘT bộ chuyển chạy một lúc (lần trước 2 bộ chạy chồng làm cất dở)."""
    k = APP_DIR / "data" / "dangnhap" / "doi_ngan.khoa"
    try:
        if k.exists() and time.time() - k.stat().st_mtime < 180:
            return None
        k.write_text(str(os.getpid()))
        return k
    except OSError:
        return None


def main():
    kh = ngan.ke_hoach()
    if not kh:
        log("khong co ke hoach")
        return
    khoa = giu_khoa()
    if not khoa:
        log("dang co bo chuyen khac chay, bo qua")
        return
    try:
        for _ in range(60):   # chờ app tắt (app tự tắt cứng sau 8 s)
            if not PID or not con_chay(PID):
                break
            time.sleep(0.5)
        time.sleep(1.5)
        if kh.get("buoc"):
            for pid in cac_app():   # cửa sổ lỡ mở thêm trong lúc chuyển: tắt để nhả tệp
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=KHONG_CUA_SO)
                log("tat cua so app mo them %d" % pid)
            tat_tien_trinh_giu_data()
        loi = None
        for lan in range(8):
            try:
                log("; ".join(ngan.thuc_hien(kh)))
                loi = None
                break
            except PermissionError as exc:   # tệp còn bị giữ: chờ, tắt lại tiến trình giữ tệp, thử lại (phần đã chuyển vẫn đúng chỗ)
                loi = exc
                time.sleep(3)
                if kh.get("buoc"):
                    tat_tien_trinh_giu_data()
                kh = ngan.ke_hoach() or kh
        if loi:
            log("chuyen ngan loi: %r" % (loi,))
            kh["lan_loi"] = int(kh.get("lan_loi") or 0) + 1
            try:
                if kh["lan_loi"] >= 3:   # 3 lần vẫn kẹt: cất kế hoạch sang bên để app dùng được, dữ liệu chỉ đổi chỗ, không mất
                    os.replace(ngan.tep_ke_hoach(), ngan.tep_ke_hoach().with_name("doi_ngan.loi.json"))
                else:   # giữ kế hoạch: lần mở app sau làm tiếp phần còn lại
                    ngan._ghi(ngan.tep_ke_hoach(), kh)
            except OSError:
                pass
    finally:
        try:
            khoa.unlink()
        except OSError:
            pass
    exe = APP_DIR / "YoutubeSuiteAI.exe"
    if exe.exists() and not cac_app():
        subprocess.Popen([str(exe)], cwd=str(APP_DIR), close_fds=True)
        log("da mo lai app")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        log("loi: %r" % (exc,))
