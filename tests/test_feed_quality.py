import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from agent.core import apply_observations
from agent.feed_quality import validate_public_feed
from agent.run import publish

URL = 'https://broker.example/homes/1'
OLD = {
    'id': 'one', 'address': '10 Test St, Seattle, WA 98103',
    'status': 'active', 'price_usd': 900000, 'status_checked_at': '2026-12-08',
    'price_checked_at': '2026-12-07', 'images': ['original.jpg'],
    'line': ['🏫 Test School'], 'coordinates': {'lat': 47.6, 'lng': -122.3},
}


class FeedQualityTests(TestCase):
    def test_discovery_defers_an_active_home_without_its_own_price_evidence(self):
        observation = {
            'address': OLD['address'], 'region': 'sea', 'status': 'active',
            'source_url': URL, 'evidence': 'For sale', 'price_usd': 900000,
        }
        rows, changes, errors = apply_observations(
            [], [observation], {URL}, '2026-12-09', allow_new=True, price_updates=True)
        self.assertEqual(rows, [])
        self.assertEqual(changes, [])
        self.assertIn('no verified asking price', errors[0]['reason'])

    def test_preserves_known_fields_and_allows_a_status_transition(self):
        next_row = {**OLD, 'status': 'pending', 'status_checked_at': '2026-12-09'}
        validate_public_feed({'listings': [OLD]}, {'listings': [next_row]})
        for patch_fields, expected in [
            ({'price_usd': None}, 'known asking price'),
            ({'status_checked_at': '2026-12-07'}, 'moved backwards'),
            ({'images': []}, 'listing photos'),
            ({'line': []}, 'school information'),
            ({'coordinates': None}, 'map location'),
        ]:
            with self.subTest(expected=expected), self.assertRaisesRegex(ValueError, expected):
                validate_public_feed({'listings': [OLD]}, {'listings': [{**next_row, **patch_fields}]})

    def test_known_existing_gap_remains_but_new_active_gap_is_rejected(self):
        legacy = {**OLD, 'price_usd': None}
        validate_public_feed({'listings': [legacy]}, {'listings': [legacy]})
        with self.assertRaisesRegex(ValueError, 'new active listing'):
            validate_public_feed({'listings': []}, {'listings': [legacy]})

    def test_failure_keeps_last_public_file_and_does_not_stage_or_push(self):
        with TemporaryDirectory() as root:
            file = Path(root) / 'data' / 'feed.json'
            file.parent.mkdir()
            original = json.dumps({'listings': [OLD]})
            file.write_text(original)
            with patch('agent.run.subprocess.run') as git:
                with self.assertRaisesRegex(ValueError, 'known asking price'):
                    publish({'public_repository': root}, [{**OLD, 'origin': 'agent', 'price_usd': None}], '2026-12-09', [])
                self.assertEqual(git.call_count, 1)
                self.assertIn('pull', git.call_args.args[0])
            self.assertEqual(file.read_text(), original)
