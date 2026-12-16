"""Authenticated customer, deal, and conversation CRM endpoints."""

import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Generic, Literal, TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator, model_validator

from app.services.customer_history_chat import CustomerHistoryChatError, answer_customer_history_question
from app.services.groq_transcript_analysis import analyze_transcript_with_groq
from app.services.groq_transcript_analysis import GroqTranscriptAnalysisError
from app.services.memory import HindsightMemoryService
from app.services.supabase_crm import CRMContext, crm_request, get_crm_context

router = APIRouter(prefix="/api/v1", tags=["CRM"])


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CustomerCreate(StrictRequest):
    name: str = Field(min_length=1, max_length=240)
    company: str | None = Field(default=None, max_length=240)
    email: str | None = Field(default=None, max_length=320)
    website: str | None = Field(default=None, max_length=2048)
    industry: str | None = Field(default=None, max_length=160)
    company_size: str | None = Field(default=None, max_length=80)
    lifecycle_stage: Literal["prospect", "customer", "former_customer", "partner", "other"] = "prospect"
    external_id: str | None = Field(default=None, max_length=240)
    notes: str | None = None


class CustomerUpdate(StrictRequest):
    name: str | None = Field(default=None, min_length=1, max_length=240)
    company: str | None = Field(default=None, max_length=240)
    email: str | None = Field(default=None, max_length=320)
    website: str | None = Field(default=None, max_length=2048)
    industry: str | None = Field(default=None, max_length=160)
    company_size: str | None = Field(default=None, max_length=80)
    lifecycle_stage: Literal["prospect", "customer", "former_customer", "partner", "other"] | None = None
    external_id: str | None = Field(default=None, max_length=240)
    notes: str | None = None


