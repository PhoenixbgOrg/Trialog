# SPDX-License-Identifier: AGPL-3.0-or-later
"""Един текущ разговор, без списък с проекти. Фалшив runner, без браузър или мрежа."""


import unittest
from unittest.mock import patch
from tests import test_queue_stop as fixture

A, B = fixture.A, fixture.B


class ProjectAdminTests(unittest.TestCase):
    setUp = fixture.QueueTests.setUp
    project = fixture.QueueTests.project
    route = fixture.QueueTests.route
    status = fixture.QueueTests.status

    def test_current_uses_newest_creation_id_not_old_project_update(self):
        self.project(B)
        self.project(A)
        self.assertEqual(self.route('/api/current'), {'id': B})
        self.assertEqual(self.started, [])

    def test_auto_continue_only_recent_restart_and_once(self):
        self.project(A, reason='програмата беше рестартирана', user_start=self.m.time.time())
        self.route('/api/current')
        self.route('/api/current')
        self.assertEqual(self.started, [A])

    def test_auto_continue_never_revives_stop_stale_or_manual(self):
        for extra in (
            {'reason': 'спряно от собственика'},
            {'user_start': self.m.time.time() - 25 * 3600},
            {'manual': {'aid': 'claude'}},
            {'limit_ask': {'aid': 'claude'}},
        ):
            data = {'reason': 'програмата беше рестартирана', 'user_start': self.m.time.time()}
            data.update(extra)
            self.project(A, **data)
            self.route('/api/current')
        self.assertEqual(self.started, [])

    def test_owner_reply_continues_paused_normal_project(self):
        self.project(A, reason='спряно от собственика')
        self.route('/api/say', id=A, text='Продължете по задачата')
        self.assertEqual(self.started, [A])

    def test_recent_click_bounds(self):
        with patch.object(self.m.time, 'time', return_value=100000):
            for value in (True, False, 100001, float('nan'), float('inf'), '100000', None, 100000-86401):
                self.assertFalse(self.m.recent_click({'user_start': value}), repr(value))
            for value in (100000, 100000-86400):
                self.assertTrue(self.m.recent_click({'user_start': value}))


if __name__ == '__main__':
    unittest.main()
