"""Tests that do not require a GTK display or desktop runtime."""

import unittest

import ahs_mediadl
from ahs_mediadl.constants import APP_ID, DEFAULT_DIR, CONFIG_FILE, HISTORY_FILE
from ahs_mediadl.utils import format_views, human_size, lang_display_name


class PackageBasicsTests(unittest.TestCase):
    def test_package_import_has_no_application_side_effect(self):
        self.assertEqual(ahs_mediadl.__version__, "1.0.0")

    def test_existing_application_identity_and_storage_paths_are_preserved(self):
        self.assertEqual(APP_ID, "com.ahs.MediaDL")
        self.assertTrue(DEFAULT_DIR.endswith("/Downloads/AHS-MediaDL"))
        self.assertTrue(CONFIG_FILE.endswith("/.config/ahs-mediadl/config.json"))
        self.assertTrue(HISTORY_FILE.endswith("/.config/ahs-mediadl/history.json"))

    def test_existing_formatting_helpers_keep_their_behavior(self):
        self.assertEqual(human_size(0), "?")
        self.assertEqual(human_size(1024), "1.0 KB")
        self.assertEqual(format_views(1000), "1.0K")
        self.assertEqual(lang_display_name("en"), "الإنجليزية")


if __name__ == "__main__":
    unittest.main()
