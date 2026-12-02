import time
import uuid
from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from src.config import settings
from src.utils.logging import logger
from src.api.rate_limiter import rate_limiter
from src.api.routes import router as api_router

class DisasterPlatformASGIMiddleware:
    """
    High-performance pure ASGI middleware handling structured logging,
    request ID injection, and sliding-window rate limiting without BaseHTTPMiddleware deadlocks.
    """
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET")
        client_info = scope.get("client")
        client_ip = client_info[0] if client_info else "127.0.0.1"

        # Apply rate limiting to API routes
        if path.startswith("/api/"):
            rate_limiter.check(client_ip)

        req_id = str(uuid.uuid4())
        start_time = time.perf_counter()

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                latency_ms = (time.perf_counter() - start_time) * 1000.0
                status_code = message.get("status", 200)
                extra = {
                    "extra_data": {
                        "request_id": req_id,
                        "method": method,
                        "path": path,
                        "status_code": status_code,
                        "latency_ms": round(latency_ms, 2),
                        "client_ip": client_ip
                    }
                }
                logger.info(f"{method} {path} - {status_code} ({latency_ms:.1f}ms)", extra=extra)
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", req_id.encode()))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_wrapper)

def create_app() -> FastAPI:
    app = FastAPI(
        title="Disaster Evacuation Dynamic Routing & Simulation Platform",
        description="Multi-criteria evacuation routing with D* Lite, A*, FIFO enforcement, discrete-time simulation, and research benchmarks for Chennai.",
        version="1.0.0"
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"]
    )

    app.add_middleware(DisasterPlatformASGIMiddleware)
    app.include_router(api_router)

    # Static web dashboard
    static_dir = Path(__file__).resolve().parent.parent / "web" / "static"
    if static_dir.exists():
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")

    return app

app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.api.server:app", host="0.0.0.0", port=8000, reload=True)
