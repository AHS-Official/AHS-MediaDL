import ast
import re
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
STATUS_EMOJI_PATTERN = re.compile(r"[\u2300-\u23FF\u2600-\u27BF\U0001F000-\U0001FAFF]")
LOCALE_FILES = ("strings_en.py", "strings_ar.py")


def load_locale_strings(filename):
    """Read the locale dictionary without importing the application package."""
    path = PROJECT_ROOT / "utils" / "locales" / filename
    module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    for statement in module.body:
        if not isinstance(statement, ast.Assign):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "STRINGS"
            for target in statement.targets
        ):
            continue
        return ast.literal_eval(statement.value)

    raise AssertionError(f"STRINGS dictionary not found in {path}")


class TestStatusTranslations(unittest.TestCase):
    def test_status_messages_do_not_contain_presentation_emoji(self):
        for filename in LOCALE_FILES:
            strings = load_locale_strings(filename)
            status_messages = {
                key: value
                for key, value in strings.items()
                if key.startswith("status_") and isinstance(value, str)
            }

            with self.subTest(locale=filename):
                self.assertTrue(status_messages, "No status messages found")
                for key, value in status_messages.items():
                    with self.subTest(key=key):
                        self.assertIsNone(STATUS_EMOJI_PATTERN.search(value))

    def test_setup_messages_do_not_contain_presentation_emoji(self):
        presentation_keys = (
            "setup_complete",
            "setup_failed",
            "setup_downloading_ytdlp",
            "setup_downloading_ffmpeg",
            "setup_extracting_ffmpeg",
            "setup_download_progress",
            "setup_cancelled",
        )
        for filename in LOCALE_FILES:
            strings = load_locale_strings(filename)
            with self.subTest(locale=filename):
                for key in presentation_keys:
                    with self.subTest(key=key):
                        self.assertIn(key, strings)
                        self.assertIsNone(STATUS_EMOJI_PATTERN.search(strings[key]))


if __name__ == "__main__":
    unittest.main()
