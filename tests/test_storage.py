"""Persistence compatibility, migration, and atomic-write tests."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from ahs_mediadl.storage.atomic_json import atomic_write_json
from ahs_mediadl.storage.config_store import ConfigStore
from ahs_mediadl.storage.history_store import HistoryStore
from ahs_mediadl.storage.migrations import (
    StorageWriteBlockedError, UnsupportedSchemaVersionError,
)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

    def path(self, name):
        return os.path.join(self.temp_dir.name, name)

    def write_json(self, path, payload):
        with open(path, "w", encoding="utf-8") as stream:
            json.dump(payload, stream)

    def read_json(self, path):
        with open(path, "r", encoding="utf-8") as stream:
            return json.load(stream)

    def test_legacy_config_is_read_and_saved_as_v1_envelope(self):
        path = self.path("config.json")
        legacy = {"download_dir": "/tmp/AHS-MediaDL", "theme": "dark"}
        self.write_json(path, legacy)
        store = ConfigStore(path)

        self.assertEqual(store.load(), legacy)
        store.save(legacy)
        saved = self.read_json(path)
        self.assertEqual(saved["schema_version"], 1)
        self.assertEqual(saved["data"], legacy)
        self.assertEqual(store.load(), legacy)

    def test_missing_config_returns_empty_dictionary(self):
        self.assertEqual(ConfigStore(self.path("missing.json")).load(), {})

    def test_malformed_config_retains_tolerant_default_behavior(self):
        path = self.path("broken-config.json")
        with open(path, "w", encoding="utf-8") as stream:
            stream.write("{broken")
        self.assertEqual(ConfigStore(path).load(), {})

    def test_future_config_schema_is_not_overwritten_or_silently_reset(self):
        path = self.path("future-config.json")
        self.write_json(path, {"schema_version": 99, "data": {"x": 1}})
        with self.assertRaises(UnsupportedSchemaVersionError):
            ConfigStore(path).load()
        self.assertEqual(self.read_json(path)["schema_version"], 99)

    def test_legacy_history_is_read_and_saved_as_v1_envelope(self):
        path = self.path("history.json")
        legacy = [{"id": "one", "url": "https://example.invalid", "status": "completed"}]
        self.write_json(path, legacy)
        store = HistoryStore(path)

        self.assertEqual(store.load(), legacy)
        store.save(legacy)
        saved = self.read_json(path)
        self.assertEqual(saved["schema_version"], 1)
        self.assertEqual(saved["items"], legacy)
        self.assertEqual(store.load(), legacy)

    def test_history_keeps_existing_cancel_requested_filter(self):
        path = self.path("history-clean.json")
        store = HistoryStore(path)
        store.save([{"id": "one", "cancel_requested": True, "status": "queued"}])
        self.assertEqual(store.load(), [{"id": "one", "status": "queued"}])

    def test_history_preserves_unknown_fields(self):
        path = self.path("history-extra.json")
        original = [{"id": "one", "new_field": {"value": 7}}]
        self.write_json(path, original)
        store = HistoryStore(path)
        self.assertEqual(store.load(), original)
        store.save(store.load())
        self.assertEqual(store.load(), original)

    def test_future_history_schema_is_not_overwritten(self):
        path = self.path("future-history.json")
        self.write_json(path, {"schema_version": 88, "items": []})
        with self.assertRaises(UnsupportedSchemaVersionError):
            HistoryStore(path).load()
        self.assertEqual(self.read_json(path)["schema_version"], 88)


    def test_malformed_config_is_preserved_and_blocks_overwrite(self):
        path = self.path("broken-config-preserved.json")
        original = b"{broken"
        with open(path, "wb") as stream:
            stream.write(original)
        store = ConfigStore(path)

        self.assertEqual(store.load(), {})
        self.assertIsNotNone(store.load_error)
        with self.assertRaises(StorageWriteBlockedError):
            store.save({"download_dir": "/tmp/new"})
        with open(path, "rb") as stream:
            self.assertEqual(stream.read(), original)

    def test_non_utf8_config_is_preserved_and_blocks_overwrite(self):
        path = self.path("non-utf8-config.json")
        original = b"\xff\xfe\xfa"
        with open(path, "wb") as stream:
            stream.write(original)
        store = ConfigStore(path)

        self.assertEqual(store.load(), {})
        self.assertIsNotNone(store.load_error)
        with self.assertRaises(StorageWriteBlockedError):
            store.save({"theme": "dark"})
        with open(path, "rb") as stream:
            self.assertEqual(stream.read(), original)

    def test_malformed_history_is_preserved_and_blocks_overwrite(self):
        path = self.path("broken-history-preserved.json")
        original = b"{broken"
        with open(path, "wb") as stream:
            stream.write(original)
        store = HistoryStore(path)

        self.assertEqual(store.load(), [])
        self.assertIsNotNone(store.load_error)
        with self.assertRaises(StorageWriteBlockedError):
            store.save([{"id": "new", "status": "completed"}])
        with open(path, "rb") as stream:
            self.assertEqual(stream.read(), original)

    def test_future_schema_blocks_subsequent_overwrite(self):
        path = self.path("future-config-protected.json")
        self.write_json(path, {"schema_version": 99, "data": {"x": 1}})
        store = ConfigStore(path)
        with self.assertRaises(UnsupportedSchemaVersionError):
            store.load()
        with self.assertRaises(StorageWriteBlockedError):
            store.save({"x": 2})
        self.assertEqual(self.read_json(path)["schema_version"], 99)

    def test_future_history_schema_blocks_subsequent_overwrite(self):
        path = self.path("future-history-protected.json")
        self.write_json(path, {"schema_version": 88, "items": []})
        store = HistoryStore(path)
        with self.assertRaises(UnsupportedSchemaVersionError):
            store.load()
        with self.assertRaises(StorageWriteBlockedError):
            store.save([{"id": "new", "status": "completed"}])
        self.assertEqual(self.read_json(path)["schema_version"], 88)

    def test_atomic_write_failure_leaves_previous_file_unchanged(self):
        path = self.path("atomic.json")
        with open(path, "w", encoding="utf-8") as stream:
            stream.write('{"old": true}\n')
        with open(path, "rb") as stream:
            original = stream.read()

        with patch("ahs_mediadl.storage.atomic_json.os.replace", side_effect=OSError("simulated failure")):
            with self.assertRaises(OSError):
                atomic_write_json(path, {"new": True})

        with open(path, "rb") as stream:
            self.assertEqual(stream.read(), original)
        self.assertEqual(os.listdir(self.temp_dir.name), ["atomic.json"])


if __name__ == "__main__":
    unittest.main()
