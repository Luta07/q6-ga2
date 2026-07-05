from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import uuid
import time
import base64

app = FastAPI()

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -------------------------
# Configuration
# -------------------------

TOTAL_ORDERS = 40
RATE_LIMIT = 15
WINDOW_SECONDS = 10

# -------------------------
# In-memory storage
# -------------------------

idempotency_store = {}
rate_limit_buckets = {}

catalog = [{"id": i} for i in range(1, TOTAL_ORDERS + 1)]

# -------------------------
# Models
# -------------------------

class OrderCreate(BaseModel):
    item: str = "order"

# -------------------------
# Rate Limiter
# -------------------------

def check_rate_limit(client_id: str):
    now = time.time()

    bucket = rate_limit_buckets.setdefault(client_id, [])

    # Keep only requests within the last 10 seconds
    bucket[:] = [t for t in bucket if now - t < WINDOW_SECONDS]

    if len(bucket) >= RATE_LIMIT:
        retry_after = max(
            1,
            int(WINDOW_SECONDS - (now - bucket[0]))
        )

        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)}
        )

    bucket.append(now)

# -------------------------
# POST /orders
# Idempotent creation
# -------------------------

@app.post("/orders", status_code=201)
def create_order(
    order: OrderCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    x_client_id: str = Header(..., alias="X-Client-Id")
):
    check_rate_limit(x_client_id)

    if idempotency_key in idempotency_store:
        return idempotency_store[idempotency_key]

    created_order = {
        "id": str(uuid.uuid4()),
        "item": order.item
    }

    idempotency_store[idempotency_key] = created_order

    return created_order

# -------------------------
# GET /orders
# Cursor pagination
# -------------------------

@app.get("/orders")
def list_orders(
    limit: int = 10,
    cursor: Optional[str] = None,
    x_client_id: str = Header(..., alias="X-Client-Id")
):
    check_rate_limit(x_client_id)

    start = 0

    if cursor:
        try:
            start = int(
                base64.b64decode(cursor.encode()).decode()
            )
        except Exception:
            raise HTTPException(
                status_code=400,
                detail="Invalid cursor"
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

# -------------------------
# Health check
# -------------------------

@app.get("/")
def root():
    return {"status": "ok"}
