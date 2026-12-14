"""Small Adwaita-native styling layer for AHS-MediaDL's custom identity."""
from __future__ import annotations

from gi.repository import Gdk, Gtk


_PROVIDER: Gtk.CssProvider | None = None


_APP_CSS = """
.ahs-sidebar {
    background-color: @view_bg_color;
    min-width: 208px;
}
.ahs-sidebar-rtl {
    border-left: 1px solid @borders;
}
.ahs-sidebar-ltr {
    border-right: 1px solid @borders;
}
.ahs-sidebar-header {
    background-color: @view_bg_color;
}
.ahs-sidebar-header-rtl {
    border-left: 1px solid @borders;
}
.ahs-sidebar-header-ltr {
    border-right: 1px solid @borders;
}
.ahs-sidebar-header button {
    min-width: 38px;
    min-height: 38px;
    padding: 0 3px;
}
.ahs-content-header {
    background-color: @headerbar_bg_color;
}
.ahs-sidebar-brand {
    padding-bottom: 2px;
}
.ahs-sidebar-brand-title {
    font-weight: 700;
}
.ahs-sidebar-brand image.accent {
    color: #3584e4;
}
.ahs-sidebar-navigation {
    background: transparent;
    padding: 4px 7px;
}
.ahs-sidebar-navigation row {
    min-height: 40px;
    border-radius: 9px;
    margin: 2px 2px;
}
.ahs-sidebar-navigation row:selected {
    background-color: alpha(#3584e4, 0.16);
}
.ahs-sidebar-navigation row:selected label,
.ahs-sidebar-navigation row:selected image {
    color: #1c71d8;
}
@media (prefers-color-scheme: dark) {
    .ahs-sidebar-navigation row:selected label,
    .ahs-sidebar-navigation row:selected image {
        color: #78b7ff;
    }
}
.ahs-sidebar-navigation row:selected label {
    font-weight: 650;
}
.ahs-sidebar-add-button {
    min-height: 42px;
    border-radius: 10px;
    font-weight: 650;
}
.ahs-sidebar-action {
    border-radius: 9px;
}
.ahs-sidebar-action.active {
    background-color: alpha(#3584e4, 0.16);
}
.ahs-sidebar-action.active label,
.ahs-sidebar-action.active image {
    color: #1c71d8;
    font-weight: 650;
}
@media (prefers-color-scheme: dark) {
    .ahs-sidebar-action.active label,
    .ahs-sidebar-action.active image {
        color: #78b7ff;
    }
}
.ahs-main-content {
    background-color: @window_bg_color;
}
.ahs-page-heading {
    font-weight: 700;
}
.ahs-page-description {
    color: @dim_color;
}
.ahs-list-scroll {
    padding-bottom: 8px;
}
.ahs-download-row.card {
    padding: 3px 5px;
    border-radius: 12px;
}
.ahs-segmented {
    padding: 3px;
    border: 1px solid @borders;
    border-radius: 11px;
    background-color: @view_bg_color;
}
.ahs-segmented button {
    min-height: 36px;
    padding: 4px 10px;
    border-radius: 8px;
}
.ahs-segmented button:checked {
    background-color: #3584e4;
    color: #ffffff;
}
.ahs-segmented button:checked label,
.ahs-segmented button:checked image {
    color: #ffffff;
}
.ahs-input-card {
    padding: 10px;
    border: 1px solid @borders;
    border-radius: 12px;
    background-color: @view_bg_color;
}
.ahs-multi-url-scroll {
    border: 1px solid @borders;
    border-radius: 8px;
    background-color: @view_bg_color;
}
.ahs-result-card {
    padding: 12px;
    border-radius: 12px;
}
.ahs-result-thumbnail {
    border-radius: 9px;
}
.ahs-settings-home {
    background-color: transparent;
}
.ahs-settings-intro {
    padding-bottom: 2px;
}
button.ahs-settings-card {
    min-height: 104px;
    padding: 0;
    border-radius: 14px;
}
.ahs-settings-card-content {
    padding: 16px;
}
.ahs-settings-icon-well {
    min-width: 48px;
    min-height: 48px;
    border-radius: 12px;
    background-color: alpha(#3584e4, 0.13);
}
.ahs-settings-icon-well image {
    color: #1c71d8;
}
@media (prefers-color-scheme: dark) {
    .ahs-settings-icon-well image {
        color: #78b7ff;
    }
}
.ahs-settings-card-title {
    font-weight: 650;
}
.ahs-settings-card-subtitle {
}
.ahs-settings-reset-card {
    padding: 14px 16px;
    border: 1px solid @borders;
    border-radius: 12px;
    background-color: @view_bg_color;
}
.ahs-about-content {
    background-color: transparent;
}
.ahs-about-hero {
    padding: 8px 0 4px;
}
"""


def install_application_css() -> None:
    """Install the app's subtle blue Adwaita styling once per process."""
    global _PROVIDER
    if _PROVIDER is not None:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_string(_APP_CSS)
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _PROVIDER = provider
