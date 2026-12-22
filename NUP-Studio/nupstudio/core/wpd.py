"""La consola por MTP con la API de dispositivos portátiles de Windows (WPD), sin el Explorador: sin ventanas de
Windows y con el progreso exacto (los bytes que se mandan), el mismo que enseña NUP Uplink en la consola.

Solo Windows; con comtypes. Si algo de esto falla, Pasar a la SD usa el Shell de Windows (sdcopy.MtpSd).
"""
from __future__ import annotations

import ctypes
import os

from .writer import Cancelled

_mod = None


def _lib():
    """comtypes y las dos bibliotecas de tipos de WPD (se generan la primera vez)."""
    global _mod
    if _mod is None:
        import sys
        if not hasattr(sys, "coinit_flags"):
            sys.coinit_flags = 0                     # COM multihilo: se usa desde los hilos de trabajo, sin bucle
        import comtypes
        import comtypes.client as cc
        cc.GetModule("portabledeviceapi.dll")
        cc.GetModule("portabledevicetypes.dll")
        from comtypes.gen import PortableDeviceApiLib as port
        from comtypes.gen import PortableDeviceTypesLib as types
        _mod = (comtypes, cc, port, types)
    return _mod


def _key(port, fmtid: str, pid: int):
    from comtypes import GUID
    k = port._tagpropertykey()
    k.fmtid = GUID(fmtid)
    k.pid = pid
    return k


_OBJ = "{EF6B490D-5CD8-437A-AFFC-DA8B60EE4A3C}"
_CLIENT = "{204D9F0C-2292-4080-9F42-40664E70F859}"
_STORAGE = "{01A3057A-74D6-4E80-BEA7-DC4C212CE50A}"
CT_FOLDER = "{27E2E392-A111-48E0-AB0C-E17705A05F85}"
CT_FUNCTIONAL = "{99ED0160-17FF-4C44-9D98-1D7A6F941921}"
CT_FILE = "{0085E0A6-8D34-45D7-BC5C-447E59C73D48}"
FMT_FOLDER = "{30010000-AE6C-4804-98BA-C57B46965FE7}"       # WPD_OBJECT_FORMAT_PROPERTIES_ONLY
FMT_FILE = "{30000000-AE6C-4804-98BA-C57B46965FE7}"         # WPD_OBJECT_FORMAT_UNSPECIFIED
CHUNK = 1024 * 1024


def _raw(obj, *names):
    """El método COM sin la capa de comtypes (los parámetros [in, out] de WPD se llevan mal con ella)."""
    for n in names:
        f = getattr(obj, n, None)
        if f is not None:
            return f
    raise AttributeError(names[0])


