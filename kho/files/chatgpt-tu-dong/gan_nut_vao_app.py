# -*- coding: utf-8 -*-
"""Gắn (hoặc gỡ) mục "Tài khoản Chrome" vào cửa sổ Youtube Suite AI.

    python gan_nut_vao_app.py        -> gắn
    python gan_nut_vao_app.py go     -> gỡ, trả base_library.zip về bản gốc

Cách làm: thêm module _yts_chrome_rieng vào _internal/base_library.zip và thêm một dòng import
ở cuối functools.py trong đó (os.py là module đóng băng, không nạp từ zip). Bản gốc được giữ ở _internal/base_library.goc.zip. PHẢI TẮT APP trước khi chạy.
Chỉ chạy được khi Python trên máy cùng bản với Python trong app (3.12.10) — script tự kiểm.
"""
import importlib.util
import marshal
import os
import shutil
import sys
import functools
import zipfile
from pathlib import Path

DAY = Path(__file__).resolve().parent
NOI = DAY.parent / "_internal"
ZIP = NOI / "base_library.zip"
GOC = NOI / "base_library.goc.zip"
MOC = (b"\ntry:\n    import _yts_tu_cap_nhat\nexcept Exception:\n    pass\n"
       b"try:\n    import _yts_chrome_rieng\nexcept Exception:\n    pass\n")


def go() -> None:
    if GOC.exists():
        shutil.copyfile(GOC, ZIP)
        print("Da tra base_library.zip ve ban goc.")
    else:
        print("Khong co ban goc de tra (chua gan lan nao).")


def gan() -> None:
    if not GOC.exists():
        shutil.copyfile(ZIP, GOC)
    with zipfile.ZipFile(GOC) as z:
        cu = {i.filename: z.read(i.filename) for i in z.infolist()}
    dau = cu["functools.pyc"][:16]
    if dau[:4] != importlib.util.MAGIC_NUMBER:
        sys.exit("Python tren may khac ban voi Python trong app: khong gan.")
    ma_goc = marshal.loads(cu["functools.pyc"][16:])
    nguon_os = Path(functools.__file__).read_bytes()
    if compile(nguon_os, ma_goc.co_filename, "exec").co_code != ma_goc.co_code:
        sys.exit("functools.py tren may khong giong ban trong app: khong gan.")
    cu["functools.pyc"] = dau + marshal.dumps(compile(nguon_os + MOC, ma_goc.co_filename, "exec"))
    for ten in ("_yts_tu_cap_nhat", "_yts_chrome_rieng", "_yts_muse_song_song", "_yts_muse_anh", "_yts_muse_proxy", "_yts_muse_proxy_lam", "_yts_proxy_chung", "_yts_muse_video", "_yts_quy_trinh"):
        nguon = (DAY / (ten + ".py")).read_bytes()
        cu[ten + ".pyc"] = dau + marshal.dumps(compile(nguon, ten + ".py", "exec"))
    tam = ZIP.with_suffix(".moi.zip")
    with zipfile.ZipFile(tam, "w", zipfile.ZIP_STORED) as z:
        for ten, du_lieu in cu.items():
            z.writestr(ten, du_lieu)
    os.replace(tam, ZIP)
    print("Da gan muc 'Tai khoan Chrome'. Ban goc: " + str(GOC))


if __name__ == "__main__":
    go() if sys.argv[1:] == ["go"] else gan()
