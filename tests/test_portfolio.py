import unittest
from unittest.mock import Mock
from agent.portfolio import research, summarize
from agent.research import ResearchError


class PortfolioTests(unittest.TestCase):
    def test_failed_asset_does_not_discard_other_assets(self):
        targets = [{'id': 'one', 'label': '첫 자산', 'type': '88B'},
                   {'id': 'two', 'label': '둘째 자산', 'type': '88C'}]
        researcher = Mock()
        researcher.ask.side_effect = [ResearchError('incomplete'),
            ({'assets': [{'id': 'two', 'transactions': [], 'asking': [],
                         'limitations': ['확인된 둘째 자산 제한']}], 'coverage': []}, set())]
        result = research(researcher, targets, '', '2026-11-29')
        self.assertEqual(researcher.ask.call_count, 2)
        self.assertIn('확인된 둘째 자산 제한', result['notes'])
        self.assertTrue(any('조사 응답 실패' in x for x in result['notes']))
        self.assertNotIn('"id": "two"', researcher.ask.call_args_list[0].args[0])

    def test_asking_average_excludes_duplicates_wrong_type_and_stale_ads(self):
        url = 'https://broker.example/asset'
        ad = {'physical_id': 'physical-one', 'observed_date': '2026-11-29', 'type': '88B',
              'price_krw': 1000000000, 'status': 'active', 'tenure': 'sale',
              'source_url': url, 'evidence': 'Current sale asking price'}
        item = {'id': 'one', 'type_mapping_url': url, 'type_mapping_evidence': '88B floorplan mapping',
                'asking': [ad, dict(ad, price_krw=2000000000),
                           dict(ad, physical_id='wrong-type', type='88C'),
                           dict(ad, physical_id='old', observed_date='2026-01-01')]}
        notes = summarize({'assets': [item]}, {url}, [{'id': 'one', 'label': '자산', 'type': '88B'}], '2026-11-29')
        self.assertTrue(any('관측 1건: 평균 10.00억원' in x for x in notes))


if __name__ == '__main__':
    unittest.main()
