import os
import pytest
from unittest.mock import patch
from managers.settings_manager import SettingsManager
from PyQt6.QtCore import QCoreApplication

@pytest.fixture(autouse=True)
def setup_teardown(tmp_path):
    # تجهيز بيئة اختبار مؤقتة عشان منلمسش ملفاتك الحقيقية
    SettingsManager._instance = None
    SettingsManager._initialized = False
    yield
    SettingsManager._instance = None
    SettingsManager._initialized = False

@patch('managers.settings_manager.get_data_path')
def test_settings_defaults(mock_get_path, tmp_path):
    mock_get_path.return_value = str(tmp_path / "settings.json")
    app = QCoreApplication([])
    mgr = SettingsManager()
    
    # التأكد من القيم الافتراضية
    assert mgr.get("theme") == "auto"
    assert mgr.get("language") == "system"
    assert mgr.get("concurrent_type") == "3"

@patch('managers.settings_manager.get_data_path')
def test_settings_save_and_load(mock_get_path, tmp_path):
    mock_get_path.return_value = str(tmp_path / "settings.json")
    app = QCoreApplication([])
    mgr = SettingsManager()
    
    # تغيير وحفظ
    mgr.set("theme", "dark")
    mgr.set("custom_concurrent_value", 5)
    
    # إنشاء نسخة جديدة وقراءة نفس الملف
    SettingsManager._instance = None
    SettingsManager._initialized = False
    mgr2 = SettingsManager()
    
    assert mgr2.get("theme") == "dark"
    assert mgr2.get("custom_concurrent_value") == 5