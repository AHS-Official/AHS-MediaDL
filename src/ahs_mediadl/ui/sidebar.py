"""Main navigation sidebar for the AHS-MediaDL desktop window."""
from __future__ import annotations
from .i18n import _, align_label, is_rtl

from collections.abc import Callable

from gi.repository import Gtk


SIDEBAR_WIDTH = 208


class MainSidebar(Gtk.Box):
    """A compact RTL-friendly sidebar for the main application sections."""

    def __init__(
        self,
        on_page_selected: Callable[[str], None],
        on_add: Callable[[], None],
        on_settings: Callable[[], None],
        on_about: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_size_request(SIDEBAR_WIDTH, -1)
        self.set_hexpand(False)
        self.add_css_class("ahs-sidebar")
        direction = Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR
        self.set_direction(direction)
        self.add_css_class("ahs-sidebar-rtl" if is_rtl() else "ahs-sidebar-ltr")
        self._on_page_selected = on_page_selected
        self._rows: dict[str, Gtk.ListBoxRow] = {}
        self._action_buttons: dict[str, Gtk.Button] = {}
        self._selecting_programmatically = False

        add_button = Gtk.Button()
        add_button.add_css_class("suggested-action")
        add_button.add_css_class("ahs-sidebar-add-button")
        add_button.set_halign(Gtk.Align.FILL)
        add_button.set_margin_start(10)
        add_button.set_margin_end(10)
        add_button.set_margin_top(12)
        add_button.set_margin_bottom(8)
        add_button.set_tooltip_text(_('إضافة تحميل جديد (Ctrl+N)'))
        add_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        add_content.set_direction(direction)
        add_content.set_margin_top(7)
        add_content.set_margin_bottom(7)
        add_content.set_margin_start(8)
        add_content.set_margin_end(8)
        add_icon = Gtk.Image.new_from_icon_name("list-add-symbolic")
        add_icon.set_pixel_size(18)
        add_content.append(add_icon)
        add_label = Gtk.Label(label=_('إضافة تحميل جديد'))
        add_label.set_hexpand(True)
        add_label.set_xalign(0.5)
        add_content.append(add_label)
        add_button.set_child(add_content)
        add_button.connect("clicked", lambda *_: on_add())
        self.append(add_button)

        add_separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        add_separator.set_margin_start(12)
        add_separator.set_margin_end(12)
        add_separator.set_margin_bottom(6)
        add_separator.add_css_class("ahs-sidebar-add-separator")
        self.append(add_separator)

        self.navigation = Gtk.ListBox()
        self.navigation.set_direction(direction)
        self.navigation.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.navigation.add_css_class("navigation-sidebar")
        self.navigation.add_css_class("ahs-sidebar-navigation")
        self.navigation.connect("row-selected", self._on_row_selected)
        self.append(self.navigation)

        for page, title, icon_name in (
            ("downloads", _('التنزيلات'), "folder-download-symbolic"),
            ("history", _('السجل'), "document-open-recent-symbolic"),
        ):
            row = self._make_navigation_row(page, title, icon_name)
            self.navigation.append(row)
            self._rows[page] = row

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        self.append(spacer)

        separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        separator.set_margin_start(12)
        separator.set_margin_end(12)
        self.append(separator)

        settings_button = self._make_action_button(
            "preferences-system-symbolic", _('الإعدادات'), on_settings
        )
        about_button = self._make_action_button(
            "help-about-symbolic", _('حول التطبيق'), on_about
        )
        self._action_buttons["settings"] = settings_button
        self._action_buttons["about"] = about_button
        self.append(settings_button)
        self.append(about_button)

        self.set_active_page("downloads")

    def _make_navigation_row(self, page: str, title: str, icon_name: str) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.set_name(f"ahs-nav-{page}")
        row.set_activatable(True)
        row.set_selectable(True)
        row.add_css_class("ahs-sidebar-row")

        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        content.set_direction(Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR)
        content.set_margin_top(7)
        content.set_margin_bottom(7)
        content.set_margin_start(10)
        content.set_margin_end(10)

        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(18)
        content.append(icon)

        label = Gtk.Label(label=title)
        label.set_hexpand(True)
        align_label(label)
        label.set_halign(Gtk.Align.START)
        content.append(label)

        row.set_child(content)
        return row

    @staticmethod
    def _make_action_button(icon_name: str, title: str, callback: Callable[[], None]) -> Gtk.Button:
        button = Gtk.Button()
        button.add_css_class("flat")
        button.add_css_class("ahs-sidebar-action")
        button.set_halign(Gtk.Align.FILL)
        button.set_margin_start(8)
        button.set_margin_end(8)
        button.set_margin_top(2)
        button.set_margin_bottom(2)
        button.set_tooltip_text(title)

        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        content.set_direction(Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR)
        content.set_margin_top(5)
        content.set_margin_bottom(5)
        content.set_margin_start(8)
        content.set_margin_end(8)
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(18)
        content.append(icon)
        label = Gtk.Label(label=title)
        align_label(label)
        label.set_halign(Gtk.Align.START)
        content.append(label)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        content.append(spacer)
        button.set_child(content)
        button.connect("clicked", lambda *_: callback())
        return button

    def _on_row_selected(self, _list_box: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._selecting_programmatically or row is None:
            return
        page = row.get_name().removeprefix("ahs-nav-")
        if page in self._rows:
            self._on_page_selected(page)

    def set_active_page(self, page: str) -> None:
        row = self._rows.get(page)
        selected = self.navigation.get_selected_row()
        self._selecting_programmatically = True
        try:
            if row is not None:
                if selected is None or selected.get_name() != row.get_name():
                    self.navigation.select_row(row)
            else:
                self.navigation.unselect_all()
        finally:
            self._selecting_programmatically = False

        for name, button in self._action_buttons.items():
            if name == page:
                button.add_css_class("active")
            else:
                button.remove_css_class("active")
