import os
import json
import tempfile
import aiofiles
from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, File, HTTPException, Security
from fastapi.responses import JSONResponse
from fastapi.security.api_key import APIKeyHeader
from fastapi.requests import Request
from redis.asyncio import Redis
from src.utils import ensure_awaitable, generate_job_id, job_key

# ----------------------------------------------------------------------
# ⚙️ Environment & constants
# ----------------------------------------------------------------------

REDIS_URL = os.getenv("REDIS_URL", "")
REDIS_PROCESS_CHANNEL = os.getenv("REDIS_PROCESS_CHANNEL", "process_jobs")

# API Key Security
API_KEY = os.getenv("API_KEY")
API_KEY_NAME = "X-API-Key"

api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)

# ----------------------------------------------------------------------
# ⚙️ Lifespan (startup/shutdown)
# ----------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    redis = Redis.from_url(REDIS_URL, encoding="utf-8", decode_responses=True)
    await ensure_awaitable(redis.ping())
    print("✅ Connected to Redis")

    app.state.redis = redis
    yield
    await ensure_awaitable(redis.close())
    print("🧹 Redis connection closed")

# ----------------------------------------------------------------------
# ⚙️ FastAPI App (Swagger only)
# ----------------------------------------------------------------------

app = FastAPI(
    title="Async Job Processor API",
    description=(
        "FastAPI + Redis Pub/Sub worker system with temporary file storage "
        "and API key security. Use the **Authorize** button to enter your API key."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    swagger_ui_parameters={"persistAuthorization": True}
)

# ----------------------------------------------------------------------
# 🔐 OpenAPI Security Definitions
# ----------------------------------------------------------------------

app.openapi_schema = None

from fastapi.openapi.utils import get_openapi

def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )

    security_scheme_name = api_key_header.scheme_name
    openapi_schema.setdefault("components", {})
    openapi_schema["components"].setdefault("securitySchemes", {})
    openapi_schema["components"]["securitySchemes"][security_scheme_name] = {
        "type": "apiKey",
        "in": "header",
        "name": API_KEY_NAME,
        "description": "Enter your API key to access protected endpoints"
    }
    openapi_schema["security"] = [{security_scheme_name: []}]

    app.openapi_schema = openapi_schema
    return app.openapi_schema

app.openapi = custom_openapi

# ----------------------------------------------------------------------
# 🔐 API Key Auth Dependency
# ----------------------------------------------------------------------

async def get_api_key(api_key_header: str = Security(api_key_header)):
    if api_key_header == API_KEY:
        return api_key_header
    raise HTTPException(
        status_code=401,
        detail="Invalid or missing API key"
    )

# ----------------------------------------------------------------------
# 📦 Endpoints
# ----------------------------------------------------------------------

@app.post("/jobs", summary="Create a new job", tags=["Jobs"])
async def create_job(
    file: UploadFile = File(...),
    api_key: str = Security(get_api_key),
):
    """Upload a file and enqueue a background job for processing."""
    redis: Redis = app.state.redis
    job_id = generate_job_id()

    # Save file to /tmp
    temp_dir = tempfile.gettempdir()
    temp_path = os.path.join(temp_dir, f"{job_id}_{file.filename}")

    async with aiofiles.open(temp_path, "wb") as out_file:
        while chunk := await file.read(1024 * 1024):
            await out_file.write(chunk)

    # Store job metadata in Redis
    await ensure_awaitable(redis.hset(job_key(job_id), mapping={
        "status": "queued",
        "result": "",
        "path": temp_path,
        "retries": 0
    }))

    # Publish job message to Redis channel
    payload = json.dumps({
        "job_id": job_id,
        "file_path": temp_path,
        "retries": 0
    })
    subscribers = await ensure_awaitable(redis.publish(REDIS_PROCESS_CHANNEL, payload))
    if subscribers == 0:
        print(
            f"⚠️ No workers subscribed to channel '{REDIS_PROCESS_CHANNEL}'. "
            "Message queued in Redis but not delivered via Pub/Sub."
        )

    return JSONResponse({"job_id": job_id, "status": "queued"})


@app.get("/jobs/{job_id}", summary="Get job status", tags=["Jobs"])
async def get_job(job_id: str, api_key: str = Security(get_api_key)):
    """Fetch the current job status and result."""
    redis: Redis = app.state.redis
    data = await ensure_awaitable(redis.hgetall(job_key(job_id)))
    if not data:
        raise HTTPException(status_code=404, detail="Job not found")
    return data

@app.get("/health", tags=["System"])
async def health_check():
    """Public endpoint for health checks."""
    return {"status": "ok"}

# ----------------------------------------------------------------------
# 🔒 Protect /docs (Swagger UI)
# ----------------------------------------------------------------------

if os.getenv("ENV") == "production":
    @app.middleware("http")
    async def protect_docs(request: Request, call_next):
        """Protect Swagger UI with the same API key."""
        if request.url.path.startswith("/docs"):
            api_key = request.headers.get(API_KEY_NAME)
            if api_key != API_KEY:
                return JSONResponse({"detail": "Unauthorized docs"}, status_code=401)
        return await call_next(request)
