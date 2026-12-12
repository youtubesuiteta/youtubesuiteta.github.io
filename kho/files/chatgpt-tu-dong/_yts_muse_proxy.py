# -*- coding: utf-8 -*-
"""Móc nhẹ (nạp rất sớm, lúc functools còn đang khởi động nên CHỈ dùng sys): khi app nạp các module cần vá
thì gọi phần xử lý ở _yts_muse_proxy_lam (proxy riêng từng tài khoản Muse, 04/12/2026)."""
import sys

_TEN = ("infrastructure.proxy.proxy_service", "PySide6.QtWebEngineCore",
        "infrastructure.browser.controller", "ui.pages.accounts_hub",
        "infrastructure.browser.identity", "ui.pages.settings_page", "providers.muse.muse_client")  # 2 cái cuối: kho proxy chung 12/12/2026


def _va(ten, module):
    try:
        import _yts_muse_proxy_lam as lam
        lam.VA[ten](module)
    except Exception as e:
        try:
            import _yts_muse_proxy_lam as lam
            lam._log("va %s loi: %r" % (ten, e))
        except Exception:
            pass


class _NapBoc:
    def __init__(self, nap, ten):
        self._nap, self._ten = nap, ten

    def create_module(self, spec):
        f = getattr(self._nap, "create_module", None)
        return f(spec) if f else None

    def exec_module(self, module):
        self._nap.exec_module(module)
        _va(self._ten, module)

    def __getattr__(self, ten):
        return getattr(self._nap, ten)


class _Moc:
    def find_spec(self, ten, duong=None, dich=None):
        if ten not in _TEN:
            return None
        for f in sys.meta_path:
            if f is self or not hasattr(f, "find_spec"):
                continue
            try:
                spec = f.find_spec(ten, duong, dich)
            except Exception:
                continue
            if spec is not None and spec.loader is not None:
                spec.loader = _NapBoc(spec.loader, ten)
                return spec
        return None


if getattr(sys, "frozen", False) and not any(type(f).__name__ == "_Moc" for f in sys.meta_path):
    for _t in _TEN:
        if _t in sys.modules:
            _va(_t, sys.modules[_t])
    sys.meta_path.insert(0, _Moc())
