import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import studio
class StudioTests(unittest.TestCase):
    def test_plan_and_subtitles(self):
        self.assertEqual(studio.DURATION,18)
        self.assertEqual(studio.SHOTS[0].art,studio.SHOTS[-1].art)
        self.assertEqual(studio.SHOTS[0].zoom_start,studio.SHOTS[-1].zoom_end)
        self.assertEqual(studio.subtitles().count('Dialogue:'),len(studio.SHOTS))
        self.assertIn(r'This station opens\Nonce a century.',studio.subtitles())
    def test_local_is_default_and_creates_three_images(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            with patch.object(studio,'flux_image') as remote:
                result=studio.make_art(folder,request_flux=False)
            remote.assert_not_called()
            self.assertEqual(result['image_provider'],'local_original')
            self.assertEqual(result['workers_ai_requests_attempted'],0)
            self.assertEqual(len(list(folder.glob('scene-*.png'))),3)
    def test_flux_requires_explicit_free_plan_confirmation(self):
        with patch.dict('os.environ',{},clear=True):
            with patch.object(studio,'flux_image') as remote:
                with self.assertRaises(ValueError): studio.make_art(Path('.'),request_flux=True)
            remote.assert_not_called()
    def test_cloudflare_quota_error_falls_back(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.dict('os.environ',{'CF_ACCOUNT_ID':'1'*32,'CF_API_TOKEN':'test-token','CF_WORKERS_FREE_CONFIRMED':'1'},clear=True):
                with patch.object(studio,'flux_image',side_effect=studio.FluxUnavailable('Workers AI HTTP 429')):
                    result=studio.make_art(Path(temp),request_flux=True)
            self.assertEqual(result['image_provider'],'local_original')
            self.assertEqual(result['workers_ai_requests_attempted'],1)
            self.assertIn('429',result['fallback_reason'])
if __name__=='__main__': unittest.main()
