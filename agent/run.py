"""Run: python3 -m agent.run daily|weekly|doctor|test-email."""
import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import urllib.error
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta, datetime, timezone
from pathlib import Path
from .core import apply_observations, atomic_json, grounded, public_feed, today
from .mail import send_report
from .feed_quality import validate_public_feed
from .markets import weekly_markets, market_label, discovery_task, nj_duplex_evidence, assess_candidate, can_recommend, listing_source_prompt, zillow_link, zillow_listing_url
from .austin_schools import verified_context
from .research import BRIEF_SCHEMA, LISTING_SCHEMA, Researcher


def load(path):
    return json.loads(Path(path).read_text())


def read_public_json(url):
    """Allow bounded propagation delay after a new immutable GitHub commit."""
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers={
                'User-Agent': 'HomeWatch/1.0 (+https://github.com/iamtaisoo/home-watch)',
                'Accept': 'application/json'})
            with urllib.request.urlopen(request, timeout=45) as stream:
                return json.load(stream)
        except urllib.error.HTTPError as error:
            if attempt == 3 or error.code not in (404, 429, 500, 502, 503, 504):
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
        time.sleep(2 ** attempt)


def doctor(config):
    problems = []
    for key in ['OPENAI_API_KEY', 'GMAIL_ADDRESS', 'GMAIL_APP_PASSWORD']:
        if not os.environ.get(key):
            problems.append(key + ' missing')
    for key in ['state_dir', 'listings_path', 'criteria_path', 'public_repository']:
        if not config.get(key):
            problems.append(key + ' missing')
    if not config.get('recipients'):
        problems.append('recipients missing')
    if config.get('timezone') != 'America/Vancouver':
        problems.append('timezone must be America/Vancouver')
    print(json.dumps({'ready': not problems, 'problems': problems}, ensure_ascii=False))
    return not problems


def publish(config, records, run_date, coverage):
    repo = Path(config['public_repository'])
    relative = 'data/feed.json'
    subprocess.run(['git', '-C', str(repo), 'pull', '--ff-only', 'origin', 'main'], check=True)
    published_path = repo / relative
    next_feed = public_feed(records, run_date, coverage)
    previous_feed = load(published_path) if published_path.exists() else {'listings': []}
    validate_public_feed(previous_feed, next_feed)
    atomic_json(published_path, next_feed)
    subprocess.run(['git', '-C', str(repo), 'add', '--', relative], check=True)
    diff = subprocess.run(['git', '-C', str(repo), 'diff', '--cached', '--quiet', '--', relative])
    if diff.returncode == 1:
        subprocess.run(['git', '-C', str(repo), 'commit', '-m', f'Update public listing evidence {run_date}', '--', relative], check=True)
    elif diff.returncode != 0:
        raise RuntimeError('Unable to inspect publication diff')
    subprocess.run(['git', '-C', str(repo), 'push', 'origin', 'HEAD:main'], check=True)


def brief(researcher, name, task, run_date):
    result, sources = researcher.ask(task, BRIEF_SCHEMA, name)
    accepted = []
    rejected = []
    for story in result.get('stories', []):
        try:
            age = (date.fromisoformat(run_date) - date.fromisoformat(story['published_date'])).days
        except (ValueError, KeyError):
            age = -1
        if grounded(story.get('url', ''), story.get('evidence', ''), sources) and 0 <= age <= 30:
            accepted.append(story)
        else:
            rejected.append('미확인 날짜·출처의 항목을 제외했습니다.')
    # Never send unsupported free-form model summary as verified facts.
    return {'stories': accepted, 'coverage': result.get('coverage', []) + rejected}


