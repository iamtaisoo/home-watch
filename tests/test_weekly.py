import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agent.core import atomic_json, public_feed
from agent.run import run


class WeeklyFlowTests(unittest.TestCase):
    def test_explicit_manual_recheck_includes_same_day_rows_and_stays_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            rows = [{'id': 'one', 'region': 'sea', 'address': '10 Main St, Seattle, WA 98103',
                     'url': 'https://broker.example/home', 'status': 'active', 'status_checked_at': '2026-11-29'}]
            atomic_json(state / 'rows.json', rows); atomic_json(state / 'criteria.json', {})
            config = {'state_dir': str(state), 'listings_path': str(state / 'rows.json'),
                      'criteria_path': str(state / 'criteria.json'), 'public_repository': '/public/repo',
                      'site_url': 'https://example.com', 'feed_readback_url': 'https://example.com/main/feed.json'}
            with patch('agent.run.today', return_value='2026-11-29'), patch('agent.run.Researcher'), \
                 patch('agent.run.research_listings', return_value=(copy.deepcopy(rows), [], [], [])) as research, \
                 patch('agent.run.publish'), patch('agent.run.subprocess.check_output', return_value='a'*40), \
                 patch('agent.run.read_public_json', side_effect=[{'as_of':'2026-11-29'}, {'listings':rows}]), \
                 patch('agent.run.send_report') as send:
                with self.assertRaises(ValueError): run(config, 'daily', recheck_all=True)
                result = run(config, 'daily', 'manual-test', True)
                self.assertEqual(result['status_batches_completed'], 1)
                self.assertEqual(result['checked'], 1)
                self.assertEqual(run(config, 'daily', 'manual-test', True)['phase'], 'complete')
                research.assert_called_once(); send.assert_not_called()

    def test_private_sections_reach_only_combined_mail_and_rerun_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            rows = [{'id': 'one', 'address': '10 Main St, Seattle, WA 98103',
                     'url': 'https://broker.example/home', 'status': 'active',
                     'status_checked_at': '2026-11-29', 'owner': 'PRIVATE_OWNER',
                     'note': ['PRIVATE_VISIT']}]
            atomic_json(state / 'listings.json', rows)
            atomic_json(state / 'criteria.json', {'schools_first': True})
            config = {'state_dir': str(state), 'listings_path': str(state / 'listings.json'),
                      'criteria_path': str(state / 'criteria.json'), 'public_repository': '/public/repo',
                      'feed_readback_url': 'https://example.com/main/feed.json',
                      'site_url': 'https://example.com', 'markets': ['Seattle'],
                      'portfolio_targets': [{'id': 'private-asset'}],
                      'private_briefs': [{'id': 'region', 'title': '서산·당진 개발뉴스', 'instructions': '지역 개발'}],
                      'recipients': ['first@example.com', 'second@example.com']}
            calls = []

            def publish(c, records, date, coverage):
                calls.append(public_feed(records, date, coverage))

            with patch('agent.run.today', return_value='2026-11-29'), \
                 patch('agent.run.Researcher'), \
                 patch('agent.run.research_listings', return_value=(copy.deepcopy(rows), [], [], ['Seattle searched'])), \
                 patch('agent.portfolio.research', return_value={'notes': ['PRIVATE_PORTFOLIO'], 'stories': []}), \
                 patch('agent.run.brief', return_value={'notes': ['REGIONAL_NEWS'], 'stories': []}), \
                 patch('agent.run.publish', side_effect=publish), \
                 patch('agent.run.subprocess.check_output', return_value='a' * 40), \
                 patch('agent.run.read_public_json', side_effect=[{'as_of': '2026-11-29'}, {'listings': rows}]), \
                 patch('agent.run.send_report', return_value={'state': 'accepted'}) as send:
                result = run(config, 'weekly')
                self.assertEqual(result['publication'], '사이트·공개 피드 반영 확인 완료')
                self.assertEqual(send.call_args.args[1], config['recipients'])
                self.assertIn('PRIVATE_PORTFOLIO', send.call_args.args[3])
                self.assertIn('REGIONAL_NEWS', send.call_args.args[3])
                self.assertIn(config['site_url'], send.call_args.args[3])
                self.assertNotIn('PRIVATE_OWNER', str(calls))
                self.assertNotIn('PRIVATE_VISIT', str(calls))
                self.assertNotIn('PRIVATE_PORTFOLIO', str(calls))
                self.assertEqual(run(config, 'weekly')['phase'], 'complete')
                send.assert_called_once()


if __name__ == '__main__':
    unittest.main()
