"""Language switching helpers are independent from the GTK display."""

import ast
import pathlib
import unittest

from ahs_mediadl.ui.i18n import _, _EN, get_language, is_rtl, set_language, start_alignment
from ahs_mediadl.utils import human_time_ago


class InternationalizationTests(unittest.TestCase):
    def tearDown(self):
        set_language("ar")

    def test_arabic_is_the_default_fallback(self):
        set_language("ar")
        self.assertEqual(get_language(), "ar")
        self.assertEqual(_("التنزيلات"), "التنزيلات")
        self.assertTrue(is_rtl())
        self.assertEqual(start_alignment(), 1.0)

    def test_english_translates_navigation_and_changes_direction(self):
        set_language("en")
        self.assertEqual(_("التنزيلات"), "Downloads")
        self.assertEqual(_("الإعدادات"), "Settings")
        self.assertFalse(is_rtl())
        self.assertEqual(start_alignment(), 0.0)

    def test_relative_time_is_natural_in_english(self):
        import unittest.mock

        set_language("en")
        with unittest.mock.patch("ahs_mediadl.utils.time.time", return_value=10_000):
            self.assertEqual(human_time_ago(10_000 - 10), "Just now")
            self.assertEqual(human_time_ago(10_000 - 5 * 60), "5 minutes ago")
            self.assertEqual(human_time_ago(10_000 - 60 * 60), "1 hour ago")
            self.assertEqual(human_time_ago(10_000 - 2 * 86400), "2 days ago")

    def test_unknown_languages_fall_back_to_arabic(self):
        self.assertEqual(set_language("fr"), "ar")
        self.assertEqual(_("السجل"), "السجل")

    def test_callback_arguments_do_not_shadow_translation_helper(self):
        package_root = pathlib.Path(__file__).parents[1] / "src" / "ahs_mediadl"
        shadowed_scopes = []

        for path in package_root.rglob("*.py"):
            if path.name == "i18n.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                    arguments = (
                        *node.args.posonlyargs,
                        *node.args.args,
                        *node.args.kwonlyargs,
                    )
                    binds_translation_name = any(arg.arg == "_" for arg in arguments)
                    binds_translation_name = binds_translation_name or (
                        node.args.vararg is not None and node.args.vararg.arg == "_"
                    ) or (node.args.kwarg is not None and node.args.kwarg.arg == "_")
                    if not binds_translation_name:
                        continue

                    # Ignore nested scopes: each function/lambda has its own
                    # parameter namespace. The callback itself is the scope
                    # whose arguments could replace the imported translator.
                    body = node.body if isinstance(node, ast.Lambda) else node.body
                    pending = list(body) if isinstance(body, list) else [body]
                    has_translation_call = False
                    while pending:
                        child = pending.pop()
                        if child is not node and isinstance(
                            child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
                        ):
                            continue
                        if (
                            isinstance(child, ast.Call)
                            and isinstance(child.func, ast.Name)
                            and child.func.id == "_"
                        ):
                            has_translation_call = True
                            break
                        pending.extend(ast.iter_child_nodes(child))

                    if has_translation_call:
                        shadowed_scopes.append(f"{path.relative_to(package_root)}:{node.lineno}")

        self.assertEqual(shadowed_scopes, [])

    def test_all_wrapped_arabic_ui_strings_have_english_translations(self):
        package_root = pathlib.Path(__file__).parents[1] / "src" / "ahs_mediadl"
        missing = set()
        for path in package_root.rglob("*.py"):
            if path.name == "i18n.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "_"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)
                ):
                    source_text = node.args[0].value
                    if any("\u0600" <= char <= "\u06ff" for char in source_text):
                        if source_text not in _EN:
                            missing.add(source_text)
        self.assertEqual(missing, set())


if __name__ == "__main__":
    unittest.main()
