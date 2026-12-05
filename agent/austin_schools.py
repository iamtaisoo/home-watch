"""Address-level school evidence for Austin discovery."""
import json
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

from .core import grounded, normalized_address
from .markets import positive_number

LEVELS = ('elementary', 'middle', 'high')
DISTRICT_HOSTS = {
    'roundrockisd.org', 'leanderisd.org', 'ltisdschools.org', 'dsisdtx.us',
    'eanesisd.net', 'austinisd.org', 'georgetownisd.org', 'libertyhill.txed.net',
    'pflugervilleisd.net', 'hayscisd.net',
}
RR_SOURCE = 'https://www.roundrockisd.org/page/school-boundaries-and-maps'
RR_SERVICES = 'https://server.metrostudygis.com/arcgis/rest/services/Round_Rock_ISD_2526/MapServer'
GEOCODER = 'https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates'


def get_json(url, **params):
    with urlopen(url + '?' + urlencode(params), timeout=7) as response:
        return json.load(response)


def westwood_boundary(address, assignments):
    candidates = get_json(GEOCODER, SingleLine=address, maxLocations=1, f='json',
                          outFields='Addr_type,Match_addr').get('candidates', [])
    if len(candidates) != 1:
        return False
    point = candidates[0]
    attrs = point['attributes']
    matched = attrs['Match_addr'].replace(', Texas,', ', TX')
    def address_key(value):
        return normalized_address(re.sub(r'\bridge\b', 'rdg', value.lower()))
    if point['score'] != 100 or attrs['Addr_type'] != 'PointAddress' or address_key(matched) != address_key(address):
        return False
    coords = point['location']
    for level, layer, field in [('elementary', 4, 'ELEM_NAME'), ('middle', 3, 'MID_NAME'), ('high', 2, 'HIGH_NAME')]:
        result = get_json(f'{RR_SERVICES}/{layer}/query', f='json', geometry=f'{coords["x"]},{coords["y"]}',
                          geometryType='esriGeometryPoint', inSR=4326, where='1=1',
                          outFields=field, returnGeometry='false').get('features', [])
        if len(result) != 1:
            return False
        name = result[0]['attributes'][field].lower().strip()
        if not name or not re.search(r'\b' + re.escape(name) + r'\b', assignments[level]['name'].lower()):
            return False
    return True


def is_westwood(name):
    return re.sub(r'[^a-z]', '', name.lower()) == 'westwoodhighschool'


def verified_context(observation, sources, date, westwood_only=False):
    address = observation.get('address', '')
    checked = observation.get('school_address', '')
    district = observation.get('school_district', '').strip()
    source = observation.get('school_source_url', '')
    if not district or not checked or normalized_address(checked) != normalized_address(address):
        return None
    if not grounded(source, observation.get('school_evidence', ''), sources):
        return None
    host = urlsplit(source).hostname.removeprefix('www.')
    if host not in DISTRICT_HOSTS:
        return None

    assignments = {}
    for school in observation.get('assigned_schools', []):
        level = school.get('level')
        name = school.get('name', '').strip()
        score = school.get('rating')
        url = school.get('rating_url', '')
        quote = school.get('rating_evidence', '')
        if level not in LEVELS or level in assignments or not name or not positive_number(score) or score > 10 or score != int(score):
            return None
        if not grounded(url, quote, sources) or urlsplit(url).hostname not in {'www.greatschools.org','greatschools.org'}:
            return None
        if not re.fullmatch(r'/texas/[^/]+/\d+-[^/]+/?', urlsplit(url).path, re.I):
            return None
        slug = urlsplit(url).path.rstrip('/').split('/')[-1].lower()
        if not all(word in slug for word in re.findall(r'[a-z]+', name.lower()) if word not in {'elementary','middle','high','school'}):
            return None
        if not re.search(rf'\b{int(score)}\s*/\s*10\b', quote):
            return None
        assignments[level] = {'name': name, 'rating': int(score), 'rating_url': url, 'rating_evidence': quote[:120]}
    if set(assignments) != set(LEVELS):
        return None
    westwood = is_westwood(assignments['high']['name'])
    if westwood_only and not westwood:
        return None
    if westwood:
        try:
            if host != 'roundrockisd.org' or not westwood_boundary(address, assignments):
                return None
        except (OSError, ValueError, KeyError, TypeError):
            return None
        source = RR_SOURCE
    else:
        evidence = normalized_address(observation['school_evidence'])
        # The cited district result must name all three assigned campuses.
        if not all(normalized_address(school['name'].removesuffix(' School')) in evidence for school in assignments.values()):
            return None
    return {'district': district, 'source_url': source, 'checked_at': date, 'assignment_verified': True,
            'evidence': observation['school_evidence'][:240], 'assignments': assignments}
