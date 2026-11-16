import logging
import tempfile
import unittest
from logging.handlers import RotatingFileHandler
from pathlib import Path
from unittest.mock import patch

from app.logging_config import configure_logging
from utils.logger import logger as application_logger


class TestLoggingConfiguration(unittest.TestCase):
    def setUp(self):
        self.root_logger = logging.getLogger()
        self.original_handlers = list(self.root_logger.handlers)
        self.original_level = self.root_logger.level
        self.original_configured = getattr(self.root_logger, "_ahsd_logging_configured", None)
        self.original_log_file = getattr(self.root_logger, "_ahsd_log_file", None)
        for handler in list(self.root_logger.handlers):
            if getattr(handler, "_ahsd_managed_handler", False):
                self.root_logger.removeHandler(handler)
        for attribute in ("_ahsd_logging_configured", "_ahsd_log_file"):
            if hasattr(self.root_logger, attribute):
                delattr(self.root_logger, attribute)

    def tearDown(self):
        original_handler_ids = {id(handler) for handler in self.original_handlers}
        for handler in list(self.root_logger.handlers):
            if getattr(handler, "_ahsd_managed_handler", False):
                self.root_logger.removeHandler(handler)
                if id(handler) not in original_handler_ids:
                    handler.close()
        self.root_logger.handlers[:] = self.original_handlers
        self.root_logger.setLevel(self.original_level)
        if self.original_configured is not None:
            self.root_logger._ahsd_logging_configured = self.original_configured
        elif hasattr(self.root_logger, "_ahsd_logging_configured"):
            delattr(self.root_logger, "_ahsd_logging_configured")
        if self.original_log_file is not None:
            self.root_logger._ahsd_log_file = self.original_log_file
        elif hasattr(self.root_logger, "_ahsd_log_file"):
            delattr(self.root_logger, "_ahsd_log_file")

    def test_configuration_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            expected_path = Path(directory) / "app_errors.log"
            first_path = configure_logging(directory)
            second_path = configure_logging(directory)

            managed_handlers = [
                handler
                for handler in self.root_logger.handlers
                if getattr(handler, "_ahsd_managed_handler", False)
            ]
            file_handlers = [
                handler for handler in managed_handlers if isinstance(handler, RotatingFileHandler)
            ]
            stream_handlers = [
                handler
                for handler in managed_handlers
                if isinstance(handler, logging.StreamHandler)
                and not isinstance(handler, RotatingFileHandler)
            ]

            self.assertEqual(first_path, expected_path)
            self.assertEqual(second_path, expected_path)
            self.assertEqual(len(file_handlers), 1)
            self.assertEqual(len(stream_handlers), 1)

    def test_records_from_application_loggers_are_written_once(self):
        with tempfile.TemporaryDirectory() as directory:
            log_file = configure_logging(directory)
            self.assertIsNotNone(log_file)

            application_logger.warning("centralized-app-log-check")
            logging.getLogger("ahsd.audit").warning("centralized-root-log-check")
            for handler in self.root_logger.handlers:
                if getattr(handler, "_ahsd_managed_handler", False):
                    handler.flush()

            contents = log_file.read_text(encoding="utf-8")
            self.assertEqual(contents.count("centralized-app-log-check"), 1)
            self.assertEqual(contents.count("centralized-root-log-check"), 1)

    def test_file_handler_failure_keeps_console_logging_available(self):
        with tempfile.TemporaryDirectory() as directory:
            invalid_directory = Path(directory) / "not-a-directory"
            invalid_directory.write_text("occupied", encoding="utf-8")

            log_file = configure_logging(invalid_directory)

            managed_handlers = [
                handler
                for handler in self.root_logger.handlers
                if getattr(handler, "_ahsd_managed_handler", False)
            ]
            file_handlers = [
                handler for handler in managed_handlers if isinstance(handler, RotatingFileHandler)
            ]
            stream_handlers = [
                handler
                for handler in managed_handlers
                if isinstance(handler, logging.StreamHandler)
                and not isinstance(handler, RotatingFileHandler)
            ]

            self.assertIsNone(log_file)
            self.assertEqual(file_handlers, [])
            self.assertEqual(len(stream_handlers), 1)

    def test_main_uses_central_configuration_for_early_logging(self):
        from main import _setup_early_logging

        with patch("main.configure_logging") as configure:
            _setup_early_logging()

        configure.assert_called_once_with()

    def test_shared_logger_does_not_own_file_handlers(self):
        self.assertEqual(application_logger.handlers, [])
        self.assertTrue(application_logger.propagate)


if __name__ == "__main__":
    unittest.main()
