"""Tests for Windows Credential Manager wrapper (mocked Win32 API + live integration)."""

from __future__ import annotations

import ctypes
import sys
from unittest.mock import patch

import pytest

from agent import credentials
from agent.credentials import CREDENTIALW, CredentialStore


def test_empty_username_rejected() -> None:
    store = CredentialStore(target_name="WifiAutoLogin/__pytest_temp__")
    with pytest.raises(ValueError):
        store.save("", "secret")


def test_mocked_credential_save_load_delete() -> None:
    saved_records: dict[str, tuple[str, bytes]] = {}
    keepalive: list[object] = []

    def fake_write(cred_ptr, _flags: int) -> int:
        cred = cred_ptr._obj
        blob = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
        saved_records[cred.TargetName] = (cred.UserName, blob)
        return 1

    def fake_read(target: str, _ctype: int, _flags: int, out_ptr) -> int:
        if target not in saved_records:
            ctypes.set_last_error(credentials.ERROR_NOT_FOUND)
            return 0
        user, blob = saved_records[target]
        buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        rec = CREDENTIALW()
        rec.UserName = user
        rec.CredentialBlobSize = len(blob)
        rec.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
        rec_ptr = ctypes.pointer(rec)
        keepalive.extend([buf, rec, rec_ptr])
        out = ctypes.cast(out_ptr, ctypes.POINTER(credentials.PCREDENTIALW))
        out[0] = rec_ptr
        return 1

    def fake_delete(target: str, _ctype: int, _flags: int) -> int:
        if target not in saved_records:
            ctypes.set_last_error(credentials.ERROR_NOT_FOUND)
            return 0
        del saved_records[target]
        return 1

    with (
        patch.object(credentials, "_CredWriteW", side_effect=fake_write),
        patch.object(credentials, "_CredReadW", side_effect=fake_read),
        patch.object(credentials, "_CredDeleteW", side_effect=fake_delete),
        patch.object(credentials, "_CredFree"),
    ):
        store = CredentialStore(target_name="WifiAutoLogin/__mock_test__")
        assert store.load() is None
        store.save("student1", "P@ssw0rd!123")
        assert store.load() == ("student1", "P@ssw0rd!123")
        assert store.delete() is True
        assert store.load() is None
        assert store.delete() is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Credential Manager test")
def test_credential_round_trip() -> None:
    store = CredentialStore(target_name="WifiAutoLogin/__pytest_temp__")
    store.delete()
    assert store.load() is None

    try:
        store.save("test_user", "P@ssw0rd!123")
        loaded = store.load()
        assert loaded == ("test_user", "P@ssw0rd!123")
        assert store.delete() is True
        assert store.load() is None
        assert store.delete() is False
    finally:
        store.delete()
