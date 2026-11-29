import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agent.research import Researcher, ResearchError, BRIEF_SCHEMA


class ResearchUsageTests(unittest.TestCase):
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
