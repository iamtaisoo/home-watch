"""Private email presentation; listing photos stay out of the public repository."""
import html
import ipaddress
import re
import socket
import urllib.request
from urllib.parse import urljoin, urlsplit
from .core import public_url


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def photo(site_url, candidate, cid):
    """Fetch at most one bounded JPEG/PNG from this dashboard's own image path."""
    for value in candidate.get('images', [])[:2]:
        url = urljoin(site_url.rstrip('/') + '/', value)
        parts, origin = urlsplit(url), urlsplit(site_url)
        if (not public_url(url) or parts.netloc != origin.netloc or parts.query or
                not re.fullmatch(r'/images/[A-Za-z0-9._-]+\.(?:jpg|jpeg|png)', parts.path, re.I)):
            continue
        try:
            addresses = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
            if not addresses or any(not ipaddress.ip_address(x[4][0]).is_global for x in addresses):
                continue
            request = urllib.request.Request(url, headers={'User-Agent': 'HomeWatch/1.0', 'Accept': 'image/jpeg,image/png'})
            with urllib.request.build_opener(NoRedirect).open(request, timeout=12) as stream:
                data = stream.read(2 * 1024 * 1024 + 1)
                mime = stream.headers.get_content_type()
            if len(data) > 2 * 1024 * 1024:
                continue
            if mime == 'image/jpeg' and data.startswith(b'\xff\xd8\xff'):
                return {'cid': cid, 'content': data, 'subtype': 'jpeg'}
            if mime == 'image/png' and data.startswith(b'\x89PNG\r\n\x1a\n'):
                return {'cid': cid, 'content': data, 'subtype': 'png'}
        except (OSError, ValueError):
            continue
    return None


def escape(value):
    return html.escape(str(value if value is not None else '미확인'), quote=True)


def link(url, label):
    return f'<a href="{escape(url)}" style="color:#155e75">{escape(label)}</a>' if public_url(url) else escape(label)


def fee(tuition, grade):
    item = tuition.get(grade, {})
    value = item.get('annual_usd')
    if item.get('status') == 'not_offered':
        return '해당 학년 없음'
    if isinstance(value, (int, float)):
        return f'${value:,.0f}/년' + (' (다른 캠퍼스)' if item.get('status') == 'other_campus' else '')
    return '학비 미확인'


def render_email(config, report, candidates, run_date, fetch_photos=True):
    images, cards = [], []
    # The caller supplies the live site's school-first recommendation order.
    candidates = [x for x in candidates if x.get('status') == 'active' and
                  x.get('status_checked_at') == run_date and not x.get('status_check_error')][:3]
    for index, candidate in enumerate(candidates, 1):
        cid = f'home-watch-card-{index}'
        attachment = photo(config['site_url'], candidate, cid) if fetch_photos else None
        if attachment:
            images.append(attachment)
            picture = f'<img src="cid:{cid}" alt="{escape(candidate["address"])} 매물 사진" width="600" style="display:block;width:100%;max-width:600px;height:auto;border:0">'
        else:
            picture = '<p style="padding:20px;background:#eef2f6;color:#526070">사진을 불러오지 못했습니다. 상세 링크에서 확인해 주세요.</p>'
        metrics = []
        for key, label in [('beds', 'bed'), ('baths', 'bath'), ('area', 'sqft'), ('lot', 'lot sqft')]:
            value = candidate.get(key)
            metrics.append((f'{value:,.0f}' if key in {'area', 'lot'} and isinstance(value, (int, float)) else str(value) if value is not None else '미확인') + ' ' + label)
        rank = candidate.get('recommendation', {})
        reasons = [x for x in rank.get('good', []) if any(word in x for word in ['평점', '예산', '경전철', '골프'])][:4]
        details = ''.join(f'<p style="margin:8px 0">{escape(line)}</p>' for line in candidate.get('line', [])
                          if line.startswith(('🏫', '⛳', '🚇')))
        schools = ''
        for school in candidate.get('private_school_highlights', [])[:2]:
            tuition = school.get('tuition', {})
            description = (f'{school["name"]} · Niche {school.get("niche_grade", "미확인")} · '
                           f'{school.get("ranking_year", "")} {school.get("rank_scope", "")} #{school.get("rank", "?")} · '
                           f'직선 약 {school.get("distance_km", "?")} km · '
                           f'G1 {fee(tuition, "grade1")} / G7 {fee(tuition, "grade7")} ({tuition.get("academic_year", "학년도 미확인")})')
            schools += '<p style="font-size:12px;color:#526070">' + link(school.get('niche_url', ''), description) + '</p>'
        missing = rank.get('missing', []) + rank.get('bad', [])
        caution = ' · '.join(missing[:3]) or '학교 배정·현장 상태·인허가는 별도 확인이 필요합니다.'
        price_date = candidate.get('price_checked_at') or candidate.get('verified_at') or '미확인'
        price = candidate.get('price_usd')
        price_text = f'${price:,.0f}' if isinstance(price, (int, float)) else candidate.get('price_text', '가격 미확인')
        cards.append(f'''<table role="presentation" width="100%" style="border:1px solid #dde4eb;border-radius:12px;background:white;margin-bottom:24px;border-spacing:0;overflow:hidden">
<tr><td>{picture}</td></tr><tr><td style="padding:22px">
<p style="color:#155e75;font-weight:bold;margin:0 0 8px">오늘의 추천 후보 #{index}</p>
<h2 style="font-size:21px;margin:0 0 10px">{escape(candidate['address'])}</h2>
<p style="font-size:27px;font-weight:bold;margin:0 0 10px">{escape(price_text)}</p>
<p>{escape(' · '.join(metrics))}</p><p style="font-size:12px;color:#657185">판매상태 확인 {escape(run_date)} · 가격 확인 {escape(price_date)}</p>
<p><b>추천 이유</b> {escape(' · '.join(reasons) or rank.get('label', '학군·가격 기준 비교 후보'))}</p>
{details}{schools}<p style="font-size:12px;color:#7b4b1d">확인 필요: {escape(caution)}</p>
<p>{link(candidate.get('url', ''), '원본 매물 보기')} &nbsp; | &nbsp; {link(config['site_url'], '전체 매물·학군·골프 상세 보기')}</p>
</td></tr></table>''')
    lines = []
    for line in report.splitlines():
        lines.append(link(line, line) if public_url(line) else escape(line))
    body = f'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head><body style="margin:0;background:#f3f6f9;color:#17263a;font-family:Arial,sans-serif">
<table role="presentation" width="100%" style="border-spacing:0"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="640" style="width:100%;max-width:640px;border-spacing:0"><tr><td>
<h1 style="font-size:28px;margin:0 0 8px">Home Watch · {escape(run_date)}</h1>
<p style="line-height:1.7">학군을 먼저, 그다음 가격과 투자 검토 요소를 비교한 오늘의 후보입니다. 최신 상태가 확인된 판매 중 매물만 선정했으며, 전체 조건 충족이나 수익을 보장하지 않습니다.</p>
{''.join(cards) or '<p>이번 실행에서 최신 판매 상태를 확인한 추천 후보가 없습니다.</p>'}
<h2 style="font-size:22px">통합 리포트</h2><div style="background:white;padding:22px;line-height:1.75;font-size:14px;overflow-wrap:anywhere">{'<br>'.join(lines)}</div>
<p style="font-size:12px;color:#657185">사진은 매물 참고용입니다. 메일 앱 설정에 따라 표시되지 않을 수 있으며, 사진이 없어도 상세 링크로 확인할 수 있습니다.</p>
</td></tr></table></td></tr></table></body></html>'''
    return body, images
