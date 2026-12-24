# Vixrola Backend

Private development repository for the Vixrola video tools. Supports validation for individual public video URLs from Instagram, Facebook, TikTok, X and Pinterest. YouTube/YTDL is excluded. The current approved Sunset theme is included in `site/`.

**Downloads are disabled by default.** Use only media you own or have permission to download. No credentials, proxy rotation, login/DRM bypass, or bulk download support. Real platform extraction has not been verified.

## Local validation
- Python 3.12, install `requirements.txt`; install a compatible httpx test dependency.
- `VIX_ENABLE_DOWNLOADS=1 python tests.py` uses a mocked extractor, no third-party download.
- `uvicorn app:app --host 127.0.0.1 --port 8080 --no-access-log` serves the staged theme, health endpoint and disabled download service by default.

## Endpoints
GET /api/health; POST /api/prepare (url, platform, permission); GET /api/file/{token}. A successful permitted MP4 has a one-time 10-minute token. 50 MiB and 600-second limits; 65-second worker timeout, two concurrent jobs; prototype single-instance memory storage and rate limits.

## Cloud Run deployment gate
Before enabling public downloads, configure restricted outbound networking that blocks loopback, private, link-local and metadata IPs including DNS-rebinding defenses; ingress body limits, distributed rate and abuse controls, retention, budget limits, and HTTPS. Verify platform permissions and one authorized video per platform. Keep download enable flag off until ready. Use zero minimum instances and a single instance for this prototype or implement shared token/storage/rate state before scaling. Keep service private for test. No paid API keys or deployment changes are included.

Hostinger serves the main public theme separately; set `data-api-base` on the staged forms to the verified HTTPS API origin only after tests and approval. Keep all pages noindex until actually functional. Never overwrite or delete YTDL. 
