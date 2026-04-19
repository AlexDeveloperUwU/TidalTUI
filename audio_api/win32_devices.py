"""
Windows MMDevice audio endpoint enumeration via ctypes COM.
No extra dependencies — uses only ctypes and the Windows MMDevice API.

Returns endpoint IDs in the same format VLC's mmdevice output expects,
so the IDs can be passed directly to audio_output_device_set().
"""

from __future__ import annotations

import ctypes
import logging
import struct
import sys

logger = logging.getLogger(__name__)

# ── Win32 constants ────────────────────────────────────────────────────────────
_CLSCTX_INPROC_SERVER = 1
_STGM_READ = 0
_eRender = 0  # audio render (output) endpoints
_DEVICE_STATE_ACTIVE = 0x1
_VT_LPWSTR = 31  # PROPVARIANT type for wide string


# ── ctypes structures ──────────────────────────────────────────────────────────
class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_uint8 * 8),
    ]


def _guid(s: str) -> _GUID:
    """Parse '{XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX}' into a GUID struct."""
    s = s.strip("{}").replace("-", "")
    return _GUID(
        int(s[0:8], 16),
        int(s[8:12], 16),
        int(s[12:16], 16),
        (ctypes.c_uint8 * 8)(*bytes.fromhex(s[16:])),
    )


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", ctypes.c_uint8 * 16), ("pid", ctypes.c_uint32)]


def _pkey(guid_str: str, pid: int) -> _PROPERTYKEY:
    """Build a PROPERTYKEY from a GUID string and property ID."""
    g = guid_str.strip("{}").replace("-", "")
    # GUID in memory: Data1 (4 LE), Data2 (2 LE), Data3 (2 LE), Data4 (8 bytes)
    data = struct.pack(
        "<IHH", int(g[0:8], 16), int(g[8:12], 16), int(g[12:16], 16)
    ) + bytes.fromhex(g[16:])
    pk = _PROPERTYKEY()
    for i, b in enumerate(data):
        pk.fmtid[i] = b
    pk.pid = pid
    return pk


class _PROPVARIANT(ctypes.Structure):
    """Simplified PROPVARIANT (16 bytes on both 32/64-bit Windows)."""

    _fields_ = [
        ("vt", ctypes.c_uint16),
        ("r1", ctypes.c_uint16),
        ("r2", ctypes.c_uint16),
        ("r3", ctypes.c_uint16),
        # Union: on 64-bit the LPWSTR sits in these 8 bytes.
        # On 32-bit it's in the low 4 bytes (the rest is padding).
        ("val", ctypes.c_uint64),
    ]


# ── Pre-built GUIDs / keys ─────────────────────────────────────────────────────
_CLSID_MMDeviceEnumerator = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_IMMDeviceEnumerator = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
# PKEY_Device_FriendlyName  {A45C254E-DF1C-4EFD-8020-67D146A850E0}, pid=14
_PKEY_FriendlyName = _pkey("A45C254E-DF1C-4EFD-8020-67D146A850E0", 14)


# ── Vtable helper ──────────────────────────────────────────────────────────────
def _vt(com_ptr: ctypes.c_void_p) -> ctypes.Array[ctypes.c_void_p]:
    """Return the vtable array for a COM interface pointer."""
    return ctypes.cast(
        ctypes.cast(com_ptr, ctypes.POINTER(ctypes.c_void_p))[0],
        ctypes.POINTER(ctypes.c_void_p),
    )