def research_listings(researcher, records, batch, task, run_date, allow_new=False, fetched=None, criteria=None, market_profile=None):
    result, sources = fetched if fetched is not None else researcher.ask(task, LISTING_SCHEMA, 'listing_research')
    allowed = {x['address'] for x in batch}
    observations = result.get('observations', [])
    if criteria and criteria.get('listing_source') == 'zillow':
        observations = [o for o in observations if zillow_listing_url(o.get('source_url'))]
    if allow_new and isinstance(market_profile, dict):
        expected_region = market_profile['region']
        wrong_regions = [o for o in observations if o.get('region') != expected_region]
        observations = [o for o in observations if o.get('region') == expected_region]
    else:
        wrong_regions = []
    if not allow_new:
        # Core also normalizes and matches the full address; requested IDs cannot be invented.
        from .core import normalized_address
        wanted = {normalized_address(a) for a in allowed}
        observations = [o for o in observations if normalized_address(o.get('address', '')) in wanted]
    wrong_duplexes = []
    if allow_new and isinstance(market_profile, dict) and market_profile.get('property_type')=='duplex':
        accepted = []
        for o in observations:
            candidate = {'region':'nj', **o}
            if (nj_duplex_evidence(o.get('address'),o.get('duplex_evidence'))
                    and grounded(o.get('source_url',''),o.get('duplex_evidence',''),sources)
                    and assess_candidate(candidate, criteria or {})['numeric_limits_passed']):
                accepted.append(o)
            else:
                wrong_duplexes.append(o)
        observations = accepted
    else:
        observations = [{k:v for k,v in o.items() if k!='duplex_evidence'} for o in observations]
    inactive_discoveries = []
    if allow_new:
        from .core import normalized_address
        tracked_addresses = {normalized_address(x['address']) for x in records}
        inactive_discoveries = [o for o in observations if normalized_address(o.get('address', '')) not in tracked_addresses and o.get('status') != 'active']
        observations = [o for o in observations if normalized_address(o.get('address', '')) in tracked_addresses or o.get('status') == 'active']
    school_contexts, austin_excluded = {}, []
    if allow_new:
        accepted = []
        for observation in observations:
            if observation.get('region') != 'austin':
                accepted.append(observation)
                continue
            address = observation.get('address', '')
            key = normalized_address(address)
            focus = isinstance(market_profile, dict) and market_profile.get('id') == 'austin_westwood'
            context = verified_context(observation, sources, run_date, westwood_only=focus)
            candidate = {**observation, 'school_context': context}
            url = observation.get('source_url', '')
            if context and can_recommend(candidate, criteria or {}) and zillow_listing_url(url) and all(
                    grounded(url, observation.get(field, ''), sources) for field in ('price_evidence', 'property_evidence')):
                school_contexts[key] = context
                accepted.append(observation)
            elif key in tracked_addresses and observation.get('status') != 'active':
                accepted.append(observation)
            else:
                austin_excluded.append({'address': address, 'reason': '오스틴 필수 학군·가격·실내면적 또는 출처 기준 미충족'})
        observations = accepted
    updated, changes, errors = apply_observations(records, observations, sources, run_date,
                                                allow_new=allow_new, price_updates=allow_new)
    errors.extend(austin_excluded)
    errors.extend({'address':o.get('address',''),'reason':'Whole-property duplex type or NJ limits not verified'} for o in wrong_duplexes)
    errors.extend({'address': o.get('address', ''), 'reason': 'Observation region differs from requested market'} for o in wrong_regions)
    errors.extend({'address': o.get('address', ''), 'reason': 'New discovery is not verified active; excluded from new candidates'} for o in inactive_discoveries)
    if allow_new and criteria:
        for item in updated:
            context = school_contexts.get(normalized_address(item['address']))
            if context and item.get('status_checked_at') == run_date and not item.get('status_check_error'):
                item['school_context'] = context
                schools = context['assignments']
                school_line = '🏫 ' + context['district'] + ' · ' + ' / '.join(
                    f'{schools[level]["name"]} {schools[level]["rating"]}/10' for level in ('elementary', 'middle', 'high'))
                item['line'] = [line for line in item.get('line', []) if not line.startswith('🏫')] + [school_line]
            assessment = assess_candidate(item, criteria)
            if assessment is not None:
                item['criteria_check'] = assessment
    seen = {x.get('address') for x in observations}
    from .core import normalized_address
    seen_normalized = {normalized_address(a) for a in seen if a}
    for old in batch:
        if normalized_address(old['address']) not in seen_normalized:
            for x in updated:
                if x['id'] == old['id']:
                    x.update(last_status_attempt_at=run_date, status_check_error='검색 결과 누락 · 이전 상태 유지')
            errors.append({'address': old['address'], 'reason': 'No observation returned'})
    return updated, changes, errors, result.get('coverage', [])


