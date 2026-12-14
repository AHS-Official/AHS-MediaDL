"""Presentation metadata for the existing settings sections."""

from __future__ import annotations
from .i18n import _

# Keep the six established settings areas in one small, testable definition.
# The actual settings values and callbacks remain owned by MainWindow.
SETTINGS_SECTIONS = (
    ("general", "preferences-system-symbolic", _('عام'), _('إشعارات التطبيق وتنبيهات النظام')),
    ("downloads", "folder-download-symbolic", _('التنزيلات'), _('مجلد الحفظ والصيغ والبيانات الوصفية')),
    ("quick", "media-playlist-consecutive-symbolic", _('التحميل السريع'), _('جودة الفيديو وصيغة الصوت الافتراضية')),
    ("playlist", "view-list-symbolic", _('قوائم التشغيل'), _('حدّ Mix وخيارات الترجمة الذكية')),
    ("tools", "applications-engineering-symbolic", _('الأدوات'), _('إصدارات yt-dlp وFFmpeg ومصادرها')),
    ("advanced", "preferences-system-symbolic", _('متقدم'), _('التزامن وعدد محاولات إعادة التنزيل')),
)
