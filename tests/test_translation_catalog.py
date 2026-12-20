import ast
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOCALE_DIR = PROJECT_ROOT / "utils" / "locales"
SOURCE_DIRS = ("core", "gui", "managers", "services", "utils")


def load_catalog(filename):
    path = LOCALE_DIR / filename
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for statement in tree.body:
        if not isinstance(statement, ast.Assign):
            continue
        if any(
            isinstance(target, ast.Name) and target.id == "STRINGS" for target in statement.targets
        ):
            return ast.literal_eval(statement.value)
    raise AssertionError(f"STRINGS dictionary not found in {path}")


def find_duplicate_keys(filename):
    path = LOCALE_DIR / filename
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for statement in tree.body:
        if not isinstance(statement, ast.Assign):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "STRINGS" for target in statement.targets
        ):
            continue
        seen = set()
        duplicates = set()
        for key in statement.value.keys:
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                if key.value in seen:
                    duplicates.add(key.value)
                seen.add(key.value)
        return duplicates
    raise AssertionError(f"STRINGS dictionary not found in {path}")


class TestTranslationCatalog(unittest.TestCase):
    def test_locale_catalogs_have_identical_keys(self):
        english = load_catalog("strings_en.py")
        arabic = load_catalog("strings_ar.py")
        self.assertEqual(set(english), set(arabic))

    def test_locale_catalogs_have_no_duplicate_keys(self):
        for filename in ("strings_en.py", "strings_ar.py"):
            with self.subTest(locale=filename):
                self.assertEqual(find_duplicate_keys(filename), set())

    def test_all_literal_translation_lookups_exist_in_both_catalogs(self):
        available = set(load_catalog("strings_en.py"))
        self.assertEqual(available, set(load_catalog("strings_ar.py")))
        missing = []
        for directory in SOURCE_DIRS:
            for path in (PROJECT_ROOT / directory).rglob("*.py"):
                if "__pycache__" in path.parts or directory == "tests":
                    continue
                if directory == "utils" and "locales" in path.parts:
                    continue
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for node in ast.walk(tree):
                    if not (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "tr"
                    ):
                        continue
                    if (
                        node.args
                        and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)
                    ):
                        key = node.args[0].value
                        if key not in available:
                            missing.append(f"{path.relative_to(PROJECT_ROOT)}:{node.lineno}: {key}")
        self.assertEqual(missing, [], "Missing translation keys:\n" + "\n".join(missing))

    def test_catalogs_do_not_keep_unreferenced_keys(self):
        available = set(load_catalog("strings_en.py"))
        referenced = set()
        for directory in SOURCE_DIRS:
            for path in (PROJECT_ROOT / directory).rglob("*.py"):
                if "__pycache__" in path.parts or directory == "tests":
                    continue
                if path.name in {"strings_en.py", "strings_ar.py"}:
                    continue
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.Constant)
                        and isinstance(node.value, str)
                        and node.value in available
                    ):
                        referenced.add(node.value)
        unused = available - referenced
        self.assertEqual(
            unused, set(), "Unreferenced translation keys:\n" + "\n".join(sorted(unused))
        )

    def test_binary_setup_statuses_are_localized(self):
        service_source = (PROJECT_ROOT / "services" / "binary_manager.py").read_text(
            encoding="utf-8"
        )
        worker_source = (PROJECT_ROOT / "gui" / "workers" / "binary_downloader.py").read_text(
            encoding="utf-8"
        )
        english = load_catalog("strings_en.py")
        arabic = load_catalog("strings_ar.py")

        localized_sources = {
            "setup_downloading_ytdlp": worker_source,
            "setup_downloading_ffmpeg": worker_source,
            "setup_extracting_ffmpeg": worker_source,
            "setup_download_progress": worker_source,
            "setup_cancelled": worker_source,
            "tools_version_not_installed": service_source,
            "tools_version_unknown": service_source,
        }
        for key, source in localized_sources.items():
            with self.subTest(key=key):
                self.assertIn(key, english)
                self.assertIn(key, arabic)
                self.assertIn(f'tr("{key}")', source)

        self.assertNotIn("Downloading yt-dlp.exe...", worker_source)
        self.assertNotIn("Downloading FFmpeg package...", worker_source)
        self.assertNotIn("Extracting FFmpeg & FFprobe...", worker_source)
        self.assertNotIn('return "Not Installed"', service_source)
        self.assertNotIn('return "Unknown"', service_source)

    def test_translation_format_placeholders_match_between_locales(self):
        from string import Formatter

        english = load_catalog("strings_en.py")
        arabic = load_catalog("strings_ar.py")
        for key in set(english) & set(arabic):
            with self.subTest(key=key):
                en_fields = {field for _, field, _, _ in Formatter().parse(english[key]) if field}
                ar_fields = {field for _, field, _, _ in Formatter().parse(arabic[key]) if field}
                self.assertEqual(en_fields, ar_fields)

    def test_translation_calls_do_not_embed_fallback_text(self):
        violations = []
        for directory in SOURCE_DIRS:
            for path in (PROJECT_ROOT / directory).rglob("*.py"):
                if "__pycache__" in path.parts or directory == "tests":
                    continue
                if directory == "utils" and "locales" in path.parts:
                    continue
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "tr"
                        and len(node.args) != 1
                    ):
                        violations.append(f"{path.relative_to(PROJECT_ROOT)}:{node.lineno}")
        self.assertEqual(
            violations, [], "Inline translation fallbacks remain:\n" + "\n".join(violations)
        )

    def test_ui_language_registry_matches_catalogs(self):
        path = LOCALE_DIR / "__init__.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        catalogs = None
        options = None
        for node in tree.body:
            if not isinstance(node, ast.Assign):
                continue
            names = {target.id for target in node.targets if isinstance(target, ast.Name)}
            if "LANGUAGE_CATALOGS" in names:
                catalogs = {key.value for key in node.value.keys if isinstance(key, ast.Constant)}
            if "UI_LANGUAGE_OPTIONS" in names:
                options = ast.literal_eval(node.value)
        self.assertIsNotNone(catalogs)
        self.assertIsNotNone(options)
        option_codes = {code for code, _ in options if code != "system"}
        self.assertEqual(option_codes, catalogs)
        label_keys = {label_key for _, label_key in options}
        available = set(load_catalog("strings_en.py"))
        self.assertTrue(label_keys.issubset(available))

    def test_runtime_language_switch_uses_registered_catalog(self):
        import utils.locales as locales

        previous_language = locales.lang
        try:
            locales.set_current_language("ar")
            self.assertEqual(locales.tr("add_new_download"), locales.LANGUAGE_CATALOGS["ar"]["add_new_download"])
            locales.set_current_language("en")
            self.assertEqual(locales.tr("add_new_download"), locales.LANGUAGE_CATALOGS["en"]["add_new_download"])
        finally:
            locales.set_current_language(previous_language)


if __name__ == "__main__":
    unittest.main()
