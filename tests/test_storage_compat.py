"""Compatibility tests for storage functions used by legacy_app.py."""

import tempfile
import unittest
from unittest.mock import patch

from ahs_mediadl.storage.config_store import ConfigStore
from ahs_mediadl.storage.history_store import HistoryStore
from ahs_mediadl.storage import json_store


class StorageCompatibilityTests(unittest.TestCase):
    def test_legacy_function_names_keep_plain_dict_and_list_api(self):
        with tempfile.TemporaryDirectory() as directory:
            config = ConfigStore(f"{directory}/config.json")
            history = HistoryStore(f"{directory}/history.json")
            with patch.object(json_store, "_CONFIG_STORE", config), patch.object(
                json_store, "_HISTORY_STORE", history
            ):
                config_data = {"download_dir": f"{directory}/Downloads"}
                history_data = [{"id": "task-1", "status": "completed"}]

                json_store.save_config(config_data)
                json_store.save_history(history_data)

                self.assertEqual(json_store.load_config(), config_data)
                self.assertEqual(json_store.load_history(), history_data)


if __name__ == "__main__":
    unittest.main()