class CustomerRecord(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    company: str | None
    email: str | None
    website: str | None
    industry: str | None
    company_size: str | None
    lifecycle_stage: str
    external_id: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class DealCreate(StrictRequest):
    customer_id: UUID
    owner_user_id: UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    value: Decimal | None = Field(default=None, ge=0)
    currency_code: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    stage: Literal["qualification", "discovery", "proposal", "negotiation", "closed_won", "closed_lost"] = "qualification"
    status: Literal["open", "won", "lost", "paused"] = "open"
    probability_percent: float | None = Field(default=None, ge=0, le=100)
    expected_close_date: date | None = None
    external_id: str | None = Field(default=None, max_length=240)

    @model_validator(mode="after")
    def require_currency_with_value(self) -> "DealCreate":
        if (self.value is None) != (self.currency_code is None):
            raise ValueError("value and currency_code must either both be set or both be null")
        return self


class DealUpdate(StrictRequest):
    customer_id: UUID | None = None
    owner_user_id: UUID | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    value: Decimal | None = Field(default=None, ge=0)
    currency_code: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    stage: Literal["qualification", "discovery", "proposal", "negotiation", "closed_won", "closed_lost"] | None = None
    status: Literal["open", "won", "lost", "paused"] | None = None
    probability_percent: float | None = Field(default=None, ge=0, le=100)
    expected_close_date: date | None = None
    external_id: str | None = Field(default=None, max_length=240)

    @model_validator(mode="after")
    def keep_value_and_currency_paired(self) -> "DealUpdate":
        updated = self.model_fields_set
        if updated.intersection({"value", "currency_code"}):
            if not {"value", "currency_code"}.issubset(updated):
                raise ValueError("value and currency_code must be updated together")
            if (self.value is None) != (self.currency_code is None):
                raise ValueError("value and currency_code must either both be set or both be null")
        return self


class DealRecord(BaseModel):
    id: UUID
    organization_id: UUID
    customer_id: UUID
    owner_user_id: UUID | None
    title: str
    value: Decimal | None
    currency_code: str | None
    stage: str
    status: str
    probability_percent: float | None
    expected_close_date: date | None
    external_id: str | None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None

    @field_serializer("value", when_used="json")
    def serialize_value_as_json_number(self, value: Decimal | None) -> float | None:
        return float(value) if value is not None else None


class ConversationCreate(StrictRequest):
    deal_id: UUID | None = None
    subject: str | None = Field(default=None, max_length=500)
    channel: Literal["email", "phone", "video", "meeting", "chat", "other"]
    occurred_at: datetime
    participants: list[dict[str, Any]] = Field(default_factory=list)
    transcript: str = Field(min_length=20, max_length=30000)
    source_uri: str | None = Field(default=None, max_length=2048)
    external_id: str | None = Field(default=None, max_length=240)

    @field_validator("occurred_at")
    @classmethod
    def require_utc_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("occurred_at must include a timezone")
        return value.astimezone(timezone.utc)


class ConversationUpdate(StrictRequest):
    # Transcript and its derived analysis are immutable after Hindsight retention.
    deal_id: UUID | None = None
    subject: str | None = Field(default=None, max_length=500)
    channel: Literal["email", "phone", "video", "meeting", "chat", "other"] | None = None
    occurred_at: datetime | None = None
    participants: list[dict[str, Any]] | None = None
    source_uri: str | None = Field(default=None, max_length=2048)
    external_id: str | None = Field(default=None, max_length=240)

    @field_validator("occurred_at")
    @classmethod
    def require_utc_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("occurred_at must include a timezone")
            return value.astimezone(timezone.utc)
        return value


class ConversationRecord(BaseModel):
    id: UUID
    organization_id: UUID
    customer_id: UUID
    deal_id: UUID | None
    subject: str | None
    channel: str
    occurred_at: datetime
    participants: list[dict[str, Any]]
    transcript: str | None
    summary: str | None
    analysis: dict[str, Any]
    source_uri: str | None
    external_id: str | None
    created_at: datetime
    updated_at: datetime


class MemoryReceipt(BaseModel):
    status: Literal["retained"]
    bank_id: str


class ConversationCreateResponse(BaseModel):
    conversation: ConversationRecord
    memory: MemoryReceipt


class MeetingBriefRequest(StrictRequest):
    question: str = Field(
        default="Prepare me for my next meeting. What should I know and discuss?",
        min_length=5,
        max_length=1000,
    )


class MeetingBriefResponse(BaseModel):
    customer_id: UUID
    question: str
    brief: str
    recalled_memories: list[dict[str, str]]
    facts: list[dict[str, str]] = Field(default_factory=list)
    recommendations: list[dict[str, str]] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    evidence: list[dict[str, str]] = Field(default_factory=list)
    memory_available: bool = True
    memory_note: str | None = None


class CustomerChatMessage(StrictRequest):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class CustomerChatRequest(StrictRequest):
    question: str = Field(min_length=2, max_length=1000)
    history: list[CustomerChatMessage] = Field(default_factory=list, max_length=12)


class CustomerChatItem(BaseModel):
    text: str
    source_id: str
    evidence_quote: str


class CustomerChatEvidence(BaseModel):
    source_id: str
    kind: Literal["conversation", "deal", "memory"]
    label: str


class CustomerChatResponse(BaseModel):
    customer_id: UUID
    facts: list[CustomerChatItem]
    recommendations: list[CustomerChatItem]
    unknowns: list[str]
    evidence: list[CustomerChatEvidence]
    memory_available: bool
    memory_note: str | None


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None


class CustomerDetail(BaseModel):
    customer: CustomerRecord
    deals: list[DealRecord]
    conversations: list[ConversationRecord]


class CurrencyTotal(BaseModel):
    currency_code: str
    value: Decimal

    @field_serializer("value", when_used="json")
    def serialize_currency_total(self, value: Decimal) -> float:
        return float(value)


class StageAnalytics(BaseModel):
    stage: str
    count: int
    value_by_currency: list[CurrencyTotal]


class CategoryAnalytics(BaseModel):
    category: str
    count: int


class OverviewAnalytics(BaseModel):
    customers_total: int
    deals_total: int
    open_deals: int
    won_deals: int
    lost_deals: int
    win_rate_percent: float | None
    open_pipeline_by_currency: list[CurrencyTotal]
    total_pipeline_by_currency: list[CurrencyTotal]
    weighted_pipeline_by_currency: list[CurrencyTotal] | None
    won_revenue_by_currency: list[CurrencyTotal]
    lost_opportunity_by_currency: list[CurrencyTotal]
    deals_by_stage: list[StageAnalytics]
    customers_by_industry: list[CategoryAnalytics]
    customers_by_lifecycle: list[CategoryAnalytics]
    customers_with_open_deals: int
    customers_without_open_deals: int
    customers_requiring_follow_up: int
    deals_approaching_close: list[DealRecord]
    overdue_open_deals: list[DealRecord]
    recently_updated_deals: list[DealRecord]


def _offset(cursor: str | None) -> int:
    if cursor is None:
        return 0
    try:
        value = int(cursor)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="cursor must be a non-negative offset string") from exc
    if value < 0:
        raise HTTPException(status_code=422, detail="cursor must be a non-negative offset string")
    return value


def _page(items: list[dict[str, Any]], offset: int, limit: int) -> dict[str, Any]:
    return {"items": items, "next_cursor": str(offset + len(items)) if len(items) == limit else None}


async def _load_all_rows(context: CRMContext, table: str, *, params: dict[str, str]) -> list[dict[str, Any]]:
    page_size = 1000
    offset = 0
    result: list[dict[str, Any]] = []
    while True:
        rows = await crm_request(
            context,
            "GET",
            table,
            params={**params, "limit": page_size, "offset": offset},
        )
        result.extend(rows)
        if len(rows) < page_size:
            return result
        offset += len(rows)


