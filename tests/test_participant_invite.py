"""Owner-only participant invitations, using isolated state and no real CLIs/network."""
import importlib.util
import http.client
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from tests.test_ready_vote import PID, _agent, _project


class ParticipantInviteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        shutil.copyfile(Path(__file__).resolve().parents[1] / 'trialog.py', root / 'trialog.py')
        spec = importlib.util.spec_from_file_location('invite_trialog', root / 'trialog.py')
        self.m = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {'TRIALOG_PORT': '8799'}):
            spec.loader.exec_module(self.m)
        self.agents = {k: _agent(k) for k in ('one', 'two', 'new')}
        self.agents['new']['argv'] = [sys.executable]
        self.write_agents()
        os.makedirs(self.m.PROJECTS)
        p = _project(['one', 'two'])
        p['status'] = 'paused'
        self.m.save(p)

    def write_agents(self):
        Path(self.m.AGENTS_FILE).write_text(json.dumps(self.agents), encoding='utf-8')

    def invite(self, aid='new', **extra):
        return self.m.H.route(None, '/api/participant', dict(id=PID, aid=aid, **extra))

    def test_invite_records_owner_and_preserves_project(self):
        self.invite(by='forged actor')
        p = self.m.load(PID)
        self.assertEqual(p['agents'], ['one', 'two', 'new'])
        self.assertEqual(p['status'], 'paused')
        self.assertIsNone(self.m.RT['pid'])
        self.assertEqual(p['invitations'][-1]['by'], 'Собственик')
        self.assertIn('new', p['messages'][-1]['text'])
        self.assertEqual(p['messages'][-1]['who'], 'Собственик')
        with self.assertRaises(ValueError):
            self.invite()

    def test_invalid_disabled_missing_cli_and_busy_do_not_mutate(self):
        original = Path(self.m.ppath(PID)).read_bytes()
        for aid in ('unknown', '../bad', [], None):
            with self.subTest(aid=aid), self.assertRaises(ValueError):
                self.invite(aid)
        for change in ({'enabled': False}, {'argv': ['trialog-nonexistent-executable']}):
            self.agents['new'].update(change)
            self.write_agents()
            with self.assertRaises(ValueError):
                self.invite()
            self.agents['new'].update(enabled=True, argv=[sys.executable])
        self.write_agents()
        with patch.object(self.m, 'agent_exhausted', return_value=True), self.assertRaises(ValueError):
            self.invite()
        self.m.PLANS['new'] = {'conflict': 'wrong executable'}
        with self.assertRaises(ValueError):
            self.invite()
        self.m.PLANS.clear()
        for busy in (PID, 'test', 'another-project'):
            self.m.RT['pid'] = busy
            with self.assertRaises(RuntimeError):
                self.invite()
        self.m.RT['pid'] = None
        self.assertEqual(Path(self.m.ppath(PID)).read_bytes(), original)
        p = self.m.load(PID)
        for key, value in (('status', 'done'), ('manual', {'name': 'waiting'})):
            q = dict(p, **{key: value})
            self.m.save(q)
            with self.assertRaises(ValueError):
                self.invite()
        with self.assertRaises(ValueError):
            self.m.H.route(None, '/api/participant', {'id': [], 'aid': 'new'})

    def test_catalog_manual_can_join_without_installing_or_detecting(self):
        aid = self.m.WEBCHATS[0][0]
        with patch.object(self.m, 'detect_all', side_effect=AssertionError('must not run probes')):
            self.invite(aid)
        self.assertTrue(self.m.load_agents()[aid]['manual'])
        self.assertIn(aid, self.m.load(PID)['agents'])

    def test_concurrent_duplicate_invites_have_one_winner(self):
        results = []
        barrier = threading.Barrier(2)
        def invite():
            barrier.wait()
            try:
                self.invite()
                results.append('ok')
            except ValueError:
                results.append('duplicate')
        threads = [threading.Thread(target=invite) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=3)
            self.assertFalse(t.is_alive())
        self.assertCountEqual(results, ['ok', 'duplicate'])
        self.assertEqual(len(self.m.load(PID)['invitations']), 1)

    def test_new_participant_gets_full_history_and_decisions(self):
        p = self.m.load(PID)
        p['messages'] = [{'who': 'one', 'text': 'EARLY_CONTEXT'}] + [
            {'who': 'two', 'text': 'x' * 2000} for _ in range(20)]
        p['decisions'] = [{'text': 'EARLY_DECISION', 'by': 'one'}] + [
            {'text': str(i), 'by': 'two'} for i in range(30)]
        self.m.save(p)
        self.invite()
        p = self.m.load(PID)
        prompt = self.m.build_prompt(p, 'new', self.m.load_agents())
        self.assertIn('EARLY_CONTEXT', prompt)
        self.assertIn('EARLY_DECISION', prompt)
        self.assertNotIn('по-старите реплики са', prompt)
        self.assertNotIn('EARLY_CONTEXT', self.m.build_prompt(p, 'one', self.m.load_agents()))

    def test_full_context_flag_is_consumed_only_after_a_reply(self):
        self.invite()
        p = self.m.load(PID)
        p['agents'] = ['new', 'one', 'two']
        p['status'] = 'active'
        self.m.save(p)
        self.m.RT.update(pid=PID, stop=False, session_calls=0)
        reply = 'ВЪПРОС КЪМ СОБСТВЕНИКА: проверка?\nГЛАС: ПРОДЪЛЖАВАМЕ'
        with patch.object(self.m.random, 'shuffle', lambda order: None), \
                patch.object(self.m, 'call_agent', return_value=(reply, None)):
            self.m.run_project(PID)
        self.assertNotIn('new', self.m.load(PID)['full_context_agents'])

    def test_http_owner_token_and_origin_guard_invitation(self):
        server = self.m.http.server.ThreadingHTTPServer(('127.0.0.1', 8799), self.m.H)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            original = Path(self.m.ppath(PID)).read_bytes()
            for headers in ({}, {'X-Trialog-Token': 'wrong'},
                            {'X-Trialog-Token': self.m.TOKEN, 'Origin': 'https://untrusted.invalid'}):
                conn = http.client.HTTPConnection('127.0.0.1', 8799, timeout=3)
                try:
                    conn.request('POST', '/api/participant', json.dumps({'id': PID, 'aid': 'new'}), headers)
                    response = conn.getresponse()
                    self.assertEqual(response.status, 403)
                    response.read()
                finally:
                    conn.close()
            self.assertEqual(Path(self.m.ppath(PID)).read_bytes(), original)
            conn = http.client.HTTPConnection('127.0.0.1', 8799, timeout=3)
            try:
                conn.request('POST', '/api/participant', json.dumps({'id': PID, 'aid': 'new'}),
                             {'X-Trialog-Token': self.m.TOKEN, 'Origin': 'http://127.0.0.1:8799'})
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())['aid'], 'new')
            finally:
                conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
        self.assertIn('new', self.m.load(PID)['agents'])


if __name__ == '__main__':
    unittest.main()
