# SPDX-License-Identifier: AGPL-3.0-or-later
"""Account-aware suggestions with isolated projects and fake agents."""
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from tests.test_responsible import _project, PID


class TierRoutingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        shutil.copyfile(Path(__file__).resolve().parents[1] / 'trialog.py', root / 'trialog.py')
        spec = importlib.util.spec_from_file_location('tier_trialog', root / 'trialog.py')
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        Path(self.m.PROJECTS).mkdir()
        self.agents = {aid: {'name': name, 'tier': tier, 'enabled': True,
                             'argv': [sys.executable], 'calls_day': 99}
                       for aid, name, tier in [('claude', 'Claude', 'paid'),
                                               ('chatgpt', 'ChatGPT', 'paid'),
                                               ('grok', 'Grok', 'free')]}
        (root / 'agents.json').write_text(json.dumps(self.agents))
        self.p = _project()
        self.p['owners'] = {}
        self.p['checklist'][0]['text'] = 'Превод на интерфейса BG/EN'

    def select(self):
        return self.m.select_round(self.p, list(self.agents), self.agents)

    def test_light_calls_one_free_then_preserves_claim(self):
        self.assertEqual([x for x, _ in self.select()], ['grok'])
        self.m.apply_markers(self.p, 'Grok', 'ПОЕМАМ: 1')
        self.assertEqual(self.p['owners'], {'1': 'Grok'})
        self.m.apply_markers(self.p, 'Claude', 'ПОЕМАМ: 1')
        self.assertEqual([x for x, _ in self.select()], ['grok'])

    def test_heavy_wins_over_documentation_and_unknown_falls_back(self):
        for text in ('Код и документация', 'Security review', 'Сливане', 'Публикуване'):
            self.p['checklist'][0]['text'] = text
            self.assertEqual([x for x, _ in self.select()], ['claude'])
        self.p['checklist'][0]['text'] = 'Нова възможност'
        self.assertEqual(len(self.select()), 3)

    def test_disabled_missing_tier_and_no_free_fallback(self):
        self.agents['grok']['enabled'] = False
        self.assertEqual(len(self.select()), 3)
        self.agents['grok']['enabled'] = True
        del self.agents['grok']['tier']
        self.assertEqual([x for x, _ in self.select()], ['grok'])

    def test_mentions_and_talk_all_are_preserved(self):
        self.p['messages'].append({'who': 'Grok', 'text': '@ChatGPT провери'})
        self.assertEqual([x for x, _ in self.select()], ['chatgpt', 'grok'])
        self.p['talk_all'] = True
        self.assertEqual(len(self.select()), 3)

    def test_prompts_explain_tiers_and_suggest_free(self):
        for aid in self.agents:
            prompt = self.m.build_prompt(self.p, aid, self.agents)
            self.assertIn('безплатните (tier=free)', prompt)
            self.assertIn('платените (tier=paid)', prompt)
            self.assertIn('Първи предложен за ПОЕМАМ: 1: Grok', prompt)
        prompt = self.m.build_prompt(self.p, 'claude', self.agents, review_n=1)
        self.assertNotIn('Първи предложен', prompt)

    def test_fake_runner_calls_only_free_for_light_work(self):
        self.m.save(self.p)
        self.m.RT.update(pid=PID, stop=False, session_calls=0)
        with patch.object(self.m, 'call_agent', return_value=('ГЛАС: ПРОДЪЛЖАВАМЕ', None)) as call:
            self.m.run_project(PID)
        self.assertEqual([c.args[0] for c in call.call_args_list], ['grok', 'grok'])

    def test_free_participant_can_join_team(self):
        self.p.update(agents=['claude', 'chatgpt'], status='paused')
        self.m.save(self.p)
        self.m.H.route(None, '/api/participant', {'id': PID, 'aid': 'grok'})
        joined = self.m.load(PID)
        self.assertIn('grok', joined['agents'])
        joined['sched_mark'] = len(joined['messages'])
        self.assertEqual([x for x, _ in self.m.select_round(joined, joined['agents'], self.agents)], ['grok'])


if __name__ == '__main__':
    unittest.main()
