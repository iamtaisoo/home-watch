"""Evidence-gated updates. No absence-based sale inference or private public exports."""
import hashlib
import ipaddress
import json
import math
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse, urlunparse
from zoneinfo import ZoneInfo
from .markets import REGIONS, address_in_region, nj_duplex_evidence, zillow_listing_url
from .listing_photos import photo_context

TZ = ZoneInfo('America/Vancouver')
STATUSES = {'active', 'pending', 'sold', 'off_market', 'unknown'}


def today():
    return datetime.now(TZ).date().isoformat()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.pending-')
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def public_url(url):
    try:
        p = urlparse(url)
        if p.scheme != 'https' or not p.hostname or p.username or p.password:
            return False
        host = p.hostname.lower()
        if host == 'localhost' or host.endswith(('.local', '.internal')):
            return False
        try:
            return ipaddress.ip_address(host).is_global
        except ValueError:
            return '.' in host
    except (TypeError, ValueError):
        return False


def normalized_url(url):
    p = urlparse(url)
    return urlunparse((p.scheme, p.netloc.lower(), p.path.rstrip('/'), '', '', ''))


def grounded(url, quote, sources):
    return public_url(url) and isinstance(quote, str) and len(quote.strip()) >= 4 and any(
        normalized_url(url) == normalized_url(s) for s in sources if public_url(s))


def normalized_address(value):
    # Normalize common suffixes only; preserve street number, unit, city and state.
    value = value.lower()
    for long, short in [('avenue', 'ave'), ('street', 'st'), ('drive', 'dr'),
                        ('place', 'pl'), ('court', 'ct'), ('road', 'rd'), ('lane', 'ln')]:
        value = re.sub(r'\b' + long + r'\b', short, value)
    return re.sub(r'[^a-z0-9]', '', value)


