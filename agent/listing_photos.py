"""Accept only photos linked from evidence for the exact subject Zillow page."""
import re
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


def photo_context(observation, sources, date, normalize):
    source = observation.get('source_url')
    if not same_property(source, observation.get('address', ''), normalize):
        return None
    candidates = observation.get('photo_urls')
    if not isinstance(candidates, list):
        return None
    images, seen = [], set()
    for candidate in candidates:
        match = PHOTO_URL.fullmatch(candidate) if isinstance(candidate, str) else None
        if not match or candidate not in sources or match[1] in seen:
            continue
        seen.add(match[1])
        images.append(candidate)
        if len(images) == 2:
            break
    return {'source_url': source, 'urls': images, 'checked_at': date} if images else None
