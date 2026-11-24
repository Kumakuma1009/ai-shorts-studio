import unittest,tempfile,sqlite3
from pathlib import Path
from unittest.mock import MagicMock
from analytics import collect,recommend
class AnalyticsTests(unittest.TestCase):
 def test_sparse(self):
  self.assertEqual(recommend([{'video':'a','views':1000,'averageViewPercentage':90}],{'a':'horror'})['status'],'insufficient_data')
 def test_preference(self):
  rows=[{'video':str(i),'views':1000,'averageViewPercentage':90 if i<5 else 50} for i in range(10)]
  self.assertEqual(recommend(rows,{str(i):'horror' if i<5 else 'fantasy' for i in range(10)})['preferred_genre'],'horror')
 def test_collect(self):
  s=MagicMock();s.reports().query().execute.return_value={'columnHeaders':[{'name':n} for n in ['video','views','averageViewPercentage']], 'rows':[['x',200,75]]}
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'a.db';collect(path,s,'2026-10-01','2026-10-28');collect(path,s,'2026-10-01','2026-10-28')
   with sqlite3.connect(path) as c:self.assertEqual(c.execute('select count(*) from analytics').fetchone()[0],1)
