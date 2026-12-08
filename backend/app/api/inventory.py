"""Stock catalog and transactional inbound, outbound and count documents."""
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    CheckConstraint, Column, DateTime, ForeignKey, Integer, MetaData, String, Table, select,
)
from sqlalchemy.exc import IntegrityError

from app.api.auth import db, require_admin

router = APIRouter(prefix="/api/v1/inventory", tags=["inventory"], dependencies=[Depends(require_admin)])
MAX_STOCK = 1_000_000
REASONS = {
    "inbound": {"采购入库", "客户退货", "期初库存", "其他入库"},
    "outbound": {"销售出库", "领用出库", "退回供应商", "报损出库", "其他出库"},
    "count": {"实物盘点"},
}

metadata = MetaData()
products = Table(
    "inventory_products", metadata,
    Column("id", String(36), primary_key=True),
    Column("sku", String(60), nullable=False, unique=True),
    Column("name", String(120), nullable=False),
    Column("category", String(60), nullable=False),
    Column("unit", String(16), nullable=False),
    Column("min_stock", Integer, nullable=False),
    Column("stock", Integer, nullable=False),
    CheckConstraint(f"stock BETWEEN 0 AND {MAX_STOCK}", name="inventory_stock_range"),
)
orders = Table(
    "inventory_orders", metadata,
    Column("id", String(36), primary_key=True),
    Column("kind", String(12), nullable=False),
    Column("reason", String(30), nullable=False),
    Column("reference", String(80), nullable=False),
    Column("note", String(240), nullable=False),
    Column("operator", String(120), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, index=True),
)
lines = Table(
    "inventory_order_lines", metadata,
    Column("order_id", String(36), ForeignKey(orders.c.id), primary_key=True),
    Column("product_id", String(36), ForeignKey(products.c.id), primary_key=True),
    Column("delta", Integer, nullable=False),
    Column("stock_after", Integer, nullable=False),
)


@lru_cache(maxsize=1)
def engine():
    return db()


def ensure_tables():
    metadata.create_all(engine())


class ProductDetails(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(default="", max_length=60)
    min_stock: int = Field(default=0, strict=True, ge=0, le=MAX_STOCK)


class ProductCreate(ProductDetails):
    sku: str = Field(min_length=1, max_length=60)
    unit: str = Field(min_length=1, max_length=16)


class OrderLine(BaseModel):
    product_id: UUID
    quantity: int = Field(strict=True, ge=0, le=MAX_STOCK)
    expected_stock: int | None = Field(default=None, strict=True, ge=0, le=MAX_STOCK)


class OrderCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    id: UUID
    kind: Literal["inbound", "outbound", "count"]
    reason: str = Field(max_length=30)
    reference: str = Field(default="", max_length=80)
    note: str = Field(default="", max_length=240)
    lines: list[OrderLine] = Field(min_length=1, max_length=30)


@router.get("/products")
def list_products():
    with engine().connect() as conn:
        rows = conn.execute(select(products).order_by(products.c.sku)).mappings()
        return {"products": [dict(row) for row in rows]}


@router.post("/products", status_code=201)
def create_product(payload: ProductCreate):
    sku = payload.sku.upper()
    if len(sku) > 60:
        raise HTTPException(422, "商品编码最多 60 字。")
    record = {**payload.model_dump(), "id": str(uuid4()), "sku": sku, "stock": 0}
    try:
        with engine().begin() as conn:
            conn.execute(products.insert().values(**record))
    except IntegrityError as exc:
        raise HTTPException(409, "商品编码已存在。") from exc
    return record


@router.put("/products/{product_id}")
def edit_product(product_id: UUID, payload: ProductDetails):
    with engine().begin() as conn:
        row = conn.execute(
            products.update().where(products.c.id == str(product_id))
            .values(**payload.model_dump()).returning(*products.c)
        ).mappings().one_or_none()
        if row is None:
            raise HTTPException(404, "找不到商品。")
        return dict(row)


@router.get("/orders")
def list_orders(kind: Literal["inbound", "outbound", "count"] | None = None, page: int = Query(1, ge=1, le=10000)):
    filters = [] if kind is None else [orders.c.kind == kind]
    columns = [column for column in orders.c if column.name != "fingerprint"]
    with engine().connect() as conn:
        rows = conn.execute(select(*columns).where(*filters).order_by(orders.c.created_at.desc(), orders.c.id.desc())
                            .offset((page - 1) * 25).limit(26)).mappings().all()
        has_more = len(rows) > 25
        documents = {row["id"]: {**row, "lines": []} for row in rows[:25]}
        if documents:
            details = conn.execute(
                select(lines, products.c.sku, products.c.name, products.c.unit).join(products)
                .where(lines.c.order_id.in_(documents)).order_by(products.c.sku)
            ).mappings()
            for line in details:
                documents[line["order_id"]]["lines"].append(dict(line))
    return {"orders": list(documents.values()), "has_more": has_more}


@router.post("/orders", status_code=201)
def create_order(payload: OrderCreate, user=Depends(require_admin)):
    if payload.reason not in REASONS[payload.kind]:
        raise HTTPException(422, "请选择对应的业务类型。")
    sorted_lines = sorted(payload.lines, key=lambda item: item.product_id)
    if len({item.product_id for item in sorted_lines}) != len(sorted_lines):
        raise HTTPException(422, "同一单据不能重复登记同一个商品。")
    count = payload.kind == "count"
    if any((item.expected_stock is None) if count else (item.quantity == 0 or item.expected_stock is not None)
           for item in sorted_lines):
        raise HTTPException(422, "入库和出库数量须大于零，盘点须带上账面库存。")

    order_id = str(payload.id)
    account = user["username"]
    order_fields = payload.model_dump(mode="json", exclude={"id", "lines"})
    encoded = json.dumps([order_fields, [item.model_dump(mode="json") for item in sorted_lines]], sort_keys=True)
    fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
    try:
        with engine().begin() as conn:
            conn.execute(orders.insert().values(
                **order_fields, id=order_id, operator=account, fingerprint=fingerprint,
                created_at=datetime.now(timezone.utc),
            ))
            for item in sorted_lines:
                product_id = str(item.product_id)
                condition = products.c.id == product_id
                if count:
                    delta = item.quantity - item.expected_stock
                    condition = condition & (products.c.stock == item.expected_stock)
                else:
                    delta = item.quantity if payload.kind == "inbound" else -item.quantity
                balance = products.c.stock + delta
                after = conn.execute(
                    products.update().where(condition, balance.between(0, MAX_STOCK))
                    .values(stock=balance).returning(products.c.stock)
                ).scalar_one_or_none()
                if after is None:
                    product = conn.execute(select(products.c.name).where(products.c.id == product_id)).scalar_one_or_none()
                    if product is None:
                        raise HTTPException(404, "单据包含已不存在的商品。")
                    detail = "账面库存已变动，请刷新后重新盘点。" if count else "库存不足或超出库存上限。"
                    raise HTTPException(409, f"{product}：{detail}整单未入账。")
                conn.execute(lines.insert().values(order_id=order_id, product_id=product_id, delta=delta, stock_after=after))
    except IntegrityError as exc:
        with engine().connect() as conn:
            previous = conn.execute(select(orders.c.fingerprint, orders.c.operator).where(orders.c.id == order_id)).one_or_none()
        if previous is None or tuple(previous) != (fingerprint, account):
            raise HTTPException(409, "单据编号已被使用，请重新开单。") from exc
    return {"id": order_id}
