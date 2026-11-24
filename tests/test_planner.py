import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from planner import reserve,gemini,validate
from stories import plan
class PlannerTests(unittest.TestCase):
    def test_duplicate(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'history.sqlite3'; reserve(p,seed=7)
            with self.assertRaises(ValueError): reserve(p,seed=7)
    def test_opt_in(self):
        with patch.dict('os.environ',{},clear=True),patch('urllib.request.urlopen') as call:
            with self.assertRaises(ValueError): gemini(1,[])
            call.assert_not_called()
    def test_validation(self):
        p=plan(7); p['captions']=[list(x) for x in p['captions']]
        self.assertEqual(validate(p,7)['planner'],'gemini')
        p['captions'][0]=['{bad}']
        with self.assertRaises(ValueError): validate(p,7)