def fetch_listing_jobs(researcher, jobs):
    # Only network research is concurrent. Evidence application and files stay serial.
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(researcher.ask, task, LISTING_SCHEMA, 'listing_research'): (meta, task)
                   for meta, task in jobs}
        for future in as_completed(futures):
            meta, task = futures[future]
            yield meta, task, future


def render_report(config, records, changes, errors, coverage, briefs, run_date, publication):
    counts = Counter(x['status'] for x in records)
    checked = sum(x.get('status_checked_at') == run_date and not x.get('status_check_error') for x in records)
    lines = [f'Home Watch · {run_date}', '',
             f'판매 상태: 판매 중 {counts["active"]} · 계약 진행 {counts["pending"]} · 판매 완료 {counts["sold"]} · 판매 중단 {counts["off_market"]}',
             f'오늘 상태 확인 성공 {checked}/{len(records)}건. 재확인 실패·충돌 항목은 이전 상태와 확인일을 유지합니다.',
             f'상세 매물: {config["site_url"]}', f'사이트 반영: {publication}', '', '이번 검색의 변경 사항']
    if not changes:
        lines.append('새롭게 확인된 변경 사항이 없습니다. 검색 실패는 매물 없음이나 판매 종료를 뜻하지 않습니다.')
    for c in changes[:25]:
        lines.append(f'- {c["address"]}: {c["kind"]} {c.get("before", "")} → {c.get("after", "")}')
    lines += ['', '추천 기준: 학군을 먼저 보고 가격·실내·대지 비교를 적용합니다. 계약 진행·판매 완료·판매 중단은 추천 뒤쪽입니다.',
              '최신 추천순·학군·사립학교·골프·수리/확장 정보는 상세 사이트를 참고하세요.',
              '학교 배정, 공사 허가와 총공사비는 별도 확인이 필요합니다. 공개 자료는 실제 시장 상태보다 늦을 수 있습니다.']
    for title, section in briefs:
        lines += ['', title]
        lines.extend(section.get('notes', []))
        if not section.get('stories'):
            lines.append('이번 실행에서 새롭게 검증된 항목이 없습니다.')
        for story in section.get('stories', []):
            lines += [f'- {story["title"]} ({story["published_date"]}; 단계: {story["stage"]})',
                      story['summary'], story['url']]
        lines.extend('확인 범위: ' + c for c in section.get('coverage', [])[:8])
    lines += ['', '검색 범위·제한'] + ['- ' + c for c in coverage[:25]]
    lines.extend('- ' + e['reason'] for e in errors[:10])
    return '\n'.join(lines) + '\n'


def run(config, mode, run_id=None, recheck_all=False):
    if run_id is not None and not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', run_id):
        raise ValueError('Invalid run ID')
    if recheck_all and not run_id:
        raise ValueError('A separate run ID is required to recheck completed work')
    state = Path(config['state_dir'])
    state.mkdir(parents=True, exist_ok=True)
    run_date = today()
    if mode == 'test-email':
        return send_report(state, config['recipients'], 'Home Watch · AWS 이메일 연결 확인',
                           'AWS 공용 에이전트 서버의 개인 Gmail 발송 연결 확인입니다.\n' + config['site_url'],
                           'aws-setup-test-' + run_date)
    with open(state / 'run.lock', 'a+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another Home Watch run is active') from None
        return run_locked(config, mode, state, run_date, run_id, recheck_all)


def status_pending(record, criteria, run_date, recheck_all):
    return (recheck_all or record.get('status_checked_at') != run_date or record.get('status_check_error')
            or (criteria.get('listing_source') == 'zillow' and
                not zillow_listing_url(record.get('status_source_url'))))



