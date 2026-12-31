import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),"..","scripts"))
import site_to_m3u as sm
class SiteToM3UTest(unittest.TestCase):
    def test_media_suffixes(self):
        self.assertTrue(sm.is_direct_media_url("https://cdn.test/video.m3u8?token=x"))
        self.assertTrue(sm.is_direct_media_url("https://cdn.test/video.mp4"))
        self.assertFalse(sm.is_direct_media_url("https://player.test/embed/123"))
        self.assertFalse(sm.is_direct_media_url("https://cdn.test/segment.ts"))
    def test_http_urls(self):
        self.assertTrue(sm.is_http_url("https://example.com/watch"))
        self.assertFalse(sm.is_http_url("javascript:alert(1)"))
        self.assertFalse(sm.is_http_url("not a url"))
    def test_domain_boundary(self):
        ds=["fullmatchreplays.net"]
        self.assertTrue(sm.same_allowed_domain("https://www.fullmatchreplays.net/a",ds))
        self.assertFalse(sm.same_allowed_domain("https://fullmatchreplays.net.evil.test/a",ds))
    def test_title_cleanup(self):
        self.assertEqual(sm.safe_title(" Team A\n vs  Team B "),"Team A vs Team B")
        self.assertEqual(sm.safe_title("A, B"),"A - B")
if __name__=="__main__": unittest.main()
