# -*- coding: utf-8 -*-
"""Test helpers: a tiny fake of aiohttp.web (enough to call the handlers directly), a Crypto fallback
and MagicMock stand-ins for libraries that are not needed by the logic under test."""
import importlib.abc
import importlib.machinery
import json
import os
import sys
import tempfile
import types
from unittest.mock import MagicMock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Resp:
    def __init__(self, text=None, body=None, content_type="application/json", status=200, headers=None, charset=None, **kw):
        self.text, self.body, self.content_type, self.status = text, body, content_type, status
        self.headers = headers or {}
        self.cookies = {}

    def set_cookie(self, name, value, **kw):
        self.cookies[name] = (value, kw)

    def del_cookie(self, name, **kw):
        self.cookies.pop(name, None)

    @property
    def data(self):
        return json.loads(self.text) if self.text and self.content_type == "application/json" else None


def json_response(data, status=200, **kw):
    return Resp(text=json.dumps(data), status=status)


class Req:
    def __init__(self, method="GET", body=None, cookies=None, query=None, headers=None):
        self.method, self._body, self.cookies = method, body, cookies or {}
        self.query = query or {}
        self.headers = headers or {}
        self.remote = "127.0.0.1"
        self.match_info = {}
        self.app = {}

    async def json(self):
        if self._body is None:
            raise ValueError("no body")
        return self._body

    async def post(self):
        return self._body or {}


def install():
    web = types.ModuleType("aiohttp.web")
    web.Response, web.json_response, web.Request = Resp, json_response, Req
    for n in ("Application", "AppRunner", "TCPSite"):
        setattr(web, n, MagicMock(name=n))
    web.HTTPFound = Exception
    aio = types.ModuleType("aiohttp")
    aio.web = web
    for n in ("ClientSession", "ClientTimeout", "TCPConnector", "ClientError", "ClientResponse"):
        setattr(aio, n, MagicMock(name=n))
    sys.modules["aiohttp"], sys.modules["aiohttp.web"] = aio, web

    try:
        import Crypto.Cipher  # noqa: F401  (real pycryptodome if installed)
    except ImportError:
        from cryptography.hazmat.primitives import padding as _pad
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        class _AES:
            MODE_CBC = 2
            block_size = 16

            @staticmethod
            def new(key, mode, iv):
                c = Cipher(algorithms.AES(bytes(key)), modes.CBC(bytes(iv)))

                class O:
                    def encrypt(self, d):
                        e = c.encryptor()
                        return e.update(d) + e.finalize()

                    def decrypt(self, d):
                        e = c.decryptor()
                        return e.update(d) + e.finalize()
                return O()

        def pad(data, bs, style="pkcs7"):
            p = _pad.PKCS7(bs * 8).padder()
            return p.update(data) + p.finalize()

        def unpad(data, bs, style="pkcs7"):
            p = _pad.PKCS7(bs * 8).unpadder()
            return p.update(data) + p.finalize()
        crypto = types.ModuleType("Crypto"); crypto.__path__ = []
        cipher = types.ModuleType("Crypto.Cipher"); cipher.AES = _AES
        util = types.ModuleType("Crypto.Util"); util.__path__ = []
        padm = types.ModuleType("Crypto.Util.Padding"); padm.pad, padm.unpad = pad, unpad
        sys.modules.update({"Crypto": crypto, "Crypto.Cipher": cipher, "Crypto.Util": util, "Crypto.Util.Padding": padm})

    class Stub(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        ROOTS = {"httpx", "requests", "urllib3", "google_play_scraper", "protobuf_decoder", "colorama", "uvloop"}

        def find_spec(self, name, path=None, target=None):
            if name.split(".")[0] in self.ROOTS:
                return importlib.machinery.ModuleSpec(name, self, is_package=True)

        def create_module(self, spec):
            m = MagicMock(name=spec.name)
            m.__path__, m.__name__, m.__spec__ = [], spec.name, spec
            return m

        def exec_module(self, m):
            pass
    sys.meta_path.append(Stub())


def setup_paths():
    home = tempfile.mkdtemp(prefix="matrix_test_home_")
    os.environ["MATRIX_HOME"] = home
    for sub in ("webapp", "bot", "core", "proto"):
        sys.path.insert(0, os.path.join(ROOT, sub))
    return home
