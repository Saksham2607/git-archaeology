import os
import threading
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from pipeline import AnalysisError, analyze_url, parse_url

CACHE_SECONDS = 3600   # remember a finished analysis for one hour
MAX_AT_ONCE = 2        # analyze at most two repositories at the same time
MAX_CACHED = 50        # remember at most this many repositories

app = FastAPI()

# only our own page may call this server from a browser.
# These two always work (running on your own computer).
ORIGINS = ["http://localhost:8000", "http://127.0.0.1:8000"]
# On the internet, the page lives at another address. We read it from the
# ALLOWED_ORIGINS setting (several addresses allowed, separated by commas).
# The trailing "/" is removed because the browser never sends one.
for extra in os.environ.get("ALLOWED_ORIGINS", "").split(","):
    extra = extra.strip().rstrip("/")
    if extra:
        ORIGINS.append(extra)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_methods=["GET"],
    allow_headers=["*"],
)

slots = threading.BoundedSemaphore(MAX_AT_ONCE)
cache = {}
cache_lock = threading.Lock()


@app.get("/api/analyze")
def analyze(url: str):
    try:
        owner, name = parse_url(url)
    except AnalysisError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    key = f"{owner}/{name}".lower()

    with cache_lock:
        hit = cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]

    if not slots.acquire(blocking=False):
        return JSONResponse(
            {"error": "The server is busy with other requests. Please try again in a minute."},
            status_code=429)
    try:
        result = analyze_url(url)
    except AnalysisError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except Exception:
        return JSONResponse(
            {"error": "Something went wrong while analyzing this repository."},
            status_code=500)
    finally:
        slots.release()

    with cache_lock:
        cache[key] = (time.time(), result)
        if len(cache) > MAX_CACHED:
            oldest = min(cache, key=lambda k: cache[k][0])
            del cache[oldest]
    return result


@app.get("/api/health")
def health():
    return {"ok": True}