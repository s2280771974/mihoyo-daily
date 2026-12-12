import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import local_vault as vault


@unittest.skipUnless(os.name == "nt", "Requires Windows DPAPI")
class LocalVaultTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "测试 目录" / "login.bin"
        self.fake = {"credential": "fake-value-for-unit-tests", "roles": ["角色", 1]}

    def test_roundtrip_replace_and_clear(self):
        self.assertIsNone(vault.load(self.path))
        vault.save(self.path, self.fake)
        self.assertNotIn(self.fake["credential"].encode(), self.path.read_bytes())
        self.assertEqual(vault.load(self.path), self.fake)
        vault.save(self.path, {"second": True})
        self.assertEqual(vault.load(self.path), {"second": True})
        vault.clear(self.path)
        vault.clear(self.path)
        self.assertIsNone(vault.load(self.path))

    def test_tampering_and_plaintext_are_rejected(self):
        vault.save(self.path, self.fake)
        damaged = bytearray(self.path.read_bytes())
        damaged[-1] ^= 0x40
        for raw in (damaged, b"", b'{"credential":"fake-value-for-unit-tests"}'):
            self.path.write_bytes(raw)
            with self.assertRaises(vault.VaultError) as caught:
                vault.load(self.path)
            self.assertNotIn(self.fake["credential"], str(caught.exception))
            self.assertEqual(self.path.read_bytes(), raw)

    def test_failed_replace_preserves_old_data_and_removes_temp_file(self):
        vault.save(self.path, self.fake)
        failure = PermissionError(self.fake["credential"])
        with patch("local_vault.os.replace", side_effect=failure):
            with self.assertRaises(vault.VaultError) as caught:
                vault.save(self.path, {"second": True})
        self.assertNotIn(self.fake["credential"], str(caught.exception))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(vault.load(self.path), self.fake)

    def test_invalid_payload_not_written(self):
        for obj in ([self.fake], {"bad": object()}, {"bad": float("nan")}):
            with self.assertRaises(vault.VaultError):
                vault.save(self.path, obj)
            self.assertFalse(self.path.exists())

    def test_encryption_failure_never_writes_plaintext(self):
        with patch("local_vault._dpapi", side_effect=OSError("test failure")):
            with self.assertRaises(vault.VaultError):
                vault.save(self.path, self.fake)
        self.assertFalse(self.path.parent.exists())


if __name__ == "__main__":
    unittest.main()
