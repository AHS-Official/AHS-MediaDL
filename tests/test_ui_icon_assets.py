import ast
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EMOJI_PATTERN = re.compile(r"[\u2300-\u23FF\u2600-\u27BF\U0001F000-\U0001FAFF]")
DOWNLOAD_ACTION_LABEL_KEYS = (
    "add_dialog_paste_button",
    "add_dialog_quick_video_action",
    "add_dialog_quick_audio_action",
)
ICON_ASSETS = (
    "clipboard.svg",
    "search-lens.svg",
    "settings.svg",
    "folder-open.svg",
    "file-text.svg",
    "info.svg",
)


def load_locale_strings(filename):
    path = PROJECT_ROOT / "utils" / "locales" / filename
    module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for statement in module.body:
        if not isinstance(statement, ast.Assign):
            continue
        if any(
            isinstance(target, ast.Name) and target.id == "STRINGS" for target in statement.targets
        ):
            return ast.literal_eval(statement.value)
    raise AssertionError(f"STRINGS dictionary not found in {path}")


class TestUiIconAssets(unittest.TestCase):
    def test_download_action_labels_do_not_contain_presentation_emoji(self):
        for locale in ("strings_en.py", "strings_ar.py"):
            strings = load_locale_strings(locale)
            for key in DOWNLOAD_ACTION_LABEL_KEYS:
                with self.subTest(locale=locale, key=key):
                    self.assertIn(key, strings)
                    self.assertIsNone(EMOJI_PATTERN.search(strings[key]))

    def test_quick_action_and_browse_icons_are_valid_svg_assets(self):
        for filename in ICON_ASSETS:
            path = PROJECT_ROOT / "assets" / "icons" / filename
            with self.subTest(icon=filename):
                self.assertTrue(path.is_file(), f"Missing icon: {path}")
                root = ET.parse(path).getroot()
                self.assertTrue(root.tag.endswith("svg"))
                self.assertIn("currentColor", path.read_text(encoding="utf-8"))

    def test_application_brand_icon_uses_the_original_recolorable_svg(self):
        path = PROJECT_ROOT / "assets" / "Icon.svg"
        self.assertTrue(path.is_file(), f"Missing application icon: {path}")
        root = ET.parse(path).getroot()
        gradient_ids = {
            element.get("id")
            for element in root.iter()
            if element.tag.endswith("linearGradient")
        }
        self.assertTrue({"bgGrad", "fgGrad", "rimGrad"}.issubset(gradient_ids))
        background = next(
            element for element in root.iter()
            if element.tag.endswith("linearGradient") and element.get("id") == "bgGrad"
        )
        self.assertGreaterEqual(
            sum(1 for element in background if element.tag.endswith("stop")),
            4,
        )


if __name__ == "__main__":
    unittest.main()
