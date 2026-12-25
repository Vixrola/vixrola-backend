import unittest, tempfile, os, json
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import app
URLS={
 "instagram":"https://www.instagram.com/reel/TEST123/",
 "facebook":"https://www.facebook.com/reel/123456789/",
 "tiktok":"https://www.tiktok.com/@creator/video/123456789",
 "twitter":"https://x.com/creator/status/123456789",
 "pinterest":"https://www.pinterest.com/pin/123456789/",
}
def fake(url,extractor,folder):
 p=Path(folder)/"video.mp4"
 p.write_bytes(b"\x00\x00\x00\x18ftypmp42"+b"test")
 return p
class API(unittest.TestCase):
 def setUp(self):
  app.RATE.clear()
  self.client=TestClient(app.app)
 def test_diagnostics(self):
  cases=[("Requested format is not available",1,False,"unsupported_format"),("video does not pass filter",0,True,"duration_or_live_filter"),("HTTP Error 403: Forbidden",1,True,"access_restricted"),("File is larger than max-filesize",0,True,"size_limit"),("HTTP Error 429",1,True,"rate_limited"),("",0,True,"no_output_file")]
  for message,code,missing,expected in cases:
   self.assertEqual(app.diagnostic_reason(message,code,missing),expected)
 def test_missing_duration_filter(self):
  from yt_dlp.utils import match_filter_func
  f=match_filter_func("!is_live & duration <=? 600")
  self.assertIsNone(f({"id":"x","title":"x"},incomplete=False))
  self.assertIsNotNone(f({"id":"x","title":"x","duration":601},incomplete=False))
  self.assertIsNotNone(f({"id":"x","title":"x","duration":30,"is_live":True},incomplete=False))
 def test_verified_duration(self):
  from types import SimpleNamespace
  for duration,streams,allowed in [(42,["video","audio"],True),(601,["video","audio"],False),("NaN",["video","audio"],False),(12,["video"],False)]:
   payload={"format":{"duration":duration},"streams":[{"codec_type":t} for t in streams]}
   with patch.object(app.subprocess,"run",return_value=SimpleNamespace(stdout=json.dumps(payload).encode())):
    if allowed:self.assertEqual(app.verified_duration("test.mp4"),42)
    else:
     with self.assertRaises(app.HTTPException):app.verified_duration("test.mp4")
 def test_format_selection(self):
  import yt_dlp
  formats=[
   {"format_id":"v","url":"https://example.invalid/v.mp4","ext":"mp4","vcodec":"avc1","acodec":"none","protocol":"https","height":720},
   {"format_id":"a","url":"https://example.invalid/a.m4a","ext":"m4a","vcodec":"none","acodec":"mp4a","protocol":"https","abr":128}]
  with yt_dlp.YoutubeDL({"quiet":True}) as ydl:
   selector=ydl.build_format_selector(app.FORMAT_SELECTOR)
   selected=list(selector({"formats":formats,"has_merged_format":False,"incomplete_formats":False}))
   self.assertTrue(selected)
   self.assertEqual({f["format_id"] for f in selected[0]["requested_formats"]},{"v","a"})
   pin_formats=[
    {"format_id":"hls","url":"https://example.invalid/p.m3u8","ext":"mp4","vcodec":"avc1","acodec":"mp4a","protocol":"m3u8","height":720},
    {"format_id":"direct","url":"https://example.invalid/p.mp4","ext":"mp4","vcodec":"unknown","acodec":"unknown","protocol":"https","height":720}]
   pin_selected=list(selector({"formats":pin_formats,"has_merged_format":True,"incomplete_formats":False}))
   self.assertEqual(pin_selected[0]["format_id"],"direct")
 def test_health(self):
  self.assertEqual(set(self.client.get("/api/health").json()["platforms"]),set(URLS))
 def test_five_platforms(self):
  for platform,url in URLS.items():
   app.RATE.clear()
   with patch.object(app,"extract",fake):
    r=self.client.post("/api/prepare",json={"url":url,"platform":platform,"permission":True})
    self.assertEqual(r.status_code,200,r.text)
    d=r.json(); download=self.client.get(d["download_path"])
    self.assertEqual(download.status_code,200)
    self.assertIn("video/mp4",download.headers["content-type"])
    self.assertEqual(self.client.get(d["download_path"]).status_code,404)
 def test_reject(self):
  for url,platform,permission in [
    ("https://127.0.0.1/a","",True),("https://instagram.com.attacker.test/reel/abc","",True),
    ("https://instagram.com@attacker.test/reel/abc","",True),
    ("https://www.instagram.com:444/reel/abc","",True),
    ("https://www.instagram.com/creator/","",True),
    (URLS["instagram"],"twitter",True),(URLS["instagram"],"",False)]:
   r=self.client.post("/api/prepare",json={"url":url,"platform":platform,"permission":permission})
   self.assertEqual(r.status_code,400,r.text)
 def test_pages(self):
  for page in ["/"]+["/"+p+"-video-downloader/" for p in URLS]:
   r=self.client.get(page);self.assertEqual(r.status_code,200)
   self.assertIn('id="permission"',r.text)
 def test_disabled_by_default(self):
  with patch.dict(os.environ,{"VIX_ENABLE_DOWNLOADS":"0"}),patch.object(app,"extract",side_effect=AssertionError("Extractor must not run")):
   r=self.client.post("/api/prepare",json={"url":URLS["instagram"],"platform":"instagram","permission":True})
   self.assertEqual(r.status_code,503)
   self.assertFalse(self.client.get("/api/health").json()["downloads_enabled"])
 def test_support_pages(self):
  for path in ("about","contact","privacy-policy","terms","disclaimer","copyright","dmca"):
   r=self.client.get("/"+path+"/")
   self.assertEqual(r.status_code,200)
   self.assertIn("noindex",r.text)
   self.assertIn("info@vixrola.com",r.text)
 def test_origin(self):
  r=self.client.post("/api/prepare",headers={"Origin":"https://evil.example"},json={"url":URLS["instagram"],"permission":True})
  self.assertEqual(r.status_code,403)
 def test_extract_max_downloads_exit_101(self):
  class FakeProc:
   def __init__(self,cmd,stdout,stderr,env,start_new_session):
    self.returncode=101
    out_arg=cmd[cmd.index("--output")+1]
    (Path(out_arg).parent/"video.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42"+b"test")
    stdout.write(b"[info] Maximum number of downloads reached, stopping due to --max-downloads\n")
    stdout.flush()
   def __enter__(self):return self
   def __exit__(self,*args):return False
   def poll(self):return self.returncode
  with tempfile.TemporaryDirectory() as td:
   with patch.object(app.subprocess,"Popen",FakeProc),patch.object(app,"verified_duration",return_value=12.0):
    result=app.extract(URLS["instagram"],"Instagram",td)
    self.assertTrue(result.is_file())
  class FakeBadProc(FakeProc):
   def __init__(self,cmd,stdout,stderr,env,start_new_session):
    self.returncode=101
    out_arg=cmd[cmd.index("--output")+1]
    (Path(out_arg).parent/"video.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42"+b"test")
    stdout.write(b"Aborting due to filter\n")
    stdout.flush()
  with tempfile.TemporaryDirectory() as td:
   with patch.object(app.subprocess,"Popen",FakeBadProc):
    with self.assertRaises(app.HTTPException) as ctx:
     app.extract(URLS["instagram"],"Instagram",td)
    self.assertEqual(ctx.exception.status_code,422)
 def test_facebook_share_validation_and_resolve(self):
  for share in ("https://www.facebook.com/share/r/19h16iVpNt/","https://www.facebook.com/share/v/abc123XYZ/"):
   name,_,norm=app.validate(share,"facebook")
   self.assertEqual(name,"facebook")
   self.assertTrue(norm.startswith("https://www.facebook.com/share/"))
  from urllib.error import HTTPError
  from email.message import Message
  def fake_redirect(location):
   hdrs=Message(); hdrs["Location"]=location
   class DummyOpener:
    def open(self,req,timeout=8):
     raise HTTPError(req.full_url,302,"Found",hdrs,None)
   return DummyOpener()
  with patch.object(app,"build_opener",return_value=fake_redirect("https://www.facebook.com/reel/2350211159074810/?rdid=x")):
   self.assertEqual(app.resolve_facebook_share("https://www.facebook.com/share/r/19h16iVpNt/"),"https://www.facebook.com/reel/2350211159074810/")
  with patch.object(app,"build_opener",return_value=fake_redirect("https://evil.example/reel/123/")):
   with self.assertRaises(app.HTTPException) as ctx:
    app.resolve_facebook_share("https://www.facebook.com/share/r/19h16iVpNt/")
   self.assertEqual(ctx.exception.status_code,400)
  with patch.object(app,"build_opener",return_value=fake_redirect("https://www.facebook.com/share/r/loop/")):
   with self.assertRaises(app.HTTPException) as ctx:
    app.resolve_facebook_share("https://www.facebook.com/share/r/19h16iVpNt/")
   self.assertEqual(ctx.exception.status_code,400)
if __name__=="__main__":unittest.main(verbosity=2)
