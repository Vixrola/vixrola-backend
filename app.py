"""Single-video preview/download service. Run behind HTTPS and restricted egress."""
import os, re, secrets, subprocess, sys, tempfile, time, threading, shutil, asyncio, signal
from contextlib import asynccontextmanager, suppress
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode, urlunsplit
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.middleware.cors import CORSMiddleware

BASE=Path(__file__).resolve().parent
ROOT=Path(tempfile.mkdtemp(prefix="vixrola-media-",dir=os.environ.get("VIX_TEMP_DIR", tempfile.gettempdir())))
MAX=50*1024*1024
TTL=600
LOCK=threading.Lock()
SLOTS=threading.BoundedSemaphore(2)
JOBS={}
RATE=defaultdict(deque)
PLATFORMS={
 "instagram": ({"www.instagram.com","instagram.com"}, r"/(?:p|reel|reels|tv)/[A-Za-z0-9_-]+/?", "Instagram"),
 "facebook": ({"www.facebook.com","facebook.com","m.facebook.com"}, r"/(?:watch/?|reel/[0-9]+/?|[A-Za-z0-9_.-]+/videos/[0-9]+/?)", "facebook,facebook:reel"),
 "tiktok": ({"www.tiktok.com","tiktok.com"}, r"/@[A-Za-z0-9_.-]+/video/[0-9]+/?", "TikTok"),
 "twitter": ({"www.twitter.com","twitter.com","mobile.twitter.com","www.x.com","x.com"}, r"/(?:[A-Za-z0-9_]+/status/[0-9]+/?|i/web/status/[0-9]+/?)", "twitter"),
 "pinterest": ({"www.pinterest.com","pinterest.com"}, r"/pin/[0-9]+/?", "Pinterest")
}
@asynccontextmanager
async def lifespan(_):
    async def janitor():
        while True:
            await asyncio.sleep(30)
            with LOCK: clean()
    task=asyncio.create_task(janitor())
    try: yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError): await task
        with LOCK:
            for folder,_,_ in JOBS.values():shutil.rmtree(folder,ignore_errors=True)
            JOBS.clear()
        shutil.rmtree(ROOT,ignore_errors=True)
app=FastAPI(lifespan=lifespan,title="Vixrola video service",docs_url=None,redoc_url=None,openapi_url=None)
app.add_middleware(CORSMiddleware,allow_origins=["https://vixrola.com","https://www.vixrola.com"],allow_methods=["POST","GET"],allow_headers=["Content-Type"],allow_credentials=False)
class Input(BaseModel):
    url: str = Field(max_length=2048)
    platform: str = Field(default="",max_length=10)
    permission: bool

def validate(raw, expected=""):
    if not raw or any(ord(c)<33 or c=="\\" for c in raw):
        raise HTTPException(400,"Invalid video link.")
    try:
        u=urlsplit(raw)
        if u.scheme!="https" or u.username or u.password or u.port or not u.hostname:
            raise ValueError()
    except ValueError:
        raise HTTPException(400,"Use a valid HTTPS video link.")
    for name,(hosts,pattern,extractor) in PLATFORMS.items():
        if u.hostname in hosts:
            if expected and name!=expected:
                raise HTTPException(400,"Link does not match this platform.")
            if not re.fullmatch(pattern,u.path):
                raise HTTPException(400,"Use a link to one video, not a profile or playlist.")
            if name=="facebook" and u.path.rstrip("/") in ("/watch","") and not re.search(r"(?:^|&)v=[0-9]+(?:&|$)",u.query):
                raise HTTPException(400,"Use a Facebook video link.")
            query = ""
            if name=="facebook" and u.path.rstrip("/") == "/watch":
                ids=parse_qs(u.query).get("v",[])
                if len(ids)!=1 or not ids[0].isdigit():
                    raise HTTPException(400,"Invalid Facebook video ID.")
                query=urlencode({"v":ids[0]})
            return name,extractor,urlunsplit(("https",u.hostname,u.path,query,""))
    raise HTTPException(400,"Unsupported platform.")

def clean():
    now=time.monotonic()
    for token,(folder,_,expiry) in list(JOBS.items()):
        if expiry<=now:
            JOBS.pop(token,None); shutil.rmtree(folder,ignore_errors=True)
    for ip,q in list(RATE.items()):
        while q and now-q[0]>=60:q.popleft()
        if not q: RATE.pop(ip,None)

def rate(ip):
    with LOCK:
        clean()
        q=RATE[ip]
        if len(q)>=4 or len(JOBS)>=30:
            raise HTTPException(429,"Service is busy. Try again shortly.")
        q.append(time.monotonic())

