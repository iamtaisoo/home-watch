"""Private asset comparisons: compute asking samples only from eligible individual ads."""
from datetime import date
from statistics import mean, median
from .core import grounded
from .research import BRIEF_SCHEMA, NUM, STR, schema


TRADE = schema({'contract_date': STR, 'exclusive_sqm': NUM, 'type': STR, 'floor': NUM,
                'price_krw': NUM, 'cancelled': {'type': 'boolean'}, 'source_url': STR, 'evidence': STR})
ASK = schema({'listing_id': STR, 'physical_id': STR, 'observed_date': STR, 'exclusive_sqm': NUM,
              'type': STR, 'price_krw': NUM, 'status': STR, 'tenure': STR, 'source_url': STR, 'evidence': STR})
ASSET = schema({'id': STR, 'type_mapping_url': STR, 'type_mapping_evidence': STR,
                'transactions': {'type': 'array', 'items': TRADE}, 'asking': {'type': 'array', 'items': ASK},
                'limitations': {'type': 'array', 'items': STR}})
PORTFOLIO_SCHEMA = schema({'assets': {'type': 'array', 'items': ASSET}, 'news': BRIEF_SCHEMA,
                           'coverage': {'type': 'array', 'items': STR}})


def eligible_age(value, as_of, maximum):
    try:
        days = (date.fromisoformat(as_of) - date.fromisoformat(value)).days
        return 0 <= days <= maximum
    except (ValueError, TypeError):
        return False


def summarize(result, sources, assets, as_of):
    lines = []
    byid = {x['id']: x for x in result.get('assets', [])}
    for target in assets:
        item = byid.get(target['id'], {})
        lines.append(target['label'])
        trades = [t for t in item.get('transactions', []) if not t.get('cancelled') and
                  eligible_age(t.get('contract_date'), as_of, 365) and
                  isinstance(t.get('price_krw'), (int, float)) and t['price_krw'] > 0 and
                  grounded(t.get('source_url', ''), t.get('evidence', ''), sources)]
        exact_type = target.get('type')
        mapped = grounded(item.get('type_mapping_url', ''), item.get('type_mapping_evidence', ''), sources)
        if exact_type:
            trades = [t for t in trades if t.get('type') == exact_type]
        if not trades:
            lines.append('검증된 동일 유형 최근 실거래 없음/자료 접근 불가. 0원으로 해석하지 않습니다.')
        for trade in trades[:5]:
            lines += [f'실거래 {trade["contract_date"]}: {trade["price_krw"] / 100000000:.2f}억원 · {trade["exclusive_sqm"]}㎡ · {trade["type"]}', trade['source_url']]
        physical = set()
        asks = []
        for ad in item.get('asking', []):
            pid = ad.get('physical_id')
            if (not pid or pid in physical or ad.get('status') != 'active' or ad.get('tenure') != 'sale' or
                not eligible_age(ad.get('observed_date'), as_of, 30) or
                not isinstance(ad.get('price_krw'), (int, float)) or ad['price_krw'] <= 0 or
                not grounded(ad.get('source_url', ''), ad.get('evidence', ''), sources) or
                (exact_type and (not mapped or ad.get('type') != exact_type))):
                continue
            physical.add(pid); asks.append(ad)
        if asks:
            prices = [x['price_krw'] for x in asks]
            lines.append(f'중복 제거한 매매 호가 관측 {len(prices)}건: 평균 {mean(prices)/1e8:.2f}억원 · 중앙값 {median(prices)/1e8:.2f}억원 · 범위 {min(prices)/1e8:.2f}–{max(prices)/1e8:.2f}억원')
            lines.extend(x['source_url'] for x in asks[:5])
        else:
            lines.append('동일 타입·현재 매매·물건 중복 제거를 확인한 호가 표본이 없어 평균가격은 미산출입니다.')
        lines.extend(item.get('limitations', [])[:4])
    return lines


def research(researcher, targets, instructions, as_of):
    import json
    output, stories, coverage, seen_news = [], [], [], set()
    for target in targets:
        task = f'Today {as_of}. Korean private portfolio research. No owner identity, exact building/unit or private parcel identifiers in outputs. Research only this ONE target and public comparables:\n' + json.dumps([target], ensure_ascii=False) + '\n' + instructions + '''
Return at most 3 recent trades and 5 current sale asking ads for this target. Each must have a retrieved
source_url and short literal evidence. Prefer MOLIT original sale records; label republisher-only
observations. Exclude cancelled transactions. Never invent physical_id: use one only if the source
establishes a deduplicated physical property. Do not treat ad count as unique physical property count.
Exact B/C type comparisons require retrieved floorplan/type mapping evidence. No averaging snippets,
platform estimates or mixed types. Return empty arrays and explicit limitations when data is inaccessible.
Hannam land area is not exclusive floor area. Detached house comparables must not mix apartments,
villas, bare land, commercial buildings or rights premiums. No total asset valuation or parcel uplift.
News: at most 2 stories, last 7 days, extend to 30; actual publication dates and proposal/approval/construction stages.'''
        try:
            result, sources = researcher.ask(task, PORTFOLIO_SCHEMA, 'private_portfolio')
        except Exception as error:
            # One inaccessible asset must not discard the other assets' evidence.
            output += [target['label'], '조사 응답 실패 · 가격을 추정하지 않습니다.']
            coverage.append(target['label'] + ': ' + type(error).__name__)
            continue
        output.extend(summarize(result, sources, [target], as_of))
        coverage.extend(result.get('coverage', []))
        for story in result.get('news', {}).get('stories', []):
            if (story.get('url') not in seen_news and eligible_age(story.get('published_date'), as_of, 30)
                    and grounded(story.get('url', ''), story.get('evidence', ''), sources)):
                stories.append(story)
                seen_news.add(story['url'])
    return {'notes': output, 'stories': stories, 'coverage': coverage}