class Wpd:
    """Un dispositivo MTP abierto, y su almacenamiento («SD Card»)."""

    def __init__(self, device_path: str, storage: str):
        comtypes, cc, port, types = _lib()
        self._co = comtypes
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass                                    # ya iniciado en este hilo
        self.port, self.types, self.cc = port, types, cc
        k = lambda g, p: _key(port, g, p)            # noqa: E731
        self.K_PARENT, self.K_NAME = k(_OBJ, 3), k(_OBJ, 4)
        self.K_FORMAT, self.K_CTYPE = k(_OBJ, 6), k(_OBJ, 7)
        self.K_SIZE, self.K_FILENAME = k(_OBJ, 11), k(_OBJ, 12)
        self.K_FREE, self.K_CAP = k(_STORAGE, 5), k(_STORAGE, 4)
        pnp = self._find_device(device_path)
        if not pnp:
            raise RuntimeError("MTP: no se encuentra la consola")
        client = self._values()
        client.SetStringValue(ctypes.pointer(k(_CLIENT, 2)), "NUP Studio")
        client.SetUnsignedIntegerValue(ctypes.pointer(k(_CLIENT, 3)), 1)
        client.SetUnsignedIntegerValue(ctypes.pointer(k(_CLIENT, 4)), 0)
        client.SetUnsignedIntegerValue(ctypes.pointer(k(_CLIENT, 5)), 0)
        client.SetUnsignedIntegerValue(ctypes.pointer(k(_CLIENT, 8)), 0x00020000)   # SECURITY_IMPERSONATION
        self.dev = cc.CreateObject(port.PortableDevice, clsctx=comtypes.CLSCTX_INPROC_SERVER,
                                   interface=port.IPortableDevice)
        self.dev.Open(pnp, client)
        self.content = self.dev.Content()
        self.props = self.content.Properties()
        self.root = None
        for oid in self.children("DEVICE"):
            name = self._name(oid)
            if name.lower() == storage.lower():
                self.root = oid
                break
        if not self.root:
            raise RuntimeError("MTP: no se encuentra «%s» en la consola" % storage)
        self._cache: dict[str, dict[str, tuple[str, bool]]] = {}

    # ---------------------------------------------------------------- COM
    def _values(self):
        return self.cc.CreateObject(self.types.PortableDeviceValues, clsctx=self._co.CLSCTX_INPROC_SERVER,
                                    interface=self.port.IPortableDeviceValues)

    def _find_device(self, device_path: str) -> str | None:
        port, comtypes = self.port, self._co
        mgr = self.cc.CreateObject(port.PortableDeviceManager, clsctx=comtypes.CLSCTX_INPROC_SERVER,
                                   interface=port.IPortableDeviceManager)
        get = _raw(mgr, "_IPortableDeviceManager__com_GetDevices")
        n = ctypes.c_ulong(0)
        get(ctypes.POINTER(ctypes.c_wchar_p)(), ctypes.byref(n))
        if not n.value:
            return None
        arr = (ctypes.c_wchar_p * n.value)()
        get(ctypes.cast(arr, ctypes.POINTER(ctypes.c_wchar_p)), ctypes.byref(n))
        ids = [arr[i] for i in range(n.value) if arr[i]]
        want = device_path.lower()
        for pnp in ids:                              # la ruta del Shell lleva el id PnP: «…\\?\usb#vid_057e&…»
            p = pnp.lower()
            if p and (p in want or p.lstrip("\\?") in want):
                return pnp
        for pnp in ids:                              # si no, por el número de serie de NUP Uplink
            if any(k in pnp.lower() and k in want for k in ("nup-uplink", "nup-mtp")):
                return pnp
        return None

    def children(self, parent: str) -> list[str]:
        enum = self.content.EnumObjects(0, parent, None)
        nxt = _raw(enum, "_IEnumPortableDeviceObjectIDs__com_Next")
        out = []
        while True:
            arr = (ctypes.c_wchar_p * 64)()
            got = ctypes.c_ulong(0)
            nxt(64, ctypes.cast(arr, ctypes.POINTER(ctypes.c_wchar_p)), ctypes.byref(got))
            out += [arr[i] for i in range(got.value)]
            if got.value < 64:
                return out

    def _get(self, oid: str, *keys):
        coll = self.cc.CreateObject(self.types.PortableDeviceKeyCollection, clsctx=self._co.CLSCTX_INPROC_SERVER,
                                    interface=self.port.IPortableDeviceKeyCollection)
        for k in keys:
            coll.Add(ctypes.pointer(k))
        return self.props.GetValues(oid, coll)

    def _name(self, oid: str) -> str:
        v = self._get(oid, self.K_FILENAME, self.K_NAME)
        for k in (self.K_FILENAME, self.K_NAME):
            try:
                s = v.GetStringValue(ctypes.pointer(k))
                if s:
                    return s
            except Exception:  # noqa: BLE001
                pass
        return ""

    def _listing(self, parent: str) -> dict[str, tuple[str, bool]]:
        """{nombre en minúsculas: (id, es carpeta)} de una carpeta (se guarda: la consola no cambia sola)."""
        if parent not in self._cache:
            d = {}
            for oid in self.children(parent):
                v = self._get(oid, self.K_FILENAME, self.K_NAME, self.K_CTYPE)
                name = ""
                for k in (self.K_FILENAME, self.K_NAME):
                    try:
                        name = v.GetStringValue(ctypes.pointer(k)) or ""
                    except Exception:  # noqa: BLE001
                        name = ""
                    if name:
                        break
                try:
                    ct = str(v.GetGuidValue(ctypes.pointer(self.K_CTYPE))).upper()
                except Exception:  # noqa: BLE001
                    ct = ""
                if name:
                    d[name.lower()] = (oid, ct in (CT_FOLDER, CT_FUNCTIONAL))
            self._cache[parent] = d
        return self._cache[parent]

    def size_of(self, oid: str) -> int | None:
        try:
            return int(self._get(oid, self.K_SIZE).GetUnsignedLargeIntegerValue(ctypes.pointer(self.K_SIZE)))
        except Exception:  # noqa: BLE001
            return None

    def space(self) -> tuple[int | None, int | None]:
        try:
            v = self._get(self.root, self.K_FREE, self.K_CAP)
            return (int(v.GetUnsignedLargeIntegerValue(ctypes.pointer(self.K_FREE))),
                    int(v.GetUnsignedLargeIntegerValue(ctypes.pointer(self.K_CAP))))
        except Exception:  # noqa: BLE001
            return None, None

    # ---------------------------------------------------------------- rutas
    def folder(self, rel: str, make: bool) -> str | None:
        cur = self.root
        for part in [p for p in rel.split("/") if p]:
            hit = self._listing(cur).get(part.lower())
            if hit and hit[1]:
                cur = hit[0]
                continue
            if hit or not make:
                return None
            cur = self._mkdir(cur, part)
        return cur

    def _mkdir(self, parent: str, name: str) -> str:
        v = self._values()
        from comtypes import GUID
        v.SetStringValue(ctypes.pointer(self.K_PARENT), parent)
        v.SetStringValue(ctypes.pointer(self.K_NAME), name)
        v.SetStringValue(ctypes.pointer(self.K_FILENAME), name)
        v.SetGuidValue(ctypes.pointer(self.K_CTYPE), GUID(CT_FOLDER))
        v.SetGuidValue(ctypes.pointer(self.K_FORMAT), GUID(FMT_FOLDER))
        oid = ctypes.c_wchar_p()
        _raw(self.content, "_IPortableDeviceContent__com_CreateObjectWithPropertiesOnly")(v, ctypes.byref(oid))
        self._cache.setdefault(parent, {})[name.lower()] = (oid.value, True)
        self._cache[oid.value] = {}
        return oid.value

    def find(self, rel: str) -> str | None:
        d, _s, name = rel.rpartition("/")
        parent = self.folder(d, False)
        if not parent:
            return None
        hit = self._listing(parent).get(name.lower())
        return hit[0] if hit and not hit[1] else None

    # ---------------------------------------------------------------- copiar
    def put(self, src: str, rel: str, on_bytes, cancelled) -> None:
        """Un archivo del PC a la consola, a trozos (on_bytes(n) por cada trozo mandado)."""
        from comtypes import GUID
        d, _s, name = rel.rpartition("/")
        parent = self.folder(d, True)
        size = os.path.getsize(src)
        v = self._values()
        v.SetStringValue(ctypes.pointer(self.K_PARENT), parent)
        v.SetStringValue(ctypes.pointer(self.K_NAME), name)
        v.SetStringValue(ctypes.pointer(self.K_FILENAME), name)
        v.SetUnsignedLargeIntegerValue(ctypes.pointer(self.K_SIZE), size)
        v.SetGuidValue(ctypes.pointer(self.K_CTYPE), GUID(CT_FILE))
        v.SetGuidValue(ctypes.pointer(self.K_FORMAT), GUID(FMT_FILE))
        stream = ctypes.POINTER(self.port.IStream)()
        opt = ctypes.c_ulong(0)
        cookie = ctypes.c_wchar_p()
        _raw(self.content, "_IPortableDeviceContent__com_CreateObjectWithPropertiesAndData")(
            v, ctypes.byref(stream), ctypes.byref(opt), ctypes.byref(cookie))
        write = _raw(stream, "_ISequentialStream__com_RemoteWrite", "_IStream__com_RemoteWrite")
        step = max(CHUNK, (opt.value or 0))
        step -= step % max(opt.value or 1, 1) or 0
        written = ctypes.c_ulong(0)
        ok = False
        try:
            with open(src, "rb") as fh:
                while True:
                    if cancelled():
                        raise Cancelled()
                    b = fh.read(step)
                    if not b:
                        break
                    buf = (ctypes.c_ubyte * len(b)).from_buffer_copy(b)
                    off = 0
                    while off < len(b):
                        write(ctypes.cast(ctypes.byref(buf, off), ctypes.POINTER(ctypes.c_ubyte)),
                              len(b) - off, ctypes.byref(written))
                        if not written.value:
                            raise RuntimeError("MTP: la consola no acepta más datos")
                        off += written.value
                    on_bytes(len(b))
            stream.Commit(0)
            ok = True
        finally:
            if not ok:
                try:
                    _raw(stream, "_IStream__com_Revert")()
                except Exception:  # noqa: BLE001
                    pass
            stream = None
        self._cache.pop(parent, None)               # (se vuelve a leer si hace falta)

    def get(self, rel: str, limit: int = 1 << 20) -> bytes | None:
        """Un archivo pequeño de la consola (menu.cfg, .layered), o None si no está."""
        oid = self.find(rel)
        if not oid:
            return None
        key = _key(self.port, "{E81E79BE-34F0-41BF-B53F-F1A06AE87842}", 0)   # WPD_RESOURCE_DEFAULT
        res = self.content.Transfer()
        stream = ctypes.POINTER(self.port.IStream)()
        opt = ctypes.c_ulong(0)
        _raw(res, "_IPortableDeviceResources__com_GetStream")(oid, ctypes.pointer(key), 0, ctypes.byref(opt),
                                                              ctypes.byref(stream))
        read = _raw(stream, "_ISequentialStream__com_RemoteRead", "_IStream__com_RemoteRead")
        out = bytearray()
        got = ctypes.c_ulong(0)
        while len(out) < limit:
            buf = (ctypes.c_ubyte * 65536)()
            read(ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)), 65536, ctypes.byref(got))
            if not got.value:
                break
            out += bytes(buf[:got.value])
        stream = None
        return bytes(out)

    def close(self) -> None:
        try:
            self.dev.Close()
        except Exception:  # noqa: BLE001
            pass
        self.dev = self.content = self.props = None


def available() -> bool:
    try:
        _lib()
        return True
    except Exception:  # noqa: BLE001
        return False
