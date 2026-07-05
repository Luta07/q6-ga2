from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import time
import uuid
import base64

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --------------------
# Idempotent Orders
# --------------------

orders_by_key = {}

class OrderCreate(BaseModel):
    item: str = "order"


@app.post("/orders", status_code=201)
def create_order(
    order: OrderCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key")
):
    if idempotency_key in orders_by_key:
        return orders_by_key[idempotency_key]

    result = {
        "id": str(uuid.uuid4()),
        "item": order.item
    }

    orders_by_key[idempotency_key] = result
    return result


# --------------------
# Cursor Pagination
# --------------------

TOTAL_ORDERS = 40

catalog = [
    {"id": i}
    for i in range(1, TOTAL_ORDERS + 1)
]


@app.get("/orders")
def list_orders(limit: int = 10, cursor: Optional[str] = None):

    start = 0

    if cursor:
        start = int(base64.b64decode(cursor).decode())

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


# --------------------
# Rate Limiting
# --------------------

RATE_LIMIT = 15
WINDOW = 10

buckets = {}


@app.get("/ping")
def ping(
    response: Response,
    x_client_id: str = Header(..., alias="X-Client-Id")
):
    now = time.time()

    bucket = buckets.setdefault(x_client_id, [])

    bucket[:] = [
        t for t in bucket
        if now - t < WINDOW
    ]

    if len(bucket) >= RATE_LIMIT:

        retry_after = int(
            WINDOW - (now - bucket[0])
        ) + 1

        response.headers["Retry-After"] = str(retry_after)

        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={
                "Retry-After": str(retry_after)
            }
        )

    bucket.append(now)

    return {"ok": True}
