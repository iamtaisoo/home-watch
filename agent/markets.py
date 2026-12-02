"""Explicit discovery scopes and evidence-aware gates for expanded markets."""
import math
import re

DEFAULT_EXPANDED_LIMITS = {
    'ny': {'min_price_usd': 1000000, 'max_price_usd': 2000000},
    'nj': {'min_price_usd': 1000000, 'max_price_usd': 2000000},
    'austin': {'max_price_usd': 1000000, 'min_living_sqft': 2750},
}
REGIONS = ('sea', 'bay', 'mf', 'ny', 'nj', 'austin')
REGION_STATES = {'sea': {'WA'}, 'bay': {'CA'}, 'mf': {'WA', 'CA'},
                 'ny': {'NY'}, 'nj': {'NJ'}, 'austin': {'TX'}}


def address_in_region(address, region):
    match = re.search(r',\s*([A-Z]{2})(?:\s+\d{5}(?:-\d{4})?)?\s*$', address, re.IGNORECASE)
    return bool(match and match.group(1).upper() in REGION_STATES.get(region, set()))


def weekly_markets(configured, criteria):
    """Keep legacy runtime scopes and append enabled explicit profiles once."""
    jobs = []
    seen = set()
    for market in configured or []:
        identity = market.get('id') if isinstance(market, dict) else str(market)
        if identity in seen:
            continue
        seen.add(identity)
        jobs.append(market)
    for profile in criteria.get('discovery_markets', []):
        if not profile.get('enabled', True) or profile.get('id') in seen:
            continue
        if profile.get('region') not in REGIONS:
            raise ValueError('Invalid discovery market region')
        if not profile.get('id') or not profile.get('scope'):
            raise ValueError('Discovery markets need an ID and explicit scope')
        seen.add(profile['id'])
        jobs.append(profile)
    return jobs


def market_label(market):
    return market.get('label') or market['scope'] if isinstance(market, dict) else str(market)


def discovery_task(market, criteria, run_date):
    import json
    if not isinstance(market, dict):
        return (f'Today {run_date}. Search NEW active listings in {market}. Compare exact criteria. '
                'Return at most 5 strong/near matches; do not relax criteria. Include 3-bedroom expansion '
                'exceptions distinctly.\nCriteria: ' + json.dumps(criteria, ensure_ascii=False))
    region = market['region']
    bounds = criteria.get('single_family', {}).get(region, {})
    return (f'Today {run_date}. Search NEW active single-family listings only in {market["scope"]}. '
            f'Every result must have region={region}. Return at most 5 sourced candidates. '
            'Rank school-district evidence before price/investment potential. Do not invent school '
            'ratings or infer assignment from city/ZIP or a listing nearby-school panel. Retrieve '
            'school-district context separately when possible; attendance remains unverified. '
            'Use null for unverified price or living area; never substitute lot area. Explicitly '
            'separate near matches/unknowns. No expansion or budget exceptions are authorized for '
            'this market. No source access or no results is not proof of zero inventory. '
            'Each status, price and property field needs its own retrieved evidence.\n'
            'Market limits: ' + json.dumps(bounds, ensure_ascii=False) + '\n'
            'Shared verification/preferences: ' + json.dumps({
                'verification': criteria.get('verification', {}),
                'preferences': criteria.get('preferences', []),
                'school_priority': 'school district first; exact attendance assignment requires district verification'
            }, ensure_ascii=False))


def positive_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def assess_candidate(record, criteria):
    """Only stored evidence-gated values can pass numeric discovery limits."""
    region = record.get('region')
    if region not in DEFAULT_EXPANDED_LIMITS:
        return None
    limits = {**DEFAULT_EXPANDED_LIMITS[region], **criteria.get('single_family', {}).get(region, {})}
    missing, failed = [], []
    if not address_in_region(record.get('address', ''), region):
        failed.append('주소의 주가 검색 지역과 다름')
    price = record.get('price_usd')
    if not positive_number(price):
        missing.append('검증된 매매 호가')
    else:
        if limits.get('min_price_usd') is not None and price < limits['min_price_usd']:
            failed.append(f'가격 하한 ${limits["min_price_usd"]:,.0f} 미달')
        if limits.get('max_price_usd') is not None and price > limits['max_price_usd']:
            failed.append(f'가격 상한 ${limits["max_price_usd"]:,.0f} 초과')
    minimum = limits.get('min_living_sqft')
    if minimum is not None:
        area = record.get('area')
        if not positive_number(area):
            missing.append('검증된 실내면적 (대지면적과 별도)')
        elif area < minimum:
            failed.append(f'실내면적 {minimum:,.0f} sqft 미달')
    # The new requests specify school priority but no new numeric school cutoff.
    # A listing/city rating can never establish exact attendance eligibility.
    return {'classification': 'near_match' if failed else 'unverified' if missing else 'review_candidate',
            'numeric_limits_passed': not missing and not failed,
            'missing': missing, 'failed': failed, 'school_assignment_verified': False,
            'scope_verified': False}


def can_recommend(record, criteria):
    result = assess_candidate(record, criteria)
    return result is None or result['numeric_limits_passed']
