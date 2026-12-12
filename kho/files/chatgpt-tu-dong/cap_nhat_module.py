# -*- coding: utf-8 -*-
"""Cập nhật MỘT hay vài module _yts_* đã gắn sẵn trong _internal/base_library.zip, giữ nguyên mọi phần khác
(đăng nhập, VNC, functools.pyc…). Dùng khi chỉ sửa mã của module, không thêm module mới.

    python cap_nhat_module.py _yts_chrome_rieng [_yts_quy_trinh ...]

PHẢI TẮT APP trước. Bản zip trước khi sửa được chép sang _internal/base_library.truoc-<nhãn>.zip nếu truyền
--luu <nhãn>. Module chưa có trong zip thì dừng (muốn gắn mới phải dùng gan_nut_vao_app.py / gan_dn.py / gan_vnc.py).
"""
import importlib.util
import marshal
import os
import shutil
import sys
import zipfile
from pathlib import Path

DAY = Path(__file__).resolve().parent
NOI = DAY.parent / "_internal"
ZIP = NOI / "base_library.zip"


def main(tham: list[str]) -> None:
    nhan = None
    if "--luu" in tham:
        vi_tri = tham.index("--luu")
        nhan = tham[vi_tri + 1]
        tham = tham[:vi_tri] + tham[vi_tri + 2:]
    them = "--them" in tham   # cho phép thêm module phụ (được module khác import, không cần móc riêng)
    tham = [t for t in tham if t != "--them"]
    if not tham:
        sys.exit("Thieu ten module.")
    with zipfile.ZipFile(ZIP) as z:
        cu = {i.filename: z.read(i.filename) for i in z.infolist()}
    dau = cu["functools.pyc"][:16]
    if dau[:4] != importlib.util.MAGIC_NUMBER:
        sys.exit("Python tren may khac ban voi Python trong app: khong sua.")
    for ten in tham:
        if ten + ".pyc" not in cu and not them:
            sys.exit("Module %s chua co trong zip: khong sua." % ten)
        nguon = (DAY / (ten + ".py")).read_bytes()
        cu[ten + ".pyc"] = dau + marshal.dumps(compile(nguon, ten + ".py", "exec"))
    if nhan:
        luu = NOI / ("base_library.truoc-%s.zip" % nhan)
        if not luu.exists():
            shutil.copyfile(ZIP, luu)
    tam = ZIP.with_suffix(".moi.zip")
    with zipfile.ZipFile(tam, "w", zipfile.ZIP_STORED) as z:
        for ten, du_lieu in cu.items():
            z.writestr(ten, du_lieu)
    os.replace(tam, ZIP)
    print("Da cap nhat: " + ", ".join(tham))


if __name__ == "__main__":
    main(sys.argv[1:])
