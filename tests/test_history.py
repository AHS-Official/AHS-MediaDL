import os
import pytest
from unittest.mock import patch
from managers.history_manager import HistoryManager

@pytest.fixture(autouse=True)
def setup_teardown(tmp_path):
    yield

@patch('managers.history_manager.get_data_path')
def test_history_add_and_load(mock_get_path, tmp_path):
    # تجهيز بيئة مؤقتة
    mock_get_path.return_value = str(tmp_path)
    hm = HistoryManager()
    
    # إضافة عنصر
    hm.add_to_history("Test Video", "10:00", "50 MB", "http://youtube.com/test", "video")
    
    # قراءته
    history = hm.load_history()
    assert len(history) == 1
    assert history[0]['title'] == "Test Video"
    assert history[0]['size'] == "50 MB"

@patch('managers.history_manager.get_data_path')
def test_history_remove(mock_get_path, tmp_path):
    mock_get_path.return_value = str(tmp_path)
    hm = HistoryManager()
    
    hm.add_to_history("Video 1", "05:00", "10 MB", "url1", "video")
    hm.add_to_history("Video 2", "15:00", "20 MB", "url2", "audio")
    
    history = hm.load_history()
    assert len(history) == 2
    
    # حذف العنصر الأول
    hm.remove_entries([history[0]])
    history_after = hm.load_history()
    
    assert len(history_after) == 1
    assert history_after[0]['title'] == "Video 1" # الفيديو الأول فضل