def _currency_totals(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: dict[str, Decimal] = {}
    for row in rows:
        amount = row.get("value")
        currency = row.get("currency_code")
        if amount is None or not currency:
            continue
        totals[currency] = totals.get(currency, Decimal("0")) + Decimal(str(amount))
    return [{"currency_code": currency, "value": total} for currency, total in sorted(totals.items())]


def _category_counts(values: list[str | None]) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for value in values:
        category = value or "Unspecified"
        counts[category] = counts.get(category, 0) + 1
    return [{"category": category, "count": count} for category, count in sorted(counts.items())]


@router.get("/analytics/overview", response_model=OverviewAnalytics)
async def get_overview_analytics(
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    """Compute organization-scoped dashboard measures from live CRM records."""
    customers, deals = await asyncio.gather(
        _load_all_rows(context, "customers", params={
            "select": "id,industry,lifecycle_stage",
            "organization_id": f"eq.{context.organization_id}",
            "order": "id.asc",
        }),
        _load_all_rows(context, "deals", params={
            "select": "*",
            "organization_id": f"eq.{context.organization_id}",
            "deleted_at": "is.null",
            "order": "id.asc",
        }),
    )
    open_deals = [deal for deal in deals if deal.get("status") == "open"]
    won_deals = [deal for deal in deals if deal.get("status") == "won"]
    lost_deals = [deal for deal in deals if deal.get("status") == "lost"]
    closed_count = len(won_deals) + len(lost_deals)
    weighted_is_complete = all(
        deal.get("value") is not None
        and deal.get("currency_code")
        and deal.get("probability_percent") is not None
        for deal in open_deals
    )
    weighted_totals: dict[str, Decimal] = {}
    if weighted_is_complete:
        for deal in open_deals:
            currency = deal["currency_code"]
            weighted_totals[currency] = weighted_totals.get(currency, Decimal("0")) + (
                Decimal(str(deal["value"])) * Decimal(str(deal["probability_percent"])) / Decimal("100")
            )

    stage_groups: dict[str, list[dict[str, Any]]] = {}
    for deal in deals:
        stage_groups.setdefault(str(deal.get("stage") or "unknown"), []).append(deal)
    stage_metrics = [
        {
            "stage": stage,
            "count": len(rows),
            "value_by_currency": _currency_totals(rows),
        }
        for stage, rows in sorted(stage_groups.items())
    ]

    customers_with_deals = {
        str(deal["customer_id"])
        for deal in open_deals
        if deal.get("customer_id") is not None
    }
    today = datetime.now(timezone.utc).date()
    approaching: list[dict[str, Any]] = []
    overdue: list[dict[str, Any]] = []
    for deal in open_deals:
        raw_close_date = deal.get("expected_close_date")
        if not raw_close_date:
            continue
        close_date = date.fromisoformat(str(raw_close_date))
        if today <= close_date <= today + timedelta(days=30):
            approaching.append(deal)
        elif close_date < today:
            overdue.append(deal)
    updated = sorted(deals, key=lambda deal: str(deal.get("updated_at") or ""), reverse=True)

    return {
        "customers_total": len(customers),
        "deals_total": len(deals),
        "open_deals": len(open_deals),
        "won_deals": len(won_deals),
        "lost_deals": len(lost_deals),
        "win_rate_percent": round(len(won_deals) / closed_count * 100, 1) if closed_count else None,
        "open_pipeline_by_currency": _currency_totals(open_deals),
        "total_pipeline_by_currency": _currency_totals(deals),
        "weighted_pipeline_by_currency": (
            [{"currency_code": currency, "value": value} for currency, value in sorted(weighted_totals.items())]
            if weighted_is_complete else None
        ),
        "won_revenue_by_currency": _currency_totals(won_deals),
        "lost_opportunity_by_currency": _currency_totals(lost_deals),
        "deals_by_stage": stage_metrics,
        "customers_by_industry": _category_counts([customer.get("industry") for customer in customers]),
        "customers_by_lifecycle": _category_counts([customer.get("lifecycle_stage") for customer in customers]),
        "customers_with_open_deals": len(customers_with_deals),
        "customers_without_open_deals": max(0, len(customers) - len(customers_with_deals)),
        "customers_requiring_follow_up": len({
            str(deal["customer_id"])
            for deal in overdue
            if deal.get("customer_id") is not None
        }),
        "deals_approaching_close": [_deal_record(deal) for deal in sorted(approaching, key=lambda item: item["expected_close_date"])],
        "overdue_open_deals": [_deal_record(deal) for deal in sorted(overdue, key=lambda item: item["expected_close_date"])],
        "recently_updated_deals": [_deal_record(deal) for deal in updated[:5]],
    }


def _deal_record(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "owner_user_id": row.get("owner_id")}


def _patch_body(payload: StrictRequest, *, nullable_fields: set[str]) -> dict[str, Any]:
    body = payload.model_dump(mode="json", exclude_unset=True)
    if not body:
        raise HTTPException(status_code=422, detail="Provide at least one field to update.")
    invalid_nulls = [key for key, value in body.items() if value is None and key not in nullable_fields]
    if invalid_nulls:
        raise HTTPException(
            status_code=422,
            detail=f"Fields cannot be null: {', '.join(sorted(invalid_nulls))}.",
        )
    return body


@router.get("/customers", response_model=Page[CustomerRecord])
async def list_customers(
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = None,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    offset = _offset(cursor)
    rows = await crm_request(
        context,
        "GET",
        "customers",
        params={
            "select": "*",
            "organization_id": f"eq.{context.organization_id}",
            "order": "name.asc,id.asc",
            "limit": limit,
            "offset": offset,
        },
    )
    return _page(rows, offset, limit)


@router.post("/customers", response_model=CustomerRecord, status_code=status.HTTP_201_CREATED)
async def create_customer(
    payload: CustomerCreate,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    body = payload.model_dump(mode="json", exclude_none=True)
    body["organization_id"] = str(context.organization_id)
    rows = await crm_request(
        context,
        "POST",
        "customers",
        params={"select": "*"},
        body=body,
        return_representation=True,
    )
    return rows[0]


@router.patch("/customers/{customer_id}", response_model=CustomerRecord)
async def update_customer(
    customer_id: UUID,
    payload: CustomerUpdate,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    rows = await crm_request(
        context,
        "PATCH",
        "customers",
        params={
            "select": "*",
            "organization_id": f"eq.{context.organization_id}",
            "id": f"eq.{customer_id}",
        },
        body=_patch_body(
            payload,
            nullable_fields={"company", "email", "website", "industry", "company_size", "external_id", "notes"},
        ),
        return_representation=True,
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Customer not found.")
    return rows[0]


@router.get("/customers/{customer_id}", response_model=CustomerDetail)
async def get_customer(
    customer_id: UUID,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    common = {
        "organization_id": f"eq.{context.organization_id}",
        "customer_id": f"eq.{customer_id}",
    }
    customer_rows, deal_rows, conversation_rows = await asyncio.gather(
        crm_request(
            context,
            "GET",
            "customers",
            params={"select": "*", "organization_id": common["organization_id"], "id": f"eq.{customer_id}"},
        ),
        crm_request(
            context,
            "GET",
            "deals",
            params={**common, "select": "*", "deleted_at": "is.null", "order": "created_at.desc,id.desc"},
        ),
        crm_request(
            context,
            "GET",
            "conversations",
            params={**common, "select": "*", "order": "occurred_at.desc,id.desc"},
        ),
    )
    if not customer_rows:
        raise HTTPException(status_code=404, detail="Customer not found.")
    return {
        "customer": customer_rows[0],
        "deals": [_deal_record(row) for row in deal_rows],
        "conversations": conversation_rows,
    }


@router.get("/deals", response_model=Page[DealRecord])
async def list_deals(
    customer_id: UUID | None = None,
    stage: Literal["qualification", "discovery", "proposal", "negotiation", "closed_won", "closed_lost"] | None = None,
    status_filter: Literal["open", "won", "lost", "paused"] | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = None,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    offset = _offset(cursor)
    params: dict[str, str | int] = {
        "select": "*",
        "organization_id": f"eq.{context.organization_id}",
        "deleted_at": "is.null",
        "order": "created_at.desc,id.desc",
        "limit": limit,
        "offset": offset,
    }
    if customer_id is not None:
        params["customer_id"] = f"eq.{customer_id}"
    if stage is not None:
        params["stage"] = f"eq.{stage}"
    if status_filter is not None:
        params["status"] = f"eq.{status_filter}"
    rows = await crm_request(context, "GET", "deals", params=params)
    return _page([_deal_record(row) for row in rows], offset, limit)


@router.post("/deals", response_model=DealRecord, status_code=status.HTTP_201_CREATED)
async def create_deal(
    payload: DealCreate,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    body = payload.model_dump(mode="json", exclude_none=True)
    body["organization_id"] = str(context.organization_id)
    body["owner_id"] = body.pop("owner_user_id", None)
    rows = await crm_request(
        context,
        "POST",
        "deals",
        params={"select": "*"},
        body=body,
        return_representation=True,
    )
    return _deal_record(rows[0])


@router.patch("/deals/{deal_id}", response_model=DealRecord)
async def update_deal(
    deal_id: UUID,
    payload: DealUpdate,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    body = _patch_body(
        payload,
        nullable_fields={"owner_user_id", "value", "currency_code", "probability_percent", "expected_close_date", "external_id"},
    )
    if "customer_id" in body:
        customer_rows = await crm_request(
            context,
            "GET",
            "customers",
            params={
                "select": "id",
                "organization_id": f"eq.{context.organization_id}",
                "id": f"eq.{body['customer_id']}",
            },
        )
        if not customer_rows:
            raise HTTPException(status_code=404, detail="Customer not found in this organization.")
    if "owner_user_id" in body:
        body["owner_id"] = body.pop("owner_user_id")
    rows = await crm_request(
        context,
        "PATCH",
        "deals",
        params={
            "select": "*",
            "organization_id": f"eq.{context.organization_id}",
            "id": f"eq.{deal_id}",
            "deleted_at": "is.null",
        },
        body=body,
        return_representation=True,
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Active deal not found.")
    return _deal_record(rows[0])


@router.delete("/deals/{deal_id}", response_model=DealRecord)
async def soft_delete_deal(
    deal_id: UUID,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    deleted_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    rows = await crm_request(
        context,
        "PATCH",
        "deals",
        params={
            "select": "*",
            "organization_id": f"eq.{context.organization_id}",
            "id": f"eq.{deal_id}",
            "deleted_at": "is.null",
        },
        body={"deleted_at": deleted_at},
        return_representation=True,
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Active deal not found.")
    return _deal_record(rows[0])


@router.post(
    "/customers/{customer_id}/conversations",
    response_model=ConversationCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    customer_id: UUID,
    response: Response,
    payload: ConversationCreate,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    customer_rows = await crm_request(
        context,
        "GET",
        "customers",
        params={
            "select": "id,name,company",
            "organization_id": f"eq.{context.organization_id}",
            "id": f"eq.{customer_id}",
        },
    )
    if not customer_rows:
        raise HTTPException(status_code=404, detail="Customer not found.")
    customer = customer_rows[0]

    if payload.deal_id is not None:
        deal_rows = await crm_request(
            context,
            "GET",
            "deals",
            params={
                "select": "id",
                "organization_id": f"eq.{context.organization_id}",
                "customer_id": f"eq.{customer_id}",
                "id": f"eq.{payload.deal_id}",
                "deleted_at": "is.null",
            },
        )
        if not deal_rows:
            raise HTTPException(status_code=404, detail="Active deal not found for this customer.")

    body = {
        "organization_id": str(context.organization_id),
        "customer_id": str(customer_id),
        "deal_id": str(payload.deal_id) if payload.deal_id else None,
        "subject": payload.subject,
        "channel": payload.channel,
        "occurred_at": payload.occurred_at.isoformat().replace("+00:00", "Z"),
        "participants": payload.participants,
        "transcript": payload.transcript,
        "source_uri": payload.source_uri,
        "external_id": payload.external_id,
    }
    try:
        rows = await crm_request(
            context,
            "POST",
            "conversations",
            params={"select": "*"},
            body=body,
            return_representation=True,
        )
        conversation = rows[0]
    except HTTPException as exc:
        if exc.status_code != 409 or not payload.external_id:
            raise
        existing = await crm_request(
            context,
            "GET",
            "conversations",
            params={
                "select": "*",
                "organization_id": f"eq.{context.organization_id}",
                "customer_id": f"eq.{customer_id}",
                "external_id": f"eq.{payload.external_id}",
            },
        )
        if not existing or existing[0].get("transcript") != payload.transcript:
            raise
        conversation = existing[0]
        response.status_code = status.HTTP_200_OK

    analysis = conversation.get("analysis") or {}
    if not conversation.get("summary") or not analysis:
        try:
            findings = await _analyze_transcript_without_blocking(payload.transcript)
        except GroqTranscriptAnalysisError as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "transcript_analysis_failed",
                    "message": "The conversation transcript is saved in CRM, but Groq analysis failed.",
                    "crm_saved": True,
                    "analysis_complete": False,
                    "conversation_id": conversation["id"],
                    "conversation": conversation,
                },
            ) from exc
        analysis = _serialize_transcript_analysis(findings)
        analyzed_rows = await crm_request(
            context,
            "PATCH",
            "conversations",
            params={
                "select": "*",
                "organization_id": f"eq.{context.organization_id}",
                "customer_id": f"eq.{customer_id}",
                "id": f"eq.{conversation['id']}",
            },
            body={"summary": findings.summary, "analysis": analysis},
            return_representation=True,
        )
        if not analyzed_rows:
            raise HTTPException(status_code=502, detail="Conversation was saved but its analysis could not be stored.")
        conversation = analyzed_rows[0]
        analysis = conversation.get("analysis") or analysis

    try:
        bank_id = await asyncio.to_thread(
            _retain_crm_conversation,
            str(context.organization_id),
            str(customer_id),
            str(conversation["id"]),
            customer.get("name") or "Customer",
            customer.get("company") or "Unknown company",
            conversation.get("transcript") or payload.transcript,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail={
                "code": "memory_retention_failed",
                "message": "CRM conversation was stored, but Hindsight retention failed.",
                "crm_saved": True,
                "memory_retained": False,
                "conversation_id": conversation["id"],
                "conversation": conversation,
                "analysis": analysis,
            },
        ) from exc

    return {
        "conversation": conversation,
        "memory": {"status": "retained", "bank_id": bank_id},
    }


@router.post(
    "/customers/{customer_id}/conversations/{conversation_id}/memory-retry",
    response_model=MemoryReceipt,
)
async def retry_conversation_memory(
    customer_id: UUID,
    conversation_id: UUID,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, str]:
    """Retry only memory retention for an already stored CRM conversation."""
    rows = await crm_request(
        context,
        "GET",
        "conversations",
        params={
            "select": "id,organization_id,customer_id,transcript",
            "organization_id": f"eq.{context.organization_id}",
            "customer_id": f"eq.{customer_id}",
            "id": f"eq.{conversation_id}",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    conversation = rows[0]
    if not conversation.get("transcript"):
        raise HTTPException(status_code=422, detail="The saved conversation has no transcript to retain.")

    customer_rows = await crm_request(
        context,
        "GET",
        "customers",
        params={
            "select": "id,name,company",
            "organization_id": f"eq.{context.organization_id}",
            "id": f"eq.{customer_id}",
        },
    )
    if not customer_rows:
        raise HTTPException(status_code=404, detail="Customer not found.")
    customer = customer_rows[0]
    try:
        bank_id = await asyncio.to_thread(
            _retain_crm_conversation,
            str(context.organization_id),
            str(customer_id),
            str(conversation_id),
            customer.get("name") or "Customer",
            customer.get("company") or "Unknown company",
            conversation["transcript"],
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail={
                "code": "memory_retention_failed",
                "message": "The CRM conversation is saved, but Hindsight retention still failed.",
                "crm_saved": True,
                "memory_retained": False,
                "conversation_id": str(conversation_id),
            },
        ) from exc
    return {"status": "retained", "bank_id": bank_id}


@router.patch(
    "/customers/{customer_id}/conversations/{conversation_id}",
    response_model=ConversationRecord,
)
async def update_conversation(
    customer_id: UUID,
    conversation_id: UUID,
    payload: ConversationUpdate,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    current_rows = await crm_request(
        context,
        "GET",
        "conversations",
        params={
            "select": "id,deal_id",
            "organization_id": f"eq.{context.organization_id}",
            "customer_id": f"eq.{customer_id}",
            "id": f"eq.{conversation_id}",
        },
    )
    if not current_rows:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    body = _patch_body(
        payload,
        nullable_fields={"deal_id", "subject", "source_uri", "external_id"},
    )
    if "deal_id" in body and body["deal_id"] is not None:
        deal_rows = await crm_request(
            context,
            "GET",
            "deals",
            params={
                "select": "id",
                "organization_id": f"eq.{context.organization_id}",
                "customer_id": f"eq.{customer_id}",
                "id": f"eq.{body['deal_id']}",
                "deleted_at": "is.null",
            },
        )
        if not deal_rows:
            raise HTTPException(status_code=404, detail="Active deal not found for this customer.")

    rows = await crm_request(
        context,
        "PATCH",
        "conversations",
        params={
            "select": "*",
            "organization_id": f"eq.{context.organization_id}",
            "customer_id": f"eq.{customer_id}",
            "id": f"eq.{conversation_id}",
        },
        body=body,
        return_representation=True,
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return rows[0]


@router.post("/customers/{customer_id}/brief", response_model=MeetingBriefResponse)
async def create_customer_brief(
    customer_id: UUID,
    payload: MeetingBriefRequest,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    rows = await crm_request(
        context,
        "GET",
        "customers",
        params={
            "select": "id,name,company",
            "organization_id": f"eq.{context.organization_id}",
            "id": f"eq.{customer_id}",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Customer not found.")
    customer = rows[0]
    memory_args = {
        "organization_id": str(context.organization_id),
        "customer_id": str(customer_id),
        "customer_name": customer.get("name") or "Customer",
        "company": customer.get("company") or "Unknown company",
    }
    conversations, deals = await asyncio.gather(
        crm_request(context, "GET", "conversations", params={
            "select": "id,subject,channel,occurred_at,transcript,analysis",
            "organization_id": f"eq.{context.organization_id}",
            "customer_id": f"eq.{customer_id}", "order": "occurred_at.desc", "limit": "20",
        }),
        crm_request(context, "GET", "deals", params={
            "select": "id,title,stage,status,value,currency_code,probability_percent,expected_close_date",
            "organization_id": f"eq.{context.organization_id}",
            "customer_id": f"eq.{customer_id}", "deleted_at": "is.null", "order": "updated_at.desc", "limit": "50",
        }),
    )
    sources: list[dict[str, str]] = []
    labels: dict[str, dict[str, str]] = {}
    for conversation in conversations:
        source_id = f"conversation:{conversation['id']}"
        source_text = (
            f"Subject: {conversation.get('subject') or conversation.get('channel') or 'Conversation'}\n"
            f"Date: {conversation.get('occurred_at') or 'unknown'}\n"
            f"Transcript excerpt: {(conversation.get('transcript') or '')[:5000]}\n"
            f"Structured analysis (quotes must still be grounded in the transcript): {json.dumps(conversation.get('analysis') or {}, ensure_ascii=False)}"
        )
        sources.append({"source_id": source_id, "text": source_text})
        labels[source_id] = {"source_id": source_id, "kind": "conversation", "label": f"Conversation · {conversation.get('occurred_at') or 'undated'}"}
    for deal in deals:
        source_id = f"deal:{deal['id']}"
        source_text = (
            f"Deal: {deal.get('title')}\nStage: {deal.get('stage')}\nStatus: {deal.get('status')}\n"
            f"Value: {deal.get('value')} {deal.get('currency_code') or ''}\n"
            f"Probability: {deal.get('probability_percent')}%\nExpected close: {deal.get('expected_close_date')}"
        )
        sources.append({"source_id": source_id, "text": source_text})
        labels[source_id] = {"source_id": source_id, "kind": "deal", "label": str(deal.get("title") or "Deal")}
    memory_available = True
    memory_note = None
    try:
        memories = await asyncio.to_thread(_recall_crm_customer, memory_args, payload.question)
    except Exception:
        memories = []
        memory_available = False
        memory_note = "Hindsight is unavailable; this brief uses CRM records only."
    for index, memory in enumerate(memories):
        source_id = f"memory:{index}"
        sources.append({"source_id": source_id, "text": memory["text"]})
        labels[source_id] = {"source_id": source_id, "kind": "memory", "label": f"Hindsight memory {index + 1}"}
    query = (
        f"Prepare a meeting brief for {memory_args['customer_name']} at {memory_args['company']}. "
        f"Question: {payload.question}. Summarize the customer overview, latest recorded needs and objections, "
        "budget/pricing evidence, stakeholders, commitments, deal status and risks, unanswered questions, "
        "discussion topics and next steps. Keep recorded facts separate from recommendations."
    )
    try:
        result = await asyncio.to_thread(
            answer_customer_history_question,
            question=query,
            history=[],
            evidence=sources,
        )
    except CustomerHistoryChatError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    sections = [
        "## Recorded facts\n" + "\n".join(f"- {item['text']} — ‘{item['evidence_quote']}’" for item in result["facts"]),
        "## Suggested discussion and next steps\n" + "\n".join(f"- {item['text']} — based on ‘{item['evidence_quote']}’" for item in result["recommendations"]),
        "## Unknown or missing information\n" + "\n".join(f"- {item}" for item in result["unknowns"]),
    ]
    brief = "\n\n".join(section for section in sections if section.splitlines()[-1:])
    return {
        "customer_id": customer_id,
        "question": payload.question,
        "brief": brief,
        "recalled_memories": memories,
        "facts": result["facts"],
        "recommendations": result["recommendations"],
        "unknowns": result["unknowns"],
        "evidence": [labels[item["source_id"]] for item in result["evidence"]],
        "memory_available": memory_available,
        "memory_note": memory_note,
    }


@router.post("/customers/{customer_id}/chat", response_model=CustomerChatResponse)
async def chat_about_customer_history(
    customer_id: UUID,
    payload: CustomerChatRequest,
    context: CRMContext = Depends(get_crm_context),
) -> dict[str, Any]:
    """Answer with exact citations from this authorized customer's records."""
    customer_rows = await crm_request(
        context,
        "GET",
        "customers",
        params={
            "select": "id,name,company",
            "organization_id": f"eq.{context.organization_id}",
            "id": f"eq.{customer_id}",
        },
    )
    if not customer_rows:
        raise HTTPException(status_code=404, detail="Customer not found.")
    customer = customer_rows[0]
    conversations, deals = await asyncio.gather(
        crm_request(
            context,
            "GET",
            "conversations",
            params={
                "select": "id,subject,channel,occurred_at,transcript,analysis",
                "organization_id": f"eq.{context.organization_id}",
                "customer_id": f"eq.{customer_id}",
                "order": "occurred_at.desc",
                "limit": "20",
            },
        ),
        crm_request(
            context,
            "GET",
            "deals",
            params={
                "select": "id,title,stage,status,value,currency_code,probability_percent,expected_close_date",
                "organization_id": f"eq.{context.organization_id}",
                "customer_id": f"eq.{customer_id}",
                "deleted_at": "is.null",
                "order": "updated_at.desc",
                "limit": "50",
            },
        ),
    )

    sources: list[dict[str, str]] = []
    source_labels: dict[str, dict[str, str]] = {}
    for conversation in conversations:
        source_id = f"conversation:{conversation['id']}"
        transcript_excerpt = (conversation.get("transcript") or "")[:5000]
        analysis = conversation.get("analysis") or {}
        source_text = (
            f"Subject: {conversation.get('subject') or conversation.get('channel') or 'Conversation'}\n"
            f"Date: {conversation.get('occurred_at') or 'unknown'}\n"
            f"Transcript excerpt: {transcript_excerpt}\n"
            f"Structured analysis (quotes must still be grounded in the transcript): {json.dumps(analysis, ensure_ascii=False)}"
        )
        sources.append({"source_id": source_id, "text": source_text})
        source_labels[source_id] = {
            "source_id": source_id,
            "kind": "conversation",
            "label": f"{conversation.get('subject') or 'Conversation'} · {conversation.get('occurred_at') or 'undated'}",
        }
    for deal in deals:
        source_id = f"deal:{deal['id']}"
        source_text = (
            f"Deal: {deal.get('title')}\nStage: {deal.get('stage')}\nStatus: {deal.get('status')}\n"
            f"Value: {deal.get('value')} {deal.get('currency_code') or ''}\n"
            f"Probability: {deal.get('probability_percent')}%\nExpected close: {deal.get('expected_close_date')}"
        )
        sources.append({"source_id": source_id, "text": source_text})
        source_labels[source_id] = {"source_id": source_id, "kind": "deal", "label": str(deal.get("title") or "Deal")}

    memory_available = True
    memory_note: str | None = None
    memory_args = {
        "organization_id": str(context.organization_id),
        "customer_id": str(customer_id),
        "customer_name": customer.get("name") or "Customer",
        "company": customer.get("company") or "Unknown company",
    }
    try:
        memories = await asyncio.to_thread(
            _recall_crm_customer,
            memory_args,
            f"{payload.question} Focus only on this customer's own history.",
        )
    except Exception:
        memory_available = False
        memory_note = "Hindsight is unavailable right now; this answer can use CRM records only."
        memories = []
    for index, memory in enumerate(memories):
        source_id = f"memory:{index}"
        sources.append({"source_id": source_id, "text": memory["text"]})
        source_labels[source_id] = {
            "source_id": source_id,
            "kind": "memory",
            "label": f"Hindsight {memory.get('type') or 'memory'} {index + 1}",
        }

    try:
        answer = await asyncio.to_thread(
            answer_customer_history_question,
            question=payload.question,
            history=[message.model_dump() for message in payload.history],
            evidence=sources,
        )
    except CustomerHistoryChatError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    cited_sources = [source_labels[item["source_id"]] for item in answer["evidence"]]
    return {
        "customer_id": customer_id,
        **answer,
        "evidence": cited_sources,
        "memory_available": memory_available,
        "memory_note": memory_note,
    }


def _retain_crm_conversation(
    organization_id: str,
    customer_id: str,
    conversation_id: str,
    customer_name: str,
    company: str,
    transcript: str,
) -> str:
    service = HindsightMemoryService()
    try:
        return service.retain_crm_conversation(
            organization_id=organization_id,
            customer_id=customer_id,
            conversation_id=conversation_id,
            customer_name=customer_name,
            company=company,
            transcript=transcript,
        )
    finally:
        service.close()


def _serialize_transcript_analysis(findings: Any) -> dict[str, Any]:
    return {
        "customer_needs": [item.model_dump(mode="json") for item in findings.customer_needs],
        "objections": [item.model_dump(mode="json") for item in findings.objections_and_risks],
        "preferences": [item.model_dump(mode="json") for item in findings.preferences],
        "commitments": [item.model_dump(mode="json") for item in findings.commitments],
        "next_steps": [item.model_dump(mode="json") for item in findings.next_steps],
        "budgets_and_pricing": [item.model_dump(mode="json") for item in findings.budgets_and_pricing],
        "competitors": [item.model_dump(mode="json") for item in findings.competitors],
        "buying_signals": [item.model_dump(mode="json") for item in findings.buying_signals],
        "stakeholders": [item.model_dump(mode="json") for item in findings.stakeholders],
        "technical_requirements": [item.model_dump(mode="json") for item in findings.technical_requirements],
        "security_requirements": [item.model_dump(mode="json") for item in findings.security_requirements],
        "timelines": [item.model_dump(mode="json") for item in findings.timelines],
        "purchase_intent": [item.model_dump(mode="json") for item in findings.purchase_intent],
        "risks_and_blockers": [item.model_dump(mode="json") for item in findings.risks_and_blockers],
        "unanswered_questions": [item.model_dump(mode="json") for item in findings.unanswered_questions],
        "suggested_action": findings.suggested_action.model_dump(mode="json"),
    }


async def _analyze_transcript_without_blocking(transcript: str):
    """Run the synchronous Groq SDK outside FastAPI's async event loop."""
    return await asyncio.to_thread(analyze_transcript_with_groq, transcript)


def _recall_crm_customer(memory_args: dict[str, str], query: str) -> list[dict[str, str]]:
    service = HindsightMemoryService()
    try:
        evidence = service.recall_crm_customer(**memory_args, query=query)
        return [{"type": item.type, "text": item.text} for item in evidence]
    finally:
        service.close()


def _reflect_crm_customer(memory_args: dict[str, str], query: str) -> str:
    service = HindsightMemoryService()
    try:
        return service.reflect_crm_customer(**memory_args, query=query)
    finally:
        service.close()
