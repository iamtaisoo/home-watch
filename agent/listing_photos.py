"""Accept only photos linked from evidence for the exact subject Zillow page."""
import re
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.parse import unquote, urlsplit

from .markets import zillow_listing_url


PHOTO_URL = re.compile(
    r'https://photos\.zillowstatic\.com/fp/([a-f0-9]{32})-[a-z0-9_]+\.(?:jpe?g|webp|png)', re.I
)


def same_property(source, address, normalize):
    if not zillow_listing_url(source):
        return False
    slug = unquote(urlsplit(source).path.split('/')[2]).replace('-', ' ')
    subject = normalize(address)
    published = normalize(slug)
    if published == subject:
        return True
    # Some legacy rows omit only the ZIP. Keep unit, street, city and state mandatory.
    return not re.search(r'\d{5}(?:-\d{4})?\s*$', address) and re.fullmatch(
        re.escape(subject) + r'\d{5}', published
    ) is not None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def available_photo(src):
    try:
        with build_opener(NoRedirect).open(Request(src, method='HEAD'), timeout=4) as response:
            return (response.status == 200 and response.headers.get_content_type() in
                    {'image/jpeg', 'image/webp', 'image/png'})
    except (OSError, URLError):
        return False


def gallery_caption_matches(caption, address, normalize):
    text = caption.strip() if isinstance(caption, str) else ''
    match = re.fullmatch(r'(?:[1-5](?:st|nd|rd|th)|first|second|third|fourth|fifth) image of (.+)', text, re.I)
    return bool(match and normalize(match[1]) == normalize(address.split(',')[0]))


def photo_context(observation, sources, date, normalize):
    source = observation.get('source_url')
    address = observation.get('address', '')
    if not same_property(source, address, normalize):
        return None
    # The exact Zillow property page must have been retrieved.
    if not any(zillow_listing_url(item) and
               urlsplit(item).path.rstrip('/') == urlsplit(source).path.rstrip('/') for item in sources):
        return None
    candidates = observation.get('photo_urls')
    if not isinstance(candidates, list):
        return None
    images, seen = [], set()
    for candidate in candidates[:4]:
        if not isinstance(candidate, dict):
            continue
        url = candidate.get('url')
        match = PHOTO_URL.fullmatch(url) if isinstance(url, str) else None
        if not match or match[1] in seen:
            continue
        if url not in sources and not (
                gallery_caption_matches(candidate.get('caption'), address, normalize) and available_photo(url)):
            continue
        seen.add(match[1])
        images.append(url)
        if len(images) == 2:
            break
    return {'source_url': source, 'urls': images, 'checked_at': date} if images else None
