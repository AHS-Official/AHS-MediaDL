"""Helpers for controlling Adw.ViewStack page visibility."""
from __future__ import annotations

from typing import Any


def set_stack_page_visible(stack: Any, child: Any, visible: bool) -> None:
    """Show or hide a page in an Adw.ViewStack.

    Adw.ViewStackPage visibility is independent of GtkWidget visibility on the
    child widget. Changing only ``child.set_visible()`` hides its contents but
    leaves its tab in an Adw.ViewSwitcher.
    """
    page = stack.get_page(child)
    if page is None:
        raise ValueError("The widget is not a page in this Adw.ViewStack")
    page.set_visible(bool(visible))