def extract(url, extractor, folder):
    # No cookies, credentials, custom proxies, impersonation, arbitrary extractor,
    # user command flags, playlist downloading, or bypass of access restrictions.
    dest=str(Path(folder)/"video.%(ext)s")
    cmd=[sys.executable,"-m","yt_dlp","--ignore-config","--no-playlist",
         "--use-extractors",extractor,"--max-downloads","1",
         "--socket-timeout","8","--retries","0","--fragment-retries","0",
         "--extractor-retries","0","--max-filesize","50M",
         "--match-filters","!is_live & duration <= 600",
         "--format","best[ext=mp4][vcodec!=none][acodec!=none]",
         "--downloader","native","--no-progress","--no-warnings","--no-mtime","--output",dest,"--",url]
    env={k:v for k,v in os.environ.items() if k in ("PATH","LANG","LC_ALL","SYSTEMROOT","SSL_CERT_FILE","SSL_CERT_DIR")}
    try:
        with subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env,start_new_session=True) as proc:
            started=time.monotonic()
            while proc.poll() is None:
                total=sum(p.stat().st_size for p in Path(folder).iterdir() if p.is_file())
                if time.monotonic()-started>65 or total>MAX:
                    os.killpg(proc.pid,signal.SIGKILL);proc.wait()
                    raise HTTPException(422,"Video exceeded the time or size limit.")
                time.sleep(.2)
            if proc.returncode!=0:
                raise HTTPException(422,"This video cannot be downloaded. It may be restricted, unavailable, or have no supported MP4 format.")
    except OSError:
        raise HTTPException(503,"Download engine is unavailable.")
    file=Path(folder)/"video.mp4"
    if not file.is_file() or not 0<file.stat().st_size<=MAX:
        raise HTTPException(422,"No supported video was returned.")
    with file.open("rb") as f:
        if f.read(12)[4:8]!=b"ftyp":
            raise HTTPException(422,"Invalid MP4 output.")
    return file

@app.get("/api/health")
def health():
    return {"status":"ok","platforms":list(PLATFORMS),"max_mb":50,"downloads_enabled":os.environ.get("VIX_ENABLE_DOWNLOADS")=="1"}

@app.post("/api/prepare")
def prepare(body:Input,request:Request):
    if not body.permission:
        raise HTTPException(400,"Only download content you own or are permitted to save.")
    platform,extractor,url=validate(body.url,body.platform)
    if os.environ.get("VIX_ENABLE_DOWNLOADS")!="1":
        raise HTTPException(503,"Downloads are not enabled on this server.")
    rate(request.client.host if request.client else "unknown")
    if not SLOTS.acquire(False):
        raise HTTPException(429,"Service is busy. Try again shortly.")
    folder=Path(tempfile.mkdtemp(prefix="job-",dir=ROOT))
    committed=False
    try:
        file=extract(url,extractor,folder)
        token=secrets.token_urlsafe(24)
        with LOCK:
            JOBS[token]=(folder,platform,time.monotonic()+TTL)
        committed=True
        return {"platform":platform,"format":"MP4","bytes":file.stat().st_size,
                "download_path":"/api/file/"+token,"expires_in":TTL}
    finally:
        if not committed:shutil.rmtree(folder,ignore_errors=True)
        SLOTS.release()

@app.get("/api/file/{token}")
def get_file(token:str):
    if not re.fullmatch(r"[A-Za-z0-9_-]{32}",token):
        raise HTTPException(404,"File expired or not found.")
    with LOCK:
        clean()
        entry=JOBS.pop(token,None)
    if entry is None:raise HTTPException(404,"File expired or not found.")
    folder,platform,_=entry
    return FileResponse(folder/"video.mp4",media_type="video/mp4",filename=f"vixrola-{platform}.mp4",
                        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"},
                        background=BackgroundTask(shutil.rmtree,folder,ignore_errors=True))

@app.middleware("http")
async def protect(request,call_next):
    if request.url.path.startswith("/api/"):
        if request.method=="POST" and (not request.headers.get("content-length","").isdigit() or int(request.headers.get("content-length","0"))>5000):
            from fastapi.responses import JSONResponse
            return JSONResponse({"detail":"Request body too large."},status_code=413)
        if request.method=="POST" and request.headers.get("origin") not in (None,"https://vixrola.com","https://www.vixrola.com") and not (os.environ.get("VIX_LOCAL_TEST")=="1" and request.headers.get("origin","").startswith("http://127.0.0.1:")):
            from fastapi.responses import JSONResponse
            return JSONResponse({"detail":"Origin not allowed."},status_code=403)
        response=await call_next(request)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        return response
    return await call_next(request)

app.mount("/",StaticFiles(directory=BASE/"site",html=True),name="site")
