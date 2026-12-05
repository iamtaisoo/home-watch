"""Explicit discovery scopes and evidence-aware gates for expanded markets."""
import math
import re
from urllib.parse import quote, urlsplit

DEFAULT_EXPANDED_LIMITS = {
    'ny': {'min_price_usd': 1000000, 'max_price_usd': 2500000},
    'nj': {'min_price_usd': 1000000, 'max_price_usd': 2000000, 'min_bedrooms': 4, 'min_bathrooms': 2},
    'austin': {'max_price_usd': 1500000, 'min_living_sqft': 2500, 'school_rating_minimums': {'elementary': 8, 'middle': 8, 'high': 9}},
}
REGIONS = ('sea', 'bay', 'mf', 'ny', 'nj', 'austin')
REGION_STATES = {'sea': {'WA'}, 'bay': {'CA'}, 'mf': {'WA', 'CA'},
                 'ny': {'NY'}, 'nj': {'NJ'}, 'austin': {'TX'}}


def zillow_listing_url(value):
    if not isinstance(value, str):
        return False
    try:
        url = urlsplit(value)
        return (url.scheme == 'https' and url.hostname in {'www.zillow.com', 'zillow.com'}
                and url.path.startswith('/homedetails/') and re.search(r'/[0-9]+_zpid/?$', url.path) is not None)
    except ValueError:
        return False


def zillow_link(address, *links):
    return next((url for url in links if zillow_listing_url(url)),
                'https://www.zillow.com/homes/' + quote(address, safe='') + '_rb/')


def listing_source_prompt(criteria):
    if criteria.get('listing_source') != 'zillow':
        return ''
    return (' Open each exact Zillow property page on zillow.com/homedetails and cite it for listing status, '
            'price, and property details. Skip listings with unavailable or conflicting Zillow evidence. '
            'Use official school sources separately. ')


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


def nj_duplex_evidence(address, evidence):
    if not isinstance(address, str) or not isinstance(evidence, str):
        return False
    towns = r'(?:Palisades Park|Leonia|Fort Lee|Ridgefield|Cliffside Park|Fairview)'
    in_scope = re.search(r',\s*' + towns + r'(?: Boro(?:ugh)?)?,\s*NJ(?: \d{5})?$', address, re.I)
    two_units = re.search(r'\b(?:(?:two|2)[ -]+family|two (?:legal |separate )?(?:units|apartments)|both units)\b', evidence, re.I)
    one_side = re.search(r'\b(?:one side|one half|half of (?:the |a )?duplex|single unit only|unit only)\b', evidence, re.I)
    return bool(in_scope and two_units and not one_side)


