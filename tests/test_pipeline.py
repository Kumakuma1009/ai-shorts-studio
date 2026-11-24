import unittest,tempfile,random
from pathlib import Path
from pipeline import choose_genre,get_report,GENRES
from stories import plan
class PipelineTests(unittest.TestCase):
 def test_cold_start(self):
  with tempfile.TemporaryDirectory() as d:
   self.assertEqual(get_report(Path(d))['status'],'insufficient_data')
 def test_preference(self):
  r=random.Random(42); report={'status':'recommendation','preferred_genre':'space'}
  results=[choose_genre(report,r) for _ in range(1000)]
  self.assertGreater(results.count('space'),700);self.assertLess(results.count('space'),850)
 def test_genre(self):
  self.assertEqual(plan(42,'space')['title'],'The Moon Library')
