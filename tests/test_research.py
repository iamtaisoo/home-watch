import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agent.research import Researcher, ResearchError, BRIEF_SCHEMA, extract_evidence


class ResearchUsageTests(unittest.TestCase):
    def test_open_and_find_urls_are_evidence_but_failed_or_model_only_urls_are_not(self):
        output = [
            {'type':'web_search_call','status':'completed','action':{'type':'open_page','url':'https://broker.example/one'}},
            {'type':'web_search_call','status':'completed','action':{'type':'find_in_page','url':'https://broker.example/two'}},
            {'type':'web_search_call','status':'failed','action':{'type':'open_page','url':'https://failed.example'}},
            {'type':'message','content':[{'type':'output_text','text':'{"source_url":"https://invented.example"}'}]}]
        text, sources, searched = extract_evidence(output)
        self.assertEqual(sources, {'https://broker.example/one','https://broker.example/two'})
        self.assertTrue(searched)
        self.assertIn('invented.example', text)
        self.assertNotIn('https://invented.example', sources)

    def test_incomplete_paid_response_is_recorded_without_applying_it(self):
        response = {'id': 'incomplete-test', 'status': 'incomplete', 'output': [],
                    'usage': {'input_tokens': 100, 'output_tokens': 200}}
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict('os.environ', {'OPENAI_API_KEY': 'unit-test-placeholder'}), \
             patch('agent.research.urllib.request.urlopen', return_value=io.BytesIO(json.dumps(response).encode())) as opened:
            researcher = Researcher(Path(directory))
            with self.assertRaises(ResearchError):
                researcher.ask('test', BRIEF_SCHEMA, 'test')
            usage = json.loads((Path(directory) / 'usage.json').read_text())
            self.assertEqual(usage[0]['status'], 'incomplete')
            self.assertEqual(usage[0]['usage']['output_tokens'], 200)
            self.assertNotIn('unit-test-placeholder', (Path(directory) / 'research-01.json').read_text())
            self.assertEqual(json.loads(opened.call_args.args[0].data)['reasoning']['effort'], 'low')


if __name__ == '__main__':
    unittest.main()