def apply_observations(records, observations, sources, date, allow_new=False, price_updates=False):
    records = json.loads(json.dumps(records))
    by_address = {normalized_address(x['address']): x for x in records}
    changes, errors, touched = [], [], set()
    for o in observations:
        address = o.get('address', '')
        key = normalized_address(address)
        if not key or key in touched:
            errors.append({'address': address, 'reason': 'Duplicate or empty observation'})
            continue
        touched.add(key)
        x = by_address.get(key)
        if x is None and not allow_new:
            errors.append({'address': address, 'reason': 'Untracked address in status-only run'})
            continue
        valid = (o.get('status') in STATUSES - {'unknown'} and not o.get('conflict') and
                 grounded(o.get('source_url', ''), o.get('evidence', ''), sources))
        if not valid:
            reason = o.get('reason') or 'No unambiguous cited current-status evidence'
            if x is not None:
                x.update(last_status_attempt_at=date, status_check_error=reason)
            errors.append({'address': address, 'reason': reason})
            continue
        price = o.get('price_usd')
        verified_price = (price_updates and isinstance(price, (int, float)) and not isinstance(price, bool)
                          and math.isfinite(price) and price > 0 and grounded(
                              o['source_url'], o.get('price_evidence', ''), sources))
        if x is None:
            if price_updates and o['status'] == 'active' and not verified_price:
                errors.append({'address': address, 'reason': 'New active listing has no verified asking price'})
                continue
            if o.get('region') not in REGIONS or (o.get('region') in {'ny', 'nj', 'austin'} and not address_in_region(address, o.get('region'))):
                errors.append({'address': address, 'reason': 'Invalid region'})
                continue
            x = dict(id='address:' + hashlib.sha256(key.encode()).hexdigest()[:16], address=address,
                     region=o['region'], url=o['source_url'], price_usd=None, price_text='가격 미확인',
                     source_status_text='', specs_text='', details=address, match='unverified',
                     verified_at=None, verification_url=None, source_urls=[o['source_url']],
                     images=[], line=[], trend=[], note=[], cond=[], verdict=[], adu_tag=[],
                     beds=None, baths=None, area=None, lot=None, garage=None, coordinates=None,
                     unknown_fields=['학교 배정·평점', '골프 거리', '인허가', '플립·대로변 여부'],
                     origin='agent', first_seen_at=date)
            records.append(x)
            by_address[key] = x
            changes.append({'id': x['id'], 'address': address, 'kind': 'new'})
        previous = x['status'] if 'status' in x else 'unknown'
        if previous != o['status']:
            changes.append({'id': x['id'], 'address': address, 'kind': 'status',
                            'before': previous, 'after': o['status']})
        x.update(status=o['status'], status_checked_at=date, status_source_url=o['source_url'],
                 status_evidence=o['evidence'][:240], last_status_attempt_at=date)
        if zillow_listing_url(o['source_url']):
            x['listing_url'] = o['source_url']
        x.pop('status_check_error', None)
        if allow_new and x.get('region')=='nj' and zillow_listing_url(o['source_url']) and nj_duplex_evidence(address, o.get('duplex_evidence')):
            x.update(property_type='multifamily',unit_count=2,unit_source_url=o['source_url'])
        if allow_new:
            verified_photos = photo_context(o, sources, date, normalized_address)
            if verified_photos:
                x['photo_context'] = verified_photos
        if verified_price:
            prior = x.get('price_usd')
            if prior != price:
                changes.append({'id': x['id'], 'address': address, 'kind': 'price', 'before': prior, 'after': price})
                x.setdefault('price_history', []).append({'date': date, 'price_usd': price, 'source_url': o['source_url']})
                x.setdefault('trend', []).append(f'{date} 확인 호가 ${price:,.0f} · {o["source_url"]}')
            x.update(price_usd=price, price_text=f'${price:,.0f}', price_checked_at=date,
                     price_source_url=o['source_url'])
        # New details need their own cited evidence; existing original fields stay intact.
        if x.get('origin') == 'agent' and grounded(o['source_url'], o.get('property_evidence', ''), sources):
            for field in ['beds', 'baths', 'area', 'lot', 'garage']:
                value = o.get(field)
                if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
                    x[field] = value
            x['specs_text'] = ' · '.join(f'{k}: {x[k]}' for k in ['beds', 'baths', 'area', 'lot'] if x[k] is not None)
            x['details'] = address + ' ' + x['specs_text']
            if o.get('condition_note'):
                x['cond'] = [o['condition_note'] + ' (매물 설명 기반 · 인허가 미확인)']
        if (allow_new and x.get('origin') == 'agent' and not x.get('school_context', {}).get('assignment_verified')
                and o.get('school_district') and grounded(o.get('school_source_url', ''), o.get('school_evidence', ''), sources)):
            x['school_context'] = {'district': o['school_district'], 'source_url': o['school_source_url'],
                'evidence': o['school_evidence'][:240], 'checked_at': date, 'assignment_verified': False}
            school_line = '🏫 학군 참고: ' + o['school_district'] + ' · 배정·점수 미확정'
            x['line'] = [line for line in x.get('line', []) if not line.startswith('🏫 학군 참고: ')] + [school_line]
            x['source_urls'] = list(dict.fromkeys([*x.get('source_urls', []), o['school_source_url']]))
        # Do not promote status-only verification into full price/school verification.
    return records, changes, errors


def public_feed(records, date, coverage):
    base = {'id', 'address', 'status', 'status_checked_at', 'status_source_url', 'status_evidence',
            'last_status_attempt_at', 'status_check_error', 'price_usd', 'price_text', 'price_checked_at',
            'price_source_url', 'price_history', 'listing_url', 'photo_context', 'property_type', 'unit_count', 'unit_source_url'}
    fresh = {'region', 'url', 'specs_text', 'details', 'match', 'verified_at', 'verification_url',
             'source_urls', 'images', 'line', 'trend', 'cond', 'adu_tag', 'beds', 'baths', 'area',
             'lot', 'garage', 'coordinates', 'unknown_fields', 'origin', 'first_seen_at', 'school_context', 'criteria_check'}
    output = []
    for x in records:
        keys = base | fresh if x.get('origin') == 'agent' else base
        y = {k: v for k, v in x.items() if k in keys}
        if x.get('origin') == 'agent':
            y.update(note=[], verdict=[])
        output.append(y)
    return {'as_of': date, 'listings': output, 'coverage': coverage}
