from __future__ import annotations

import unittest

from ahs_mediadl.ui.preferences import clear_tracked_rows


class FakePreferencesGroup:
    def __init__(self):
        self.rows = []
        self.remove_calls = []

    def add(self, row):
        self.rows.append(row)

    def remove(self, row):
        if row not in self.rows:
            raise AssertionError("Attempted to remove a widget that is not a row")
        self.remove_calls.append(row)
        self.rows.remove(row)


class PreferencesHelpersTests(unittest.TestCase):
    def test_clear_removes_only_explicitly_tracked_rows(self):
        group = FakePreferencesGroup()
        old_rows = [object(), object()]
        for row in old_rows:
            group.add(row)

        # This simulates an internal GTK child that is not a PreferencesGroup row.
        internal_child = object()
        tracked_rows = list(old_rows)

        clear_tracked_rows(group, tracked_rows)

        self.assertEqual(group.rows, [])
        self.assertEqual(group.remove_calls, old_rows)
        self.assertEqual(tracked_rows, [])
        self.assertNotIn(internal_child, group.remove_calls)

    def test_clear_is_safe_when_called_repeatedly_or_with_no_rows(self):
        group = FakePreferencesGroup()
        tracked_rows = []

        clear_tracked_rows(group, tracked_rows)
        clear_tracked_rows(group, tracked_rows)

        self.assertEqual(group.remove_calls, [])
        self.assertEqual(tracked_rows, [])


if __name__ == "__main__":
    unittest.main()
