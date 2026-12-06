"""Windows Credential Manager integration using Win32 advapi32 ctypes."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

DEFAULT_TARGET_NAME = "WifiAutoLogin/192.168.176.1:8090"

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168


class FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", wintypes.DWORD),
        ("dwHighDateTime", wintypes.DWORD),
    ]


class CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


PCREDENTIALW = ctypes.POINTER(CREDENTIALW)

_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

_CredWriteW = _advapi32.CredWriteW
_CredWriteW.argtypes = [PCREDENTIALW, wintypes.DWORD]
_CredWriteW.restype = wintypes.BOOL

_CredReadW = _advapi32.CredReadW
_CredReadW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.POINTER(PCREDENTIALW),
]
_CredReadW.restype = wintypes.BOOL

_CredDeleteW = _advapi32.CredDeleteW
_CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_CredDeleteW.restype = wintypes.BOOL

_CredFree = _advapi32.CredFree
_CredFree.argtypes = [ctypes.c_void_p]
_CredFree.restype = None


class CredentialStore:
    """Read, write, and delete credentials in Windows Credential Manager."""

    def __init__(self, target_name: str = DEFAULT_TARGET_NAME) -> None:
        self.target_name = target_name

    def save(self, username: str, password: str) -> None:
        """Persist username and password encrypted under the user's Windows account."""
        if not username:
            raise ValueError("Username cannot be empty.")
        secret_bytes = password.encode("utf-16-le")
        blob = (ctypes.c_ubyte * len(secret_bytes)).from_buffer_copy(secret_bytes)

        cred = CREDENTIALW()
        cred.Flags = 0
        cred.Type = CRED_TYPE_GENERIC
        cred.TargetName = self.target_name
        cred.Comment = "Managed by WifiAutoLogin"
        cred.CredentialBlobSize = len(secret_bytes)
        cred.CredentialBlob = ctypes.cast(blob, ctypes.POINTER(ctypes.c_ubyte))
        cred.Persist = CRED_PERSIST_LOCAL_MACHINE
        cred.AttributeCount = 0
        cred.Attributes = None
        cred.TargetAlias = None
        cred.UserName = username

        if not _CredWriteW(ctypes.byref(cred), 0):
            err = ctypes.get_last_error()
            raise ctypes.WinError(err)

    def load(self) -> tuple[str, str] | None:
        """Load (username, password) from Windows Credential Manager, or None if absent."""
        cred_ptr = PCREDENTIALW()
        ok = _CredReadW(self.target_name, CRED_TYPE_GENERIC, 0, ctypes.byref(cred_ptr))
        if not ok:
            err = ctypes.get_last_error()
            if err == ERROR_NOT_FOUND:
                return None
            raise ctypes.WinError(err)

        try:
            cred = cred_ptr.contents
            username = cred.UserName or ""
            raw_bytes = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
            try:
                password = raw_bytes.decode("utf-16-le")
            except UnicodeDecodeError:
                password = raw_bytes.decode("utf-8", errors="replace")
            return username, password
        finally:
            _CredFree(cred_ptr)

    def delete(self) -> bool:
        """Delete the stored credential; returns True if deleted, False if missing."""
        ok = _CredDeleteW(self.target_name, CRED_TYPE_GENERIC, 0)
        if not ok:
            err = ctypes.get_last_error()
            if err == ERROR_NOT_FOUND:
                return False
            raise ctypes.WinError(err)
        return True
