import unittest
from unittest.mock import patch

from agent.core import apply_observations, public_feed


ADDRESS = '344 Sprain Road, Scarsdale, NY 10583'
PAGE = 'https://www.zillow.com/homedetails/344-Sprain-Rd-Scarsdale-NY-10583/33034851_zpid/'
PHOTO = 'https://photos.zillowstatic.com/fp/11111111111111111111111111111111-cc_ft_960.jpg'
OTHER = 'https://photos.zillowstatic.com/fp/22222222222222222222222222222222-cc_ft_960.jpg'
DATE = '2026-12-02'


def photo(url, caption='1st image of 344 Sprain Road'):
    return {'url': url, 'caption': caption}


class ListingPhotoTests(unittest.TestCase):
    def test_weekly_publishes_only_cited_photos_for_subject_and_daily_preserves_them(self):
        obs = {'address': ADDRESS, 'region': 'ny', 'status': 'active', 'source_url': PAGE,
               'evidence': 'For sale', 'photo_urls': [photo(OTHER, 'no caption'), photo(PHOTO), photo(PHOTO)]}
        rows, _, _ = apply_observations([], [obs], {PAGE, PHOTO}, DATE, allow_new=True)
        self.assertEqual(rows[0]['photo_context']['urls'], [PHOTO])
        self.assertEqual(public_feed(rows, DATE, [])['listings'][0]['photo_context']['source_url'], PAGE)
        rows, _, _ = apply_observations(rows, [dict(obs, photo_urls=[photo(OTHER)])], {PAGE, OTHER}, DATE)
        self.assertEqual(rows[0]['photo_context']['urls'], [PHOTO])

    def test_unrelated_address_or_untrusted_host_does_not_attach(self):
        obs = {'address': ADDRESS, 'region': 'ny', 'status': 'active', 'evidence': 'For sale',
               'source_url': PAGE.replace('/344-', '/345-'), 'photo_urls': [photo(PHOTO)]}
        rows, _, _ = apply_observations([], [obs], {obs['source_url'], PHOTO}, DATE, allow_new=True)
        self.assertNotIn('photo_context', rows[0])
        fake = PHOTO.replace('/fp/', '.example/fp/')
        rows, _, _ = apply_observations([], [dict(obs, source_url=PAGE, photo_urls=[photo(fake)])], {PAGE, fake}, DATE, allow_new=True)
        self.assertNotIn('photo_context', rows[0])

    def test_caption_fallback_requires_exact_gallery_caption_and_live_image(self):
        obs = {'address': ADDRESS, 'region': 'ny', 'status': 'active', 'evidence': 'For sale',
               'source_url': PAGE, 'photo_urls': [photo(OTHER, '1st image of 345 Sprain Road'), photo(PHOTO)]}
        with patch('agent.listing_photos.available_photo', return_value=True) as request:
            rows, _, _ = apply_observations([], [obs], {PAGE}, DATE, allow_new=True)
        request.assert_called_once_with(PHOTO)
        self.assertEqual(rows[0]['photo_context']['urls'], [PHOTO])
        with patch('agent.listing_photos.available_photo', return_value=False):
            rows, _, _ = apply_observations([], [obs], {PAGE}, DATE, allow_new=True)
        self.assertNotIn('photo_context', rows[0])