def discovery_task(market, criteria, run_date):
    import json
    source = listing_source_prompt(criteria)
    photos = (
        ' On each exact Zillow property page, check the main gallery for up to two distinct property photos. '
        'Follow the first available gallery image links with web search so that their literal '
        'https://photos.zillowstatic.com/fp/ URLs appear in the tool sources when supported. Include only '
        'exact photo_urls in gallery order, with the literal corresponding same-address image caption '
        '(for example, "1st image of 123 Main St"). Never make up a caption or image URL. Do not use a nearby home, virtual-tour icon, agent image, '
        'map tile or listing logo. Leave photo_urls empty if the verified gallery is unavailable. '
        'Prioritize verification of the listing itself before spending calls on photos.'
    )
    if not isinstance(market, dict):
        return (f'Today {run_date}. Search NEW active listings in {market}. Compare exact criteria. '
                'Return at most 5 strong/near matches; do not relax criteria. Include 3-bedroom expansion '
                'exceptions distinctly.' + source + photos + '\nCriteria: ' + json.dumps(criteria, ensure_ascii=False))
    region = market['region']
    if region == 'sea':
        single_family = criteria.get('single_family', {})
        bounds = {key: single_family[key] for key in (
            'min_lot_sqft', 'min_middle_school_rating', 'min_high_school_rating',
        ) if key in single_family}
        bounds.update(single_family.get('seattle', {}))
        return (f'Today {run_date}. Search NEW active single-family listings in {market["scope"]}. '
                'Run distinct searches for Newport, Somerset, Newcastle and Renton. Return up to eight '
                'sourced candidates, including a strong match from each requested area when evidence supports it. '
                'Use region=sea and only exact active Zillow property pages. Do not invent inventory '
                'or relax house criteria. Separate near matches and missing evidence. '
                'Check the public school district by the exact street address against district boundaries. '
                'City, ZIP, a nearby campus and a Zillow nearby-schools panel do not establish assignment. '
                'Where district evidence allows, check zoned elementary, middle and high schools and '
                'look up GreatSchools overall ratings separately. Prioritize strong school evidence, '
                'price and investment value, and preserve the light-rail and Newport-specific preferences. '
                + source + photos + '\nMarket limits: ' + json.dumps(bounds, ensure_ascii=False))
    if market.get('property_type') == 'duplex':
        bounds = {**DEFAULT_EXPANDED_LIMITS['nj'], **criteria.get('single_family', {}).get('nj', {})}
        return (f'Today {run_date}. Find active whole-building two-family properties in {market["scope"]}. '
                'Return at most five results, with region=nj. The exact Zillow listing must explicitly '
                'show that both residential units are included in one sale. A duplex-style condo, '
                'one half of a side-by-side duplex, separate houses on one lot, or a 3+ unit building '
                'does not qualify. Copy a short literal quote confirming two families or both units to '
                'duplex_evidence. Check current price and total bedrooms/bathrooms; there is no minimum sqft. '
                + source + photos + '\nMarket limits: ' + json.dumps(bounds, ensure_ascii=False))
    bounds = criteria.get('single_family', {}).get(region, {})
    if region == 'austin':
        bounds = {**DEFAULT_EXPANDED_LIMITS['austin'], **bounds}
        focus = ' Verify that the address is zoned to Westwood High School in Round Rock ISD.' if market.get('id') == 'austin_westwood' else ''
        return (f'Today {run_date}. Search NEW active single-family Zillow listings in {market["scope"]}. '
                'Use region=austin. Return up to five homes with asking price at most $1,500,000 and at least '
                '2,500 sqft of interior living area. Require assigned public elementary, middle and high '
                'school GreatSchools overall scores of at least 8, 8 and 9 respectively. '
                'Use the exact street address in a district locator or match its point to all three official attendance boundaries. '
                'Do not infer assignment from a ZIP code, nearby schools, a marketing description or a rating for a similarly named campus. '
                'In school_address, copy the exact address checked. In school_source_url and school_evidence, cite '
                'the district lookup result and quote the campus results. For each of the three assigned_schools, '
                'provide level, full school name, the literal overall GreatSchools score in rating_evidence, '
                'its numeric value, and its direct GreatSchools campus page. Omit candidates missing any evidence. '
                'No expansion or budget exceptions. If no verified match, report the areas checked in coverage.'
                + focus + source + photos + '\nMarket limits: ' + json.dumps(bounds, ensure_ascii=False))
    return (f'Today {run_date}. Search NEW active single-family listings only in {market["scope"]}. '
            f'Every result must have region={region}. Return at most 5 sourced candidates. ' + source + photos +
            'Rank school-district evidence before price/investment potential. Do not invent school '
            'ratings or infer assignment from city/ZIP or a listing nearby-school panel. Retrieve '
            'school-district context separately when possible; attendance remains unverified. '
            'For New Jersey, living area is optional and must not filter results. '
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
    for field, key, label in [('beds','min_bedrooms','침실'),('baths','min_bathrooms','욕실')]:
        minimum = limits.get(key)
        if minimum is None:
            continue
        value = record.get(field)
        if not positive_number(value):
            missing.append(label + ' 수 미확인')
        elif value < minimum:
            failed.append(f'{label} {minimum:g}개 미달')
    school_verified = False
    if region == 'austin':
        context = record.get('school_context') or {}
        assignments = (context.get('assignments') or {}) if context.get('assignment_verified') is True else {}
        if not assignments and record.get('schoolAudit'):
            assignments = {
                school['level']: {'rating': (school.get('rating') or {}).get('value')}
                for school in record['schoolAudit'].get('schools', [])
                if school.get('basis') in {'boundary', 'district'}
            }
        school_verified = True
        for level, minimum in limits['school_rating_minimums'].items():
            score = (assignments.get(level) or {}).get('rating')
            if not positive_number(score) or score > 10:
                missing.append(f'{level} 배정 학교·GreatSchools 평점')
                school_verified = False
            elif score < minimum:
                failed.append(f'{level} GreatSchools {score:g}점 · 최소 {minimum}점')
    return {'classification': 'near_match' if failed else 'unverified' if missing else 'review_candidate',
            'numeric_limits_passed': not missing and not failed,
            'missing': missing, 'failed': failed, 'school_assignment_verified': school_verified,
            'scope_verified': False}


def can_recommend(record, criteria):
    result = assess_candidate(record, criteria)
    return result is None or result['numeric_limits_passed']
