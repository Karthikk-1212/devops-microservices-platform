import logging
import os
import time
import uuid
from collections import defaultdict, deque

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)
logger = logging.getLogger("api-gateway")

app = FastAPI(
    title="Platform API Gateway",
    version="1.0.0"
)

ORDER_SERVICE_URL = os.getenv(
    "ORDER_SERVICE_URL", "http://order-service:8000"
)
PAYMENT_SERVICE_URL = os.getenv(
    "PAYMENT_SERVICE_URL", "http://payment-service:8001"
)
INVENTORY_SERVICE_URL = os.getenv(
    "INVENTORY_SERVICE_URL", "http://inventory-service:8002"
)

API_KEY = os.getenv("API_KEY", "dev-platform-key-change-me")
RATE_LIMIT = int(os.getenv("RATE_LIMIT", "60"))
RATE_WINDOW_SECONDS = 60

request_history = defaultdict(deque)


@app.middleware("http")
async def gateway_middleware(request: Request, call_next):
    correlation_id = request.headers.get(
        "X-Correlation-ID", str(uuid.uuid4())
    )

    request.state.correlation_id = correlation_id

    start = time.time()
    response = await call_next(request)

    response.headers["X-Correlation-ID"] = correlation_id

    logger.info(
        "method=%s path=%s status=%s duration_ms=%.2f correlation_id=%s",
        request.method,
        request.url.path,
        response.status_code,
        (time.time() - start) * 1000,
        correlation_id
    )

    return response


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "api-gateway"
    }


@app.get("/ready")
async def ready():
    return {"status": "ready"}


@app.get("/api/status")
async def service_status():
    services = {
        "order-service": ORDER_SERVICE_URL + "/health",
        "payment-service": PAYMENT_SERVICE_URL + "/health",
        "inventory-service": INVENTORY_SERVICE_URL + "/health"
    }

    results = {}

    async with httpx.AsyncClient(timeout=3.0) as client:
        for name, url in services.items():
            try:
                response = await client.get(url)
                results[name] = {
                    "status": "healthy" if response.is_success else "unhealthy",
                    "http_status": response.status_code
                }
            except httpx.RequestError:
                results[name] = {"status": "unreachable"}

    return {"services": results}


def authenticate(api_key: str | None):
    if not api_key or api_key != API_KEY:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key"
        )


def enforce_rate_limit(client_id: str):
    now = time.time()
    history = request_history[client_id]

    while history and now - history[0] > RATE_WINDOW_SECONDS:
        history.popleft()

    if len(history) >= RATE_LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded"
        )

    history.append(now)


async def forward_request(
    request: Request,
    upstream_url: str,
    api_key: str | None,
    require_api_key: bool = True
):
    if require_api_key:
        authenticate(api_key)

    client_id = request.client.host if request.client else "unknown"
    enforce_rate_limit(client_id)

    body = await request.body()

    headers = {
        "X-Correlation-ID": request.state.correlation_id,
        "Content-Type": request.headers.get(
            "content-type", "application/json"
        )
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            upstream_response = await client.request(
                method=request.method,
                url=upstream_url,
                content=body,
                headers=headers,
                params=request.query_params
            )
        except httpx.RequestError:
            logger.exception("Upstream request failed: %s", upstream_url)
            raise HTTPException(
                status_code=502,
                detail="Upstream service unavailable"
            )

    return JSONResponse(
        content=upstream_response.json()
        if upstream_response.content else {},
        status_code=upstream_response.status_code
    )


@app.api_route(
    "/api/orders",
    methods=["GET", "POST"]
)
@app.api_route(
    "/api/orders/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE"]
)
async def order_routes(
    request: Request,
    path: str = "",
    x_api_key: str | None = Header(default=None)
):
    upstream = ORDER_SERVICE_URL + "/orders"
    if path:
        upstream += "/" + path

    return await forward_request(request, upstream, x_api_key)


@app.api_route(
    "/api/payments",
    methods=["GET", "POST"]
)
@app.api_route(
    "/api/payments/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE"]
)
async def payment_routes(
    request: Request,
    path: str = "",
    x_api_key: str | None = Header(default=None)
):
    upstream = PAYMENT_SERVICE_URL + "/payments"
    if path:
        upstream += "/" + path

    return await forward_request(request, upstream, x_api_key)


@app.api_route(
    "/api/inventory",
    methods=["GET", "POST"]
)
@app.api_route(
    "/api/inventory/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE"]
)
async def inventory_routes(
    request: Request,
    path: str = "",
    x_api_key: str | None = Header(default=None)
):
    upstream = INVENTORY_SERVICE_URL + "/inventory"
    if path:
        upstream += "/" + path

    return await forward_request(request, upstream, x_api_key)
