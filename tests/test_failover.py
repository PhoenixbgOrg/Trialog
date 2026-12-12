"""Отпадане и връщане: реален runner, само CLI е фалшив, без живи проекти."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from tests.test_responsible import AGENTS, PID, WORK, _project


class FailoverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        shutil.copyfile(Path(__file__).resolve().parents[1] / 'trialog.py', root / 'trialog.py')
        spec = importlib.util.spec_from_file_location('failover_trialog', root / 'trialog.py')
        self.m = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {'TRIALOG_PORT': '8799'}):
            spec.loader.exec_module(self.m)
        (root / 'agents.json').write_text(json.dumps(AGENTS))
        os.makedirs(self.m.PROJECTS, exist_ok=True)
        self.p = _project()
        self.m.save(self.p)
        self.m.RT.update(pid=PID, stop=False, current=None, session_calls=0)

    def test_timeout_hands_over_in_same_round_and_returns_with_missed_context(self):
        calls = []
        prompts = []
        def fake(aid, a, prompt, work_dir=None):
            p = self.m.load(PID)
            calls.append((p['round'], aid))
            prompts.append(prompt)
            if len(calls) == 1:
                return None, 'таймаут 420s'
            if aid == 'claude':
                return 'ВЪПРОС КЪМ СОБСТВЕНИКА: проверка\n' + WORK, None
            return '✓ 1: заместникът завърши\n' + WORK, None
        with patch.object(self.m, 'call_agent', fake), patch.object(self.m.random, 'shuffle', lambda x: None):
            self.m.run_project(PID)
        p = self.m.load(PID)
        self.assertNotEqual(p['owners']['1'], 'Claude')
        self.assertEqual(calls[0], (2, 'claude'))
        self.assertEqual(calls[1][0], 2, 'заместникът трябва да работи още в същия рунд')
        self.assertIn((3, 'claude'), calls)
        returned = prompts[calls.index((3, 'claude'))]
        self.assertIn('ПРОПУСНАТ', returned)
        self.assertIn('заместникът завърши', returned)
        self.assertNotIn('claude', p.get('recovery_pending', {}))
        self.assertIn('Claude', self.m.plain_status(p))
        self.assertIn('таймаут', self.m.plain_status(p))

    def test_quota_returns_next_day_without_unbenching_manual_exclusion(self):
        self.p['benched'] = ['claude', 'grok']
        self.p['agent_outages'] = {'claude': {'kind': 'limit', 'day': '2000-01-01',
                                              'round': 1, 'message': 0, 'reason': 'лимит'}}
        self.m.recover_agents(self.p, AGENTS)
        self.assertNotIn('claude', self.p['benched'])
        self.assertIn('grok', self.p['benched'])
        calls = dict(self.m.select_round(self.p, ['claude', 'chatgpt'], AGENTS))
        self.assertIn('claude', calls)
        self.assertIn('ПРОПУСНАТ', self.m.build_prompt(self.p, 'claude', AGENTS))

    def test_quota_does_not_spend_calls_again_on_same_day(self):
        self.p['benched'] = ['claude']
        self.p['agent_outages'] = {'claude': {'kind': 'limit', 'day': self.m.datetime.date.today().isoformat(),
                                              'round': 1, 'message': 0, 'reason': 'лимит'}}
        self.m.recover_agents(self.p, AGENTS)
        self.assertIn('claude', self.p['benched'])
        self.assertNotIn('claude', self.p.get('recovery_pending', {}))

    def test_handover_keeps_finished_criteria_and_avoids_waiting_agent(self):
        self.p['checklist'][1]['evidence'] = 'готово'
        self.p['owners']['2'] = 'Claude'
        self.p['wait_until'] = {'ChatGPT': 'ГОТОВО'}
        replacement = self.m.record_outage(self.p, 'claude', AGENTS, 'грешка', False)
        self.assertEqual(replacement, 'grok')
        self.assertEqual(self.p['owners'], {'1': 'Grok', '2': 'Claude'})
        self.assertIn('Grok', self.m.plain_status(self.p))

    def test_local_daily_budget_hands_over_without_asking_with_two_available(self):
        agents = json.loads(json.dumps(AGENTS))
        agents['claude']['calls_day'] = 1
        Path(self.m.AGENTS_FILE).write_text(json.dumps(agents))
        self.m.atomic_write(self.m.USAGE, json.dumps({self.m.datetime.date.today().isoformat(): {'claude': 1}}))
        calls = []
        def fake(aid, a, prompt, work_dir=None):
            calls.append(aid)
            return 'ВЪПРОС КЪМ СОБСТВЕНИКА: проверка\n' + WORK, None
        with patch.object(self.m, 'call_agent', fake):
            self.m.run_project(PID)
        p = self.m.load(PID)
        self.assertNotIn('claude', calls)
        self.assertNotEqual(p['owners']['1'], 'Claude')
        self.assertIsNone(p.get('limit_ask'))
        self.assertIn('claude', p.get('agent_outages', {}))

    def test_manual_bench_cancels_automatic_return(self):
        self.m.record_outage(self.p, 'claude', AGENTS, 'таймаут', False)
        self.m.bench(self.p, 'claude')
        self.m.recover_agents(self.p, AGENTS)
        self.assertIn('claude', self.p['benched'])
        self.assertNotIn('claude', self.p.get('recovery_pending', {}))

    def test_overview_recovery_resumes_limit_wait_but_not_owner_stop(self):
        self.p['status'] = 'waiting_owner'
        self.p['limit_ask'] = {'aid': 'claude'}
        self.p['benched'] = ['claude']
        self.p['agent_outages'] = {'claude': {'kind': 'limit', 'day': '2000-01-01',
                                              'round': 1, 'message': 0, 'reason': 'лимит'}}
        self.m.save(self.p)
        started = []
        with patch.object(self.m, 'start_runner', lambda pid, reset_session: started.append(pid)):
            self.m.RT['pid'] = None
            self.m.refresh_recoveries(AGENTS)
        self.assertEqual(started, [PID])
        self.assertEqual(self.m.load(PID)['status'], 'active')
        self.p['status'] = 'paused'
        self.p['reason'] = 'спряно от собственика'
        self.m.save(self.p)
        started.clear()
        with patch.object(self.m, 'start_runner', lambda pid, reset_session: started.append(pid)):
            self.m.refresh_recoveries(AGENTS)
        self.assertEqual(started, [])

    def test_successful_connection_test_releases_provider_limit_on_same_day(self):
        self.m.record_outage(self.p, 'claude', AGENTS, 'quota 429', True)
        self.m.recover_agents(self.p, AGENTS, successful='claude')
        self.assertNotIn('claude', self.p['benched'])
        self.assertIn('claude', self.p['recovery_pending'])


if __name__ == '__main__':
    unittest.main()
