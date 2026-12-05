import json
import unittest
from pathlib import Path
from agent.core import apply_observations, public_feed
from agent.markets import assess_candidate, can_recommend, discovery_task, weekly_markets, zillow_link, zillow_listing_url
from agent.research import OBSERVATION
from agent.run import research_listings, status_pending

URL='https://www.zillow.com/homedetails/1-Main-St/12345_zpid/'
SCHOOL='https://district.example/boundaries'
CRITERIA=json.loads((Path(__file__).resolve().parents[1]/'config/criteria.example.json').read_text())


def observation(region='austin',address='123 Main St, Austin, TX 78701',**values):
    row={'address':address,'region':region,'status':'active','source_url':URL,'evidence':'Current status Active',
         'conflict':False,'price_usd':950000,'price_evidence':'Listed for $950,000','area':2800,
         'property_evidence':'Living area 2800 square feet','beds':4,'baths':3,'lot':7000,'garage':2,
         'school_district':'Example ISD','school_source_url':SCHOOL,'school_evidence':'Example ISD attendance boundaries'}
    row.update(values)
    return row


class ExpandedMarketTests(unittest.TestCase):
    def test_existing_markets_and_explicit_profiles_are_retained_once(self):
        legacy=['Seattle Eastside single-family','South Bay single-family','Seattle/South Bay multifamily']
        jobs=weekly_markets(legacy,CRITERIA)
        self.assertEqual(jobs[:3],legacy)
        self.assertEqual([p['id'] for p in jobs[3:]],['sea_south_eastside','ny_scarsdale','ny_north_shore','nj_bergen','nj_palisades_duplex','austin_metro','austin_north','austin_westwood'])
        self.assertEqual(len(weekly_markets(jobs,CRITERIA)),11)

    def test_seattle_discovery_searches_all_requested_areas_with_existing_criteria(self):
        market=next(row for row in CRITERIA['discovery_markets'] if row['id']=='sea_south_eastside')
        task=discovery_task(market,{**CRITERIA,'listing_source':'zillow'},'2026-12-11')
        for text in ('Newport Hills','Somerset','Newcastle','Renton','Kennydale','exact street address',
                     'elementary, middle and high','"min_living_sqft": 3000','"min_lot_sqft": 7000','"min_garage_spaces": 3'):
            self.assertIn(text,task)
        self.assertNotIn('For New Jersey',task)

    def test_new_schema_regions_do_not_remove_original_regions(self):
        self.assertEqual(set(OBSERVATION['properties']['region']['enum']),{'sea','bay','mf','ny','nj','austin'})
        for region,address in [('ny','1 Main St, Scarsdale, NY 10583'),('nj','1 Main St, Tenafly, NJ 07670'),('austin','1 Main St, Austin, TX 78701')]:
            rows,_,errors=apply_observations([], [observation(region,address)], {URL,SCHOOL}, '2026-12-02',True,True)
            self.assertFalse(errors);self.assertEqual(rows[0]['region'],region)

    def test_wrong_state_and_wrong_requested_region_never_create_home(self):
        rows,_,errors=apply_observations([], [observation('ny')], {URL}, '2026-12-02',True,True)
        self.assertFalse(rows);self.assertTrue(errors)
        rows,_,errors,_=research_listings(None,[],[],'','2026-12-02',True,
            fetched=({'observations':[observation('sea','1 Main St, Seattle, WA 98103')]},{URL}),
            criteria=CRITERIA,market_profile=CRITERIA['discovery_markets'][-1])
        self.assertFalse(rows);self.assertIn('requested market',errors[0]['reason'])

    def test_austin_uses_living_not_lot_and_boundary_values(self):
        base={'region':'austin','address':'1 Main St, Austin, TX 78701','price_usd':1500000,'area':2500,'lot':10000}
        self.assertFalse(can_recommend(base,CRITERIA))
        base['school_context']={'assignment_verified':True,'assignments':{
            'elementary':{'rating':8},'middle':{'rating':8},'high':{'rating':9}}}
        self.assertTrue(can_recommend(base,CRITERIA))
        failed={**base,'school_context':{'assignment_verified':True,'assignments':{
            'elementary':{'rating':10},'middle':{'rating':10},'high':{'rating':8}}}}
        self.assertFalse(can_recommend(failed,CRITERIA))
        for patch in [{'area':2499},{'area':None},{'price_usd':1500001},{'price_usd':None}]:
            candidate={**base,**patch};self.assertFalse(can_recommend(candidate,CRITERIA))
        self.assertEqual(assess_candidate({**base,'area':None},CRITERIA)['classification'],'unverified')
        self.assertFalse(can_recommend({**base,'area':None},{}))  # Safe before private criteria migration.

    def test_ny_nj_budgets_and_nj_room_counts(self):
        for region,state,ceiling in [('ny','NY',2500000),('nj','NJ',2000000)]:
            row={'region':region,'address':f'1 Main St, Local, {state} 10000',
                 'price_usd':1000000,'area':None,'beds':4,'baths':2}
            self.assertTrue(can_recommend(row,CRITERIA))
            self.assertTrue(can_recommend({**row,'price_usd':ceiling},CRITERIA))
            self.assertFalse(can_recommend({**row,'price_usd':999999},CRITERIA))
            self.assertFalse(can_recommend({**row,'price_usd':ceiling+1},CRITERIA))
        for patch in ({'beds':3},{'baths':1.5},{'baths':None}):
            self.assertFalse(can_recommend({**row,**patch},CRITERIA))
        self.assertTrue(can_recommend({'region':'sea'},CRITERIA))

    def test_same_day_status_is_only_reused_for_current_source(self):
        row={'status_checked_at':'2026-12-02','status_source_url':'https://broker.example/listing'}
        self.assertTrue(status_pending(row, CRITERIA, '2026-12-02', False))
        self.assertFalse(status_pending({**row,'status_source_url':URL}, CRITERIA, '2026-12-02', False))
        self.assertFalse(status_pending(row, {}, '2026-12-02', False))

    def test_zillow_source_gate_requires_specific_grounded_listing(self):
        other='https://www.zillow.com.example.com/homedetails/1-Main-St/12345_zpid/'
        self.assertFalse(zillow_listing_url(other))
        self.assertTrue(zillow_listing_url(URL))
        self.assertEqual(zillow_link('Test st',other,URL),URL)
        rows,_,_,_=research_listings(None,[],[],'','2026-12-02',True,
            fetched=({'observations':[observation(source_url=other)]},{other}),criteria=CRITERIA)
        self.assertEqual(rows,[])
        rows,_,_,_=research_listings(None,[],[],'','2026-12-02',True,
            fetched=({'observations':[observation('ny','1 Main St, Scarsdale, NY 10583')]},{URL,SCHOOL}),criteria=CRITERIA)
        self.assertEqual(rows[0]['listing_url'],URL)
        self.assertEqual(public_feed(rows,'2026-12-02',[])['listings'][0]['listing_url'],URL)

    def test_unverified_numeric_values_do_not_become_recommendations(self):
        row=observation(price_evidence='',property_evidence='')
        rows,_,_,_=research_listings(None,[],[],'','2026-12-02',True,
            fetched=({'observations':[row]},{URL,SCHOOL}),criteria=CRITERIA,
            market_profile=CRITERIA['discovery_markets'][-1])
        self.assertFalse(rows)

    def test_school_context_requires_retrieved_source_and_never_confirms_assignment(self):
        rows,_,_=apply_observations([], [observation()], {URL}, '2026-12-02',True,True)
        self.assertNotIn('school_context',rows[0])
        rows,_,_=apply_observations([], [observation()], {URL,SCHOOL}, '2026-12-02',True,True)
        self.assertFalse(rows[0]['school_context']['assignment_verified'])
        self.assertIn('배정·점수 미확정',rows[0]['line'][0]);self.assertEqual(rows[0]['match'],'unverified')
        rows[0]['private_owner']='SECRET';export=public_feed(rows,'2026-12-02',[])['listings'][0]
        self.assertIn('school_context',export);self.assertNotIn('private_owner',export)

    def test_new_pending_excluded_but_existing_pending_status_is_preserved(self):
        fetched=({'observations':[observation(status='pending')]},{URL,SCHOOL})
        rows,_,errors,_=research_listings(None,[],[],'','2026-12-02',True,fetched=fetched,criteria=CRITERIA)
        self.assertFalse(rows);self.assertIn('not verified active',errors[0]['reason'])
        old={'id':'one','address':observation()['address'],'region':'austin','status':'active','origin':'agent'}
        rows,_,_,_=research_listings(None,[old],[],'','2026-12-02',True,fetched=fetched,criteria=CRITERIA)
        self.assertEqual(rows[0]['status'],'pending');self.assertFalse(can_recommend({**rows[0],'area':None},CRITERIA))

    def test_austin_prompt_has_explicit_limits_no_bay_expansion_exception(self):
        task=discovery_task(CRITERIA['discovery_markets'][-3],CRITERIA,'2026-12-02')
        self.assertIn('region=austin',task);self.assertIn('2500',task);self.assertIn('1500000',task);self.assertIn('Eanes ISD',task)
        north=discovery_task(CRITERIA['discovery_markets'][-2],CRITERIA,'2026-12-02')
        self.assertIn('Cedar Park',north);self.assertIn('Round Rock',north)
        self.assertIn('No expansion or budget exceptions',task);self.assertNotIn('three_bedroom',task)
        self.assertIn('8, 8 and 9',task)
        westwood=discovery_task(CRITERIA['discovery_markets'][-1],CRITERIA,'2026-12-04')
        self.assertIn('zoned to Westwood High School',westwood)


    def test_westwood_discovery_exports_only_address_verified_passing_schools(self):
        from unittest.mock import patch
        address='9200 Ashton Rdg, Austin, TX 78750'
        district='https://www.roundrockisd.org/page/school-boundaries-and-maps'
        ratings=[('elementary','Laurel Mountain Elementary School',10,'5887-Laurel-Mountain-Elementary-School'),
                 ('middle','Canyon Vista Middle School',10,'5885-Canyon-Vista-Middle-School'),
                 ('high','Westwood High School',9,'5884-Westwood-High-School')]
        schools=[{'level':level,'name':name,'rating':score,'rating_evidence':f'{score}/10',
                  'rating_url':f'https://www.greatschools.org/texas/austin/{slug}/'}
                 for level,name,score,slug in ratings]
        row=observation(address=address,school_district='Round Rock ISD',school_source_url=district,
                        school_evidence='Laurel Mountain, Canyon Vista, Westwood',school_address=address,
                        assigned_schools=schools)
        sources={URL,district,*(s['rating_url'] for s in schools)}
        westwood=CRITERIA['discovery_markets'][-1]
        with patch('agent.austin_schools.westwood_boundary', return_value=True):
            rows,_,errors,_=research_listings(None,[],[],'','2026-12-04',True,
                fetched=({'observations':[row]},sources),criteria=CRITERIA,market_profile=westwood)
        self.assertFalse(errors)
        self.assertTrue(can_recommend(rows[0],CRITERIA))
        context=public_feed(rows,'2026-12-04',[])['listings'][0]['school_context']
        self.assertTrue(context['assignment_verified'])
        self.assertEqual(context['assignments']['high']['rating'],9)
        for changed in ({'school_address': '9201 Ashton Rdg, Austin, TX 78750'},
                        {'assigned_schools': schools[:-1]+[{**schools[-1], 'rating':8, 'rating_evidence':'8/10'}]}):
            with patch('agent.austin_schools.westwood_boundary',return_value=True):
                rows,_,_,_=research_listings(None,[],[],'','2026-12-04',True,
                    fetched=({'observations':[{**row,**changed}]},sources),criteria=CRITERIA,market_profile=westwood)
                self.assertFalse(rows)

