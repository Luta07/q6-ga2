from fastapi import FastAPI, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional
import uuid
import time
import base64

app = FastAPI()

# -----------------------------
# CORS
# -----------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -----------------------------
# Assignment values
# -----------------------------
TOTAL_ORDERS = 40
RATE_LIMIT = 15
WINDOW_SECONDS = 10

# -----------------------------
# Storage
# -----------------------------
idempotency_store = {}
rate_limit_buckets = {}

catalog = [{"id": i} for i in range(1, TOTAL_ORDERS + 1)]

# -----------------------------
# Models
# -----------------------------
class OrderCreate(BaseModel):
    item: str = "order"

# -----------------------------
# Rate Limiter
# -----------------------------
def check_rate_limit(client_id: str):
    now = time.time()

    bucket = rate_limit_buckets.setdefault(client_id, [])

    # Remove expired timestamps
    bucket[:] = [t for t in bucket if now - t < WINDOW_SECONDS]

    if len(bucket) >= RATE_LIMIT:
        retry_after = max(
            1,
            int(WINDOW_SECONDS - (now - bucket[0])) + 1
        )

        return JSONResponse(
            status_code=429,
            content={"detail": "Rate limit exceeded"},
            headers={
                "Retry-After": str(retry_after)
            }
        )

    bucket.append(now)
    return None

# -----------------------------
# POST /orders
# Idempotent order creation
# -----------------------------
@app.post("/orders", status_code=201)
def create_order(
    order: OrderCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    x_client_id: str = Header(..., alias="X-Client-Id")
):
    limit_response = check_rate_limit(x_client_id)
    if limit_response:
        return limit_response

    if idempotency_key in idempotency_store:
        return idempotency_store[idempotency_key]

    created_order = {
        "id": str(uuid.uuid4()),
        "item": order.item
    }

    idempotency_store[idempotency_key] = created_order

    return created_order

# -----------------------------
# GET /orders
# Cursor pagination
# -----------------------------
@app.get("/orders")
def list_orders(
    limit: int = 10,
    cursor: Optional[str] = None,
    x_client_id: str = Header(..., alias="X-Client-Id")
):
    limit_response = check_rate_limit(x_client_id)
    if limit_response:
        return limit_response

    start = 0

    if cursor:
        try:
            start = int(
                base64.b64decode(cursor.encode()).decode()
            )
        except Exception:
            return JSONResponse(
                status_code=400,
                content={"detail": "Invalid cursor"}
            )

    end = min(start + limit, TOTAL_ORDERS)

    items = catalog[start:end]

    next_cursor = None

    if end < TOTAL_ORDERS:
        next_cursor = base64.b64encode(
            str(end).encode()
        ).decode()

    return {
        "items": items,
        "next_cursor": next_cursor
    }

# -----------------------------
# Health endpoint
# -----------------------------
@app.get("/")
def root():
    return {
        "status": "ok",
        "orders": TOTAL_ORDERS,
        "rate_limit": RATE_LIMIT
    }
