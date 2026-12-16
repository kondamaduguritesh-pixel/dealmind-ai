"""Authenticated customer, deal, and conversation CRM endpoints."""

import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Generic, Literal, TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator, model_validator

from app.api.conversation_intelligence import TranscriptAnalysisRequest, analyze_transcript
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


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None


class CustomerDetail(BaseModel):
    customer: CustomerRecord
    deals: list[DealRecord]
    conversations: list[ConversationRecord]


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

    findings = analyze_transcript(TranscriptAnalysisRequest(transcript=payload.transcript))
    analysis = {
        "customer_needs": [item.model_dump(mode="json") for item in findings.customer_needs],
        "objections": [item.model_dump(mode="json") for item in findings.objections_and_risks],
        "preferences": [item.model_dump(mode="json") for item in findings.preferences],
        "commitments": [item.model_dump(mode="json") for item in findings.commitments],
        "next_steps": [item.model_dump(mode="json") for item in findings.next_steps],
        "suggested_action": findings.suggested_action.model_dump(mode="json"),
    }

    body = {
        "organization_id": str(context.organization_id),
        "customer_id": str(customer_id),
        "deal_id": str(payload.deal_id) if payload.deal_id else None,
        "subject": payload.subject,
        "channel": payload.channel,
        "occurred_at": payload.occurred_at.isoformat().replace("+00:00", "Z"),
        "participants": payload.participants,
        "transcript": payload.transcript,
        "summary": findings.summary,
        "analysis": analysis,
        "source_uri": payload.source_uri,
        "external_id": payload.external_id,
    }
    rows = await crm_request(
        context,
        "POST",
        "conversations",
        params={"select": "*"},
        body=body,
        return_representation=True,
    )
    conversation = rows[0]

    try:
        bank_id = await asyncio.to_thread(
            _retain_crm_conversation,
            str(context.organization_id),
            str(customer_id),
            str(conversation["id"]),
            customer.get("name") or "Customer",
            customer.get("company") or "Unknown company",
            payload.transcript,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail={
                "message": "CRM conversation was stored, but Hindsight retention failed.",
                "conversation_id": conversation["id"],
            },
        ) from exc

    return {
        "conversation": conversation,
        "memory": {"status": "retained", "bank_id": bank_id},
    }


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
    query = (
        f"For {memory_args['customer_name']} at {memory_args['company']}: {payload.question} "
        "Use only details supported by stored history. Identify unknowns instead of guessing."
    )
    try:
        memories = await asyncio.to_thread(
            _recall_crm_customer, memory_args, query
        )
        brief = await asyncio.to_thread(
            _reflect_crm_customer, memory_args, query
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="Hindsight could not prepare the customer brief.",
        ) from exc
    return {
        "customer_id": customer_id,
        "question": payload.question,
        "brief": brief,
        "recalled_memories": memories,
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
