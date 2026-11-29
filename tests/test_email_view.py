import base64
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import MagicMock, patch
from agent.email_view import photo, render_email, NoRedirect
from agent.mail import send_report

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')
SITE = 'https://dashboard.example'


def candidate(**values):
    result = {'id': 'one', 'address': '10 Main St <script>alert(1)</script>', 'status': 'active',
              'status_checked_at': '2026-11-29', 'price_usd': 1500000, 'verified_at': '2026-11-28',
              'images': ['/images/fixture.png'], 'url': 'https://broker.example/one',
              'line': ['🏫 School 10/10'], 'recommendation': {'good': ['중등 평점'], 'missing': ['인허가 미확인']}}
    result.update(values); return result


class EmailViewTests(unittest.TestCase):
    def test_html_is_escaped_and_never_selects_stale_failed_or_non_active_homes(self):
        good = candidate(images=[])
        rows = [good, candidate(status='sold'), candidate(status_checked_at='2026-01-01'),
                candidate(status_check_error='conflict')]
        rendered, images = render_email({'site_url': SITE}, '<script>private notes</script>', rows, '2026-11-29', False)
        self.assertEqual(rendered.count('오늘의 추천 후보 #'), 1)
        self.assertNotIn('<script>', rendered)
        self.assertIn('&lt;script&gt;', rendered)
        self.assertIn('가격 확인 2026-11-28', rendered)
        self.assertIn('사진을 불러오지 못했습니다', rendered)
        self.assertFalse(images)

    def test_photos_only_use_own_bounded_image_path_and_global_dns(self):
        headers = Message(); headers['Content-Type'] = 'image/png'
        stream = MagicMock(); stream.headers = headers; stream.read.return_value = PNG
        opener = MagicMock(); opener.open.return_value.__enter__.return_value = stream
        public = [(2,1,6,'',('93.184.216.34',443))]
        with patch('agent.email_view.socket.getaddrinfo', return_value=public), \
             patch('agent.email_view.urllib.request.build_opener', return_value=opener):
            result = photo(SITE, candidate(), 'one')
            self.assertEqual(result['content'], PNG)
            self.assertEqual(result['subtype'], 'png')
            stream.read.assert_called_once_with(2*1024*1024+1)
        with patch('agent.email_view.urllib.request.build_opener') as fetch:
            self.assertIsNone(photo(SITE, candidate(images=['https://evil.example/images/file.jpg']), 'one'))
            fetch.assert_not_called()
        with patch('agent.email_view.socket.getaddrinfo', return_value=[(2,1,6,'',('127.0.0.1',443))]), \
             patch('agent.email_view.urllib.request.build_opener') as fetch:
            self.assertIsNone(photo(SITE, candidate(), 'one')); fetch.assert_not_called()
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, '', {}, 'https://elsewhere.example'))

    def test_inline_mime_preserves_plaintext_and_delivery_guard(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict('os.environ', {'GMAIL_ADDRESS':'sender@example.com', 'GMAIL_APP_PASSWORD':'not-real'}), \
             patch('agent.mail.smtplib.SMTP_SSL') as smtp:
            smtp.return_value.__enter__.return_value.send_message.return_value = {}
            state = Path(directory)
            result = send_report(state, ['a@example.com','b@example.com'], 'test', 'plain fallback', 'photos',
                                 html_body='<img src="cid:one">', inline_images=[{'cid':'one','content':PNG,'subtype':'png'}])
            message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
            self.assertEqual(message.get_body(preferencelist=('plain',)).get_content().strip(), 'plain fallback')
            parts = [p for p in message.walk() if p.get_content_maintype()=='image']
            self.assertEqual(len(parts), 1); self.assertEqual(parts[0]['Content-ID'], '<one>')
            self.assertEqual(parts[0].get_payload(decode=True), PNG)
            self.assertEqual(result['inline_photo_count'], 1)
            send_report(state, ['a@example.com','b@example.com'], 'test', 'plain fallback', 'photos')
            smtp.assert_called_once()


if __name__ == '__main__': unittest.main()