def run_locked(config, mode, state, run_date, run_id=None, recheck_all=False):
    run_key = f'{run_date}-{mode}' + ('-' + run_id if run_id else '')
    marker = state / 'runs' / (run_key + '.json')
    if marker.exists() and load(marker).get('phase') == 'complete':
        return load(marker)
    record = {'date': run_date, 'mode': mode, 'phase': 'running', 'run_id': run_id,
              'started_at': datetime.now(timezone.utc).isoformat(), 'recheck_all': recheck_all}
    atomic_json(marker, record)
    request_limit = config.get('max_requests_per_run', 64)
    researcher = Researcher(state / 'research' / run_key, request_limit)
    records = load(config['listings_path'])
    criteria = load(config['criteria_path'])
    changes, errors, coverage, briefs = [], [], [], []
    # Friday weekly and daily timers share this lock. Successful same-day statuses need no repeat billing.
    pending = [x for x in records if status_pending(x, criteria, run_date, recheck_all)]
    markets = weekly_markets(config.get('markets', []), criteria) if mode == 'weekly' else []
    brief_calls = (len(config.get('portfolio_targets', [])) + len(config.get('private_briefs', []))
                   if mode == 'weekly' else 0)
    batch_size = 3  # Leave room to actually open/check every address within the tool-call ceiling.
    # Leave calls for each discovery market and private brief on Friday.
    available = max(0, request_limit - len(markets) - brief_calls) * batch_size
    if len(pending) > available:
        pending.sort(key=lambda row: (row.get('status_checked_at') or '', row['id']))
        coverage.append(f'이번 실행 한도에 따라 매물 {len(pending)-available}건의 상태 확인은 다음 실행으로 이월했습니다.')
        pending = pending[:available]
    pending_ids = {x['id'] for x in pending}
    for x in records:
        if x['id'] in pending_ids:
            x['status_check_error'] = '재확인 진행 중 · 이전 상태 유지'
    status_jobs = []
    for offset in range(0, len(pending), batch_size):
        batch = pending[offset:offset + batch_size]
        tracked = [{'address': x['address'], 'region': x['region'],
                    'sources': list(dict.fromkeys([x.get('status_source_url') or x.get('verification_url') or x['url'], *x.get('status_attempt_urls', [])]))[:5]} for x in batch]
        if criteria.get('listing_source') == 'zillow':
            for candidate, listing in zip(tracked, batch):
                candidate['sources'] = [zillow_link(listing['address'], listing.get('listing_url'), listing.get('status_source_url'), listing.get('url'))]
        task = f'Today {run_date} America/Vancouver. Check current sale status of EACH exact tracked address. Open a source for EVERY address; do not spend calls on beds, price or other details in this status-only task. Do not discover other homes. Return unknown for conflicts/errors.' + listing_source_prompt(criteria) + '\n' + json.dumps(tracked, ensure_ascii=False)
        status_jobs.append((batch, task))
    for completed, (batch, task, future) in enumerate(fetch_listing_jobs(researcher, status_jobs), 1):
        try:
            records, delta, problems, checked = research_listings(researcher, records, batch, task, run_date, fetched=future.result(), criteria=criteria)
            changes.extend(delta); errors.extend(problems); coverage.extend(checked)
        except Exception as e:
            reason = str(e) if type(e).__name__ == 'ResearchError' else type(e).__name__
            errors.append({'reason': f'Status batch failed: {reason}'})
            for x in records:
                if x['id'] in {b['id'] for b in batch}:
                    x.update(last_status_attempt_at=run_date, status_check_error='출처 조회 실패 · 이전 상태 유지')
        atomic_json(config['listings_path'], records)
        record.update(status_batches_completed=completed, status_batches_total=len(status_jobs))
        atomic_json(marker, record)
    if mode == 'weekly':
        market_jobs = []
        for market in markets:
            task = discovery_task(market, criteria, run_date)
            market_jobs.append((market, task))
        for completed, (market, task, future) in enumerate(fetch_listing_jobs(researcher, market_jobs), 1):
            try:
                records, delta, problems, checked = research_listings(researcher, records, [], task, run_date, allow_new=True, fetched=future.result(), criteria=criteria, market_profile=market)
                changes.extend(delta); errors.extend(problems); coverage.extend(checked)
            except Exception as e:
                errors.append({'reason': f'New-listing search incomplete in {market_label(market)}: {type(e).__name__}'})
            atomic_json(config['listings_path'], records)
            record.update(markets_completed=completed, markets_total=len(market_jobs))
            atomic_json(marker, record)
        if config.get('portfolio_targets'):
            try:
                from .portfolio import research as portfolio_research
                briefs.append(('국내 보유 부동산 · 실거래·매매 호가·뉴스', portfolio_research(researcher, config['portfolio_targets'], config.get('portfolio_instructions', ''), run_date)))
            except Exception as e:
                briefs.append(('국내 보유 부동산', {'stories': [], 'coverage': ['조회 실패: ' + type(e).__name__]}))
        for item in config.get('private_briefs', []):
            task = f'Today {run_date}. Research past 7 days, expand to 30 and explicitly label older material. Korean summaries. No ownership claims, unit identifiers or private parcel addresses.\n' + item['instructions']
            try:
                briefs.append((item['title'], brief(researcher, item['id'], task, run_date)))
            except Exception as e:
                briefs.append((item['title'], {'stories': [], 'coverage': ['조회 실패: ' + type(e).__name__]}))
    # An explicitly configured manual combined report can include preceding status
    # checks without re-running them or treating intermediate failures as final.
    status_changes, status_coverage = [], []
    for path in config.get('status_context_runs', []):
        context = load(path)
        if context.get('date') == run_date and context.get('phase') == 'complete':
            status_changes.extend(context.get('changes', []))
            status_coverage.extend(context.get('coverage', []))
    changes = status_changes + changes
    coverage = status_coverage + coverage
    ranked = []
    austin_ranked = []
    publication = '미반영'
    try:
        if not any(x.get('status_checked_at') == run_date for x in records):
            raise RuntimeError('No successful current checks; refusing a fictitious refreshed feed')
        publish(config, records, run_date, coverage)
        publication = '공개 피드 게시 완료'
        # Anonymous readback verifies public feed and the real live recommendation API.
        revision = subprocess.check_output(['git', '-C', config['public_repository'], 'rev-parse', 'HEAD'], text=True).strip()
        feed_url = config['feed_readback_url'].replace('/main/', '/' + revision + '/')
        feed = read_public_json(feed_url)
        if feed.get('as_of') != run_date:
            raise RuntimeError('Published feed readback date mismatch')
        live = read_public_json(config['site_url'].rstrip('/') + '/api/listings?feed_revision=' + revision)
        expected = {x['id']: x for x in records}
        actual = {x['id']: x for x in live['listings']}
        if any(actual.get(k, {}).get('status_checked_at') != v.get('status_checked_at') or
               actual.get(k, {}).get('status') != v.get('status') for k, v in expected.items()):
            raise RuntimeError('Live site readback mismatch')
        if mode == 'weekly':
            checked_photos = {
                row['id']: row['photo_context']['urls'] for row in records
                if row.get('photo_context', {}).get('checked_at') == run_date
            }
            if any(not set(urls).issubset({photo.get('src') for photo in actual.get(key, {}).get('photos', [])})
                   for key, urls in checked_photos.items()):
                raise RuntimeError('Live site listing photos readback mismatch')
            record['listing_photos_verified'] = len(checked_photos)
        publication = '사이트·공개 피드 반영 확인 완료'
        valid_ids = {x['id'] for x in records if not x.get('status_check_error') and x.get('status_checked_at') == run_date
                     and (criteria.get('listing_source') != 'zillow' or zillow_listing_url(x.get('status_source_url')))}
        qualified = [x for x in live['listings'] if x.get('status') == 'active' and x['id'] in valid_ids and can_recommend(x, criteria)]
        ranked = qualified[:3]
        austin_ranked = [x for x in qualified if x.get('region') == 'austin'][:5]
    except Exception as e:
        errors.append({'reason': 'Publication/readback incomplete: ' + type(e).__name__ +
                       (f' HTTP {e.code}' if isinstance(e, urllib.error.HTTPError) else '')})
        publication += ' · 사이트 반영 검증 미완료'
    report = render_report(config, records, changes, errors, coverage, briefs, run_date, publication)
    if mode == 'weekly':
        report += '\n오스틴 · GreatSchools 초·중·고 8·8·9 이상 · $150만 이하 · 실내 2,500 sqft 이상\n'
        for row in austin_ranked:
            schools = (row.get('schoolAudit') or {}).get('schools', [])
            detail = ' / '.join(f'{s["name"]} {s["rating"]["value"]}/10' for s in schools if s.get('rating'))
            report += f'- {row["address"]} · ${row["price_usd"]:,.0f} · {row["area"]:,.0f} sqft · {detail}\n{row["url"]}\n'
        if not austin_ranked:
            report += '이번 실행에서 모든 조건을 확인한 판매 중 후보가 없습니다.\n'
    summary_report = report
    if ranked:
        report += '\n현재 추천 우선 후보 (학군·가격 기준 · 완전한 조건 충족 확정 아님)\n'
        for candidate in ranked:
            rank = candidate.get('recommendation', {})
            price = candidate.get('price_usd')
            price_text = f'${price:,.0f}' if isinstance(price, (int, float)) else '가격 미확인'
            report += '- ' + candidate['address'] + ' · ' + price_text + ' · ' + str(rank.get('label', '확인 필요')) + '\n'
            report += '침실 ' + str(candidate.get('beds') or '미확인') + ' · 욕실 ' + str(candidate.get('baths') or '미확인') + ' · 실내 ' + str(candidate.get('area') or '미확인') + ' sqft\n'
            report += '\n'.join(x for x in candidate.get('line', []) if x.startswith(('🏫', '⛳'))) + '\n'
            report += candidate.get('url', '') + '\n'
    report_path = state / 'reports' / (run_key + '.txt')
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report)
    if mode == 'weekly':
        from .email_view import render_email
        html_body, inline_images = render_email(config, summary_report, ranked, run_date)
        html_path = report_path.with_suffix('.html')
        html_path.write_text(html_body)
        record.update(html_report=str(html_path), recommended_ids=[x['id'] for x in ranked],
                      inline_photo_count=len(inline_images))
        record['delivery'] = send_report(state, config['recipients'], f'Home Watch · 주간 통합 리포트 {run_date}',
                                         report, 'weekly-' + run_date + ('-' + run_id if run_id else ''),
                                         html_body=html_body, inline_images=inline_images)
    record.update(phase='complete', changes=changes, errors=errors, coverage=coverage,
                  publication=publication, checked=sum(x.get('status_checked_at') == run_date and not x.get('status_check_error') for x in records),
                  total=len(records), report=str(report_path))
    atomic_json(marker, record)
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['daily', 'weekly', 'doctor', 'test-email'])
    parser.add_argument('--config', default=os.environ.get('HOME_WATCH_CONFIG', '/etc/home-watch/config.json'))
    parser.add_argument('--run-id', help='Explicit separate manual run; reruns with the same ID remain idempotent')
    parser.add_argument('--recheck-all', action='store_true', help='Recheck even same-day statuses; requires --run-id')
    args = parser.parse_args()
    config = load(args.config)
    if args.mode == 'doctor':
        return 0 if doctor(config) else 2
    result = run(config, args.mode, args.run_id, args.recheck_all)
    print(json.dumps({k: result.get(k) for k in ['phase', 'checked', 'total', 'publication', 'state']}, ensure_ascii=False))
    return 1 if result.get('errors') else 0


if __name__ == '__main__':
    sys.exit(main())
