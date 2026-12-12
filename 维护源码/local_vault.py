"""Store a single JSON object using Windows DPAPI under the current user."""

from __future__ import annotations

import ctypes as ct
import json
import os
import tempfile
from ctypes import wintypes
from pathlib import Path


class VaultError(RuntimeError):
    """A safe, user-facing error with no credentials or raw API output."""


class _Blob(ct.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ct.c_void_p)]


_CRYPTPROTECT_UI_FORBIDDEN = 0x01


def _wipe(plain: bytearray) -> None:
    if plain:
        ct.memset(ct.addressof(ct.c_ubyte.from_buffer(plain)), 0, len(plain))


def _dpapi(data: bytearray, *, decrypt: bool) -> bytearray:
    if os.name != "nt":
        raise VaultError("本地登录凭据需要在 Windows 下使用。")
    if not data or len(data) > 0xFFFFFFFF:
        raise ValueError("Invalid DATA_BLOB size")

    crypt = ct.WinDLL("crypt32.dll", use_last_error=True)
    transform = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    transform.argtypes = [
        ct.POINTER(_Blob),
        ct.POINTER(wintypes.LPWSTR) if decrypt else wintypes.LPCWSTR,
        ct.POINTER(_Blob),
        ct.c_void_p,
        ct.c_void_p,
        wintypes.DWORD,
        ct.POINTER(_Blob),
    ]
    transform.restype = wintypes.BOOL
    free = ct.WinDLL("kernel32.dll").LocalFree
    free.argtypes = [ct.c_void_p]
    free.restype = ct.c_void_p

    source = _Blob(len(data), ct.addressof(ct.c_ubyte.from_buffer(data)))
    output = _Blob()
    # Omitting CRYPTPROTECT_LOCAL_MACHINE keeps protection scoped to this user.
    if not transform(
        ct.byref(source), None, None, None, None, _CRYPTPROTECT_UI_FORBIDDEN, ct.byref(output)
    ):
        raise OSError(ct.get_last_error(), "DPAPI")
    try:
        return bytearray((ct.c_ubyte * output.size).from_address(output.data))
    finally:
        ct.memset(output.data, 0, output.size)
        free(output.data)


def save(path: Path, data: dict) -> None:
    """Encrypt before writing anything to disk. Replace the old file atomically."""
    if not isinstance(data, dict):
        raise VaultError("无法保存登录信息，数据格式不正确。")
    try:
        plain = bytearray(json.dumps(data, ensure_ascii=False, allow_nan=False), "utf-8")
        try:
            protected = _dpapi(plain, decrypt=False)
        finally:
            _wipe(plain)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        try:
            with tmp:
                tmp.write(protected)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        except BaseException:
            Path(tmp.name).unlink(missing_ok=True)
            raise
    except (OSError, TypeError, ValueError, RecursionError):
        raise VaultError("无法加密保存登录信息，请检查磁盘空间和目录权限。") from None


def load(path: Path) -> dict | None:
    """Read a saved login, returning None only if the file is absent."""
    try:
        protected = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        raise VaultError("无法读取登录信息，请检查文件权限。") from None
    try:
        plain = _dpapi(bytearray(protected), decrypt=True)
        try:
            result = json.loads(plain)
        finally:
            _wipe(plain)
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (OSError, TypeError, ValueError, RecursionError):
        raise VaultError("无法解密登录信息，请使用原 Windows 账户或重新扫码登录。") from None


def clear(path: Path) -> None:
    """Remove only the local file. This does not revoke a remote session."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        raise VaultError("无法清除本地登录信息，请检查文件权限。") from None