class DuplexDiscoveryTests(unittest.TestCase):
    def test_only_whole_buildings_in_the_requested_towns_are_published(self):
        profile=next(p for p in CRITERIA['discovery_markets'] if p['id']=='nj_palisades_duplex')
        valid=observation('nj','511 4th Street, Palisades Park, NJ 07650',
                          price_usd=1299000,price_evidence='$1,299,000',area=None,
                          duplex_evidence='side-by-side two-family home')
        half={**valid,'address':'512 4th Street, Palisades Park, NJ 07650',
              'duplex_evidence':'one side of a two-family home'}
        outside={**valid,'address':'1 Cedar Avenue, Newark, NJ 07102'}
        above_budget={**valid,'address':'513 4th Street, Palisades Park, NJ 07650','price_usd':2200000}
        rows,_,errors,_=research_listings(None,[],[],'task','2026-12-04',allow_new=True,
            fetched=({'observations':[valid,half,outside,above_budget]}, {URL}),
            criteria=CRITERIA,market_profile=profile)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['unit_count'],2)
        self.assertEqual(public_feed(rows,'2026-12-04',[])['listings'][0]['property_type'],'multifamily')
        self.assertEqual(len(errors),3)


class ExpandedWeeklyFlowTests(unittest.TestCase):
    def test_weekly_runner_executes_old_and_all_new_profiles(self):
        import copy
        import tempfile
        from unittest.mock import patch
        from agent.core import atomic_json
        from agent.run import run
        with tempfile.TemporaryDirectory() as directory:
            state=Path(directory)
            rows=[{'id':'old','region':'sea','address':'1 Main St, Seattle, WA 98103',
                   'url':URL,'status_source_url':URL,'status':'active','status_checked_at':'2026-12-02'},
                  {'id':'older','region':'sea','address':'2 Main St, Seattle, WA 98103',
                   'url':URL,'status':'active','status_checked_at':'2026-12-01'}]
            atomic_json(state/'rows.json',rows);atomic_json(state/'criteria.json',CRITERIA)
            config={'state_dir':str(state),'listings_path':str(state/'rows.json'),
                    'criteria_path':str(state/'criteria.json'),'public_repository':'/unused',
                    'site_url':'https://example.com','feed_readback_url':'https://example.com/main/feed.json',
                    'markets':['Seattle existing scope'],'max_requests_per_run':9,'recipients':['test@example.com']}
            with patch('agent.run.today',return_value='2026-12-02'), \
                 patch('agent.run.Researcher') as researcher,patch('agent.run.publish'), \
                 patch('agent.run.subprocess.check_output',return_value='a'*40), \
                 patch('agent.run.read_public_json',side_effect=[{'as_of':'2026-12-02'},{'listings':copy.deepcopy(rows)}]), \
                 patch('agent.run.send_report',return_value={'state':'accepted'}):
                researcher.return_value.ask.return_value=({'observations':[],'coverage':['searched; no verified observations']},set())
                result=run(config,'weekly')
                tasks=[call.args[0] for call in researcher.return_value.ask.call_args_list]
                self.assertEqual(result['markets_total'],9)
                self.assertEqual(result['markets_completed'],9)
                self.assertTrue(any('Seattle existing scope' in t for t in tasks))
                self.assertEqual(sum('region=sea' in t for t in tasks),1)
                self.assertEqual(sum('region=ny' in t for t in tasks),2)
                self.assertEqual(sum('region=nj' in t for t in tasks),2)
                self.assertEqual(sum('region=austin' in t for t in tasks),3)
                self.assertEqual(len(tasks),9)
                self.assertTrue(any('이월' in line for line in result['coverage']))
                self.assertFalse(result['errors'])


if __name__=='__main__':unittest.main()