# ── Public API ─────────────────────────────────────────────────────────────────
def enumerate_audio_endpoints() -> list[tuple[str, str]]:
    """
    Return [(endpoint_id, friendly_name), ...] for active Windows audio
    render endpoints.  Returns an empty list on non-Windows or on any error.

    The endpoint_id strings are in Windows MMDevice format
    (e.g. '{0.0.0.00000000}.{xxxxxxxx-...}') — exactly what VLC's
    mmdevice output expects for audio_output_device_set().
    """
    if sys.platform != "win32":
        return []

    try:
        ole32 = ctypes.windll.ole32
        ole32.CoInitializeEx(None, 0)  # apartment-threaded

        # ── Create IMMDeviceEnumerator ────────────────────────────────────────
        enum_ptr = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(
            ctypes.byref(_CLSID_MMDeviceEnumerator),
            None,
            _CLSCTX_INPROC_SERVER,
            ctypes.byref(_IID_IMMDeviceEnumerator),
            ctypes.byref(enum_ptr),
        )
        if hr != 0 or not enum_ptr:
            logger.warning(
                f"CoCreateInstance(MMDeviceEnumerator) failed: hr=0x{hr & 0xFFFFFFFF:08X}"
            )
            return []

        vt_enum = _vt(enum_ptr)

        # ── EnumAudioEndpoints → IMMDeviceCollection ──────────────────────────
        # vtable[3] = IMMDeviceEnumerator::EnumAudioEndpoints
        fn_enum = ctypes.WINFUNCTYPE(
            ctypes.HRESULT,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.POINTER(ctypes.c_void_p),
        )(vt_enum[3])

        coll_ptr = ctypes.c_void_p()
        hr = fn_enum(enum_ptr, _eRender, _DEVICE_STATE_ACTIVE, ctypes.byref(coll_ptr))
        if hr != 0 or not coll_ptr:
            logger.warning(f"EnumAudioEndpoints failed: hr=0x{hr & 0xFFFFFFFF:08X}")
            return []

        vt_coll = _vt(coll_ptr)

        # ── GetCount ──────────────────────────────────────────────────────────
        # vtable[3] = IMMDeviceCollection::GetCount
        fn_count = ctypes.WINFUNCTYPE(
            ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)
        )(vt_coll[3])
        count = ctypes.c_uint(0)
        fn_count(coll_ptr, ctypes.byref(count))
        logger.debug(f"Found {count.value} audio render endpoint(s)")

        # ── Item ──────────────────────────────────────────────────────────────
        # vtable[4] = IMMDeviceCollection::Item
        fn_item = ctypes.WINFUNCTYPE(
            ctypes.HRESULT,
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.POINTER(ctypes.c_void_p),
        )(vt_coll[4])

        results: list[tuple[str, str]] = []

        for i in range(count.value):
            dev_ptr = ctypes.c_void_p()
            if fn_item(coll_ptr, i, ctypes.byref(dev_ptr)) != 0 or not dev_ptr:
                continue

            vt_dev = _vt(dev_ptr)

            # ── GetId → LPWSTR (caller frees with CoTaskMemFree) ──────────────
            # vtable[5] = IMMDevice::GetId
            fn_get_id = ctypes.WINFUNCTYPE(
                ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
            )(vt_dev[5])
            id_raw = ctypes.c_void_p()
            ep_id = ""
            if fn_get_id(dev_ptr, ctypes.byref(id_raw)) == 0 and id_raw.value:
                ep_id = ctypes.wstring_at(id_raw.value)
                ole32.CoTaskMemFree(id_raw)

            # ── OpenPropertyStore → IPropertyStore ────────────────────────────
            # vtable[4] = IMMDevice::OpenPropertyStore
            fn_open = ctypes.WINFUNCTYPE(
                ctypes.HRESULT,
                ctypes.c_void_p,
                ctypes.c_uint,
                ctypes.POINTER(ctypes.c_void_p),
            )(vt_dev[4])
            ps_ptr = ctypes.c_void_p()
            friendly_name = ep_id  # fall back to raw ID if we can't get a name

            if fn_open(dev_ptr, _STGM_READ, ctypes.byref(ps_ptr)) == 0 and ps_ptr:
                vt_ps = _vt(ps_ptr)

                # vtable[5] = IPropertyStore::GetValue
                fn_get_val = ctypes.WINFUNCTYPE(
                    ctypes.HRESULT,
                    ctypes.c_void_p,
                    ctypes.POINTER(_PROPERTYKEY),
                    ctypes.POINTER(_PROPVARIANT),
                )(vt_ps[5])

                pv = _PROPVARIANT()
                if (
                    fn_get_val(
                        ps_ptr, ctypes.byref(_PKEY_FriendlyName), ctypes.byref(pv)
                    )
                    == 0
                ):
                    if pv.vt == _VT_LPWSTR and pv.val:
                        try:
                            friendly_name = ctypes.wstring_at(pv.val)
                        except Exception:
                            pass

            if ep_id:
                results.append((ep_id, friendly_name))
                logger.debug(f"  [{i}] {friendly_name!r} → {ep_id}")

        return results

    except Exception as e:
        logger.warning(f"Windows audio endpoint enumeration failed: {e}", exc_info=True)
        return []
