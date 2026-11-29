import copy
import json
import tempfile
import unittest
import io
import urllib.error
from pathlib import Path
from unittest.mock import patch
from agent.core import apply_observations, atomic_json, public_feed, public_url
from agent.mail import send_report
from agent.run import read_public_json

URL = 'https://broker.example/property/1'
ROW = {'id': 'one', 'address': '10 Main St, Seattle, WA 98103', 'region': 'sea',
       'url': URL, 'status': 'active', 'price_usd': 1000000, 'verified_at': '2026-01-01',
       'status_checked_at': '2026-01-01', 'line': ['school original'], 'images': ['original.jpg'],
       'note': ['private visit'], 'owner': 'never publish', 'recipients': ['private@example.com']}


def observation(**values):
    result = {'address': ROW['address'], 'status': 'pending', 'source_url': URL,
              'evidence': 'Status: Pending', 'conflict': False}
    result.update(values)
    return result


class AgentTests(unittest.TestCase):
    def test_public_readback_has_user_agent_and_retries_propagation(self):
        missing = urllib.error.HTTPError('https://example.com', 404, 'Not yet', {}, None)
        with patch('agent.run.urllib.request.urlopen', side_effect=[missing, io.BytesIO(b'{"ok":true}')]) as opened, patch('agent.run.time.sleep') as sleep:
            self.assertEqual(read_public_json('https://example.com'), {'ok': True})
            self.assertIn('HomeWatch', opened.call_args.args[0].get_header('User-agent'))
            sleep.assert_called_once_with(1)

    def test_public_readback_does_not_retry_access_denied(self):
        denied = urllib.error.HTTPError('https://example.com', 403, 'Denied', {}, None)
        with patch('agent.run.urllib.request.urlopen', side_effect=denied) as opened, patch('agent.run.time.sleep') as sleep:
            with self.assertRaises(urllib.error.HTTPError):
                read_public_json('https://example.com')
            opened.assert_called_once()
            sleep.assert_not_called()

    def test_status_preserves_price_verification_and_original_details(self):
        before = copy.deepcopy(ROW)
        rows, changes, errors = apply_observations([before], [observation(price_usd=5)], {URL}, '2026-11-29')
        self.assertEqual(rows[0]['status'], 'pending')
        self.assertEqual(rows[0]['verified_at'], before['verified_at'])
        for key in ['price_usd', 'images', 'line', 'note']:
            self.assertEqual(rows[0][key], before[key])
        self.assertFalse(errors)

    def test_conflict_or_ungrounded_status_keeps_old_check_date(self):
        for o, sources in [(observation(conflict=True), {URL}), (observation(), set()),
                           (observation(source_url='https://other.example/'), {URL})]:
            rows, _, errors = apply_observations([ROW], [o], sources, '2026-11-29')
            self.assertEqual(rows[0]['status'], 'active')
            self.assertEqual(rows[0]['status_checked_at'], '2026-01-01')
            self.assertEqual(rows[0]['last_status_attempt_at'], '2026-11-29')
            self.assertTrue(errors)

    def test_no_observation_never_implies_sold(self):
        rows, changes, _ = apply_observations([ROW], [], set(), '2026-11-29')
        self.assertEqual(rows, [ROW]); self.assertFalse(changes)

    def test_nearby_address_cannot_update_tracked_home(self):
        rows, _, errors = apply_observations([ROW], [observation(address='11 Main St, Seattle, WA 98103')], {URL}, '2026-11-29')
        self.assertEqual(rows, [ROW]); self.assertTrue(errors)

    def test_price_requires_separate_cited_evidence(self):
        rows, _, _ = apply_observations([ROW], [observation(price_usd=9)], {URL}, '2026-11-29', price_updates=True)
        self.assertEqual(rows[0]['price_usd'], ROW['price_usd'])
        rows, changes, _ = apply_observations([ROW], [observation(price_usd=900000, price_evidence='$900,000')], {URL}, '2026-11-29', price_updates=True)
        self.assertEqual(rows[0]['price_usd'], 900000)
        self.assertEqual(rows[0]['verified_at'], ROW['verified_at'])
        self.assertEqual(rows[0]['price_checked_at'], '2026-11-29')

    def test_public_feed_never_contains_private_fields(self):
        result = public_feed([ROW], '2026-11-29', [])
        text = json.dumps(result)
        for forbidden in ['private visit', 'never publish', 'private@example.com', 'original.jpg']:
            self.assertNotIn(forbidden, text)

    def test_duplicate_new_address_only_creates_one(self):
        o = observation(region='sea')
        rows, _, errors = apply_observations([], [o, o], {URL}, '2026-11-29', allow_new=True)
        self.assertEqual(len(rows), 1); self.assertTrue(errors)

    def test_private_and_credential_urls_rejected(self):
        for url in ['http://broker.example/', 'https://127.0.0.1/', 'https://10.0.0.1/', 'https://user:pass@broker.example/', 'https://localhost/']:
            self.assertFalse(public_url(url))

    def test_atomic_and_ambiguous_delivery_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            atomic_json(state/'deliveries/test.json', {'state':'sending_or_ambiguous'})
            with patch.dict('os.environ', {'GMAIL_ADDRESS':'sender@example.com', 'GMAIL_APP_PASSWORD':'not-real'}):
                with patch('smtplib.SMTP_SSL') as smtp:
                    with self.assertRaisesRegex(RuntimeError, 'ambiguous'):
                        send_report(state, ['recipient@example.com'], 'test', 'body', 'test')
                    smtp.assert_not_called()


if __name__ == '__main__':
    unittest.main()
