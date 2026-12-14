from __future__ import annotations

import unittest

from ahs_mediadl.ui.view_stack import set_stack_page_visible


class FakeViewStackPage:
    def __init__(self):
        self.visible = True

    def set_visible(self, visible):
        self.visible = bool(visible)


class FakeViewStack:
    def __init__(self, child, page):
        self.child = child
        self.page = page

    def get_page(self, child):
        if child is not self.child:
            return None
        return self.page


class ViewStackHelpersTests(unittest.TestCase):
    def test_toggles_the_stack_page_instead_of_the_child_widget(self):
        child = object()
        page = FakeViewStackPage()
        stack = FakeViewStack(child, page)

        set_stack_page_visible(stack, child, False)
        self.assertFalse(page.visible)

        set_stack_page_visible(stack, child, True)
        self.assertTrue(page.visible)

    def test_rejects_a_widget_that_is_not_in_the_stack(self):
        stack = FakeViewStack(object(), FakeViewStackPage())

        with self.assertRaises(ValueError):
            set_stack_page_visible(stack, object(), False)


if __name__ == "__main__":
    unittest.main()
