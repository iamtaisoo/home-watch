"""Validate a candidate public feed before changing the deployed snapshot."""
from datetime import date
from math import isfinite

from .core import STATUSES, normalized_address


def valid_price(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value > 0


def photo_count(row):
    return len(row.get('images') or []) + len((row.get('photo_context') or {}).get('urls') or [])


def has_school(row):
    return bool((row.get('school_context') or {}).get('district')) or any(
        isinstance(line, str) and line.startswith('🏫') for line in row.get('line', []))


def validate_public_feed(previous, candidate):
    """Reject regressions, allowing known gaps in older snapshots to remain visible."""
    former = {normalized_address(row['address']): row for row in previous['listings']}
    current, failures = {}, []
    for row in candidate['listings']:
        address = row.get('address')
        if not isinstance(address, str) or not address.strip() or not row.get('id'):
            failures.append('Missing listing address or ID')
            continue
        key = normalized_address(address)
        if key in current:
            failures.append(f'{address}: duplicate listing')
        current[key] = row
        if row.get('status') not in STATUSES:
            failures.append(f'{address}: invalid sale status')
        if key not in former and row.get('status') == 'active' and not valid_price(row.get('price_usd')):
            failures.append(f'{address}: new active listing requires an asking price')
        for field in ('status_checked_at', 'price_checked_at'):
            if row.get(field):
                try:
                    date.fromisoformat(row[field])
                except (TypeError, ValueError):
                    failures.append(f'{address}: invalid {field}')

    for key, old in former.items():
        address = old['address']
        row = current.get(key)
        if row is None:
            failures.append(f'{address}: listing removed during refresh')
            continue
        if valid_price(old.get('price_usd')) and not valid_price(row.get('price_usd')):
            failures.append(f'{address}: known asking price disappeared')
        if photo_count(row) < photo_count(old):
            failures.append(f'{address}: verified listing photos disappeared')
        if has_school(old) and not has_school(row):
            failures.append(f'{address}: known school information disappeared')
        if (old.get('school_context') or {}).get('assignment_verified') is True:
            current_school = row.get('school_context') or {}
            if current_school.get('assignment_verified') is not True or not current_school.get('assignments'):
                failures.append(f'{address}: verified school assignment disappeared')
        if old.get('coordinates') and not row.get('coordinates'):
            failures.append(f'{address}: known map location disappeared')
        for field in ('status_checked_at', 'price_checked_at'):
            prior_date, next_date = old.get(field), row.get(field)
            if prior_date and (not isinstance(next_date, str) or next_date < prior_date):
                failures.append(f'{address}: {field} moved backwards')

    if failures:
        raise ValueError(f'Public feed validation failed ({len(failures)}): ' + '; '.join(failures[:12]))
