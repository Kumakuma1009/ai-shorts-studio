import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
import publish
class PublishTests(unittest.TestCase):
 def test_dry_run(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t); (p/'short.mp4').write_bytes(b'test'); (p/'manifest.json').write_text(json.dumps(dict(title='Test',description='Original fiction',hashtags=['#Shorts'])))
   with patch('studio.verify_video'):
    result=publish.publish(p,p/'ledger.db'); self.assertEqual(result['body']['status']['privacyStatus'],'private'); self.assertFalse((p/'ledger.db').exists())
    with patch.dict('os.environ',{},clear=True):
     with self.assertRaises(RuntimeError): publish.publish(p,p/'ledger.db',True)
