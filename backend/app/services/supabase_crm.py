"""Authenticated Supabase Auth and PostgREST access for CRM endpoints."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from decimal import Decimal
import json
from typing import Any
from uuid import UUID

import httpx
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class CRMContext:
    """Request-scoped caller token and membership-derived organization."""

    client: httpx.AsyncClient
    base_url: str
    anon_key: str
    access_token: str
    user_id: UUID
    organization_id: UUID

    @property
    def rest_url(self) -> str:
        return f"{self.base_url}/rest/v1"

    @property
    def headers(self) -> dict[str, str]:
        return {
            "apikey": self.anon_key,
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }


def _raise_remote_error(response: httpx.Response, *, auth: bool = False) -> None:
    if response.is_success:
        return

    if auth and response.status_code in (400, 401, 403, 404):
        raise HTTPException(status_code=401, detail="Invalid or expired access token.")
    if response.status_code == 401:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if response.status_code == 403:
        raise HTTPException(status_code=403, detail="Access denied.")
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="CRM record not found.")

    try:
        parsed_error = response.json()
        error: dict[str, Any] = parsed_error if isinstance(parsed_error, dict) else {}
    except ValueError:
        error = {}
    code = error.get("code")
    if response.status_code == 409 or code == "23505":
        raise HTTPException(status_code=409, detail="CRM record conflicts with existing data.")
    if code in {"23503", "23514", "23502", "22P02"} or response.status_code == 400:
        raise HTTPException(status_code=422, detail="CRM data violates a schema constraint.")
    if response.status_code >= 500:
        raise HTTPException(status_code=502, detail="Supabase CRM service is unavailable.")
    raise HTTPException(status_code=502, detail="Supabase CRM request failed.")


async def get_crm_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    organization_selector: UUID | None = Header(default=None, alias="X-Organization-ID"),
) -> AsyncIterator[CRMContext]:
    """Validate the caller with Supabase Auth and resolve a member organization.

    The organization header is only a selector for users with multiple
    memberships. It is accepted only if a membership row is returned for the
    authenticated user using that user's access token and RLS.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="A Supabase bearer token is required.")
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise HTTPException(status_code=503, detail="Supabase Auth is not configured on the backend.")

    base_url = settings.supabase_url.rstrip("/")
    anon_key = settings.supabase_anon_key
    access_token = credentials.credentials

    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
        common_headers = {"apikey": anon_key, "Authorization": f"Bearer {access_token}"}
        try:
            auth_response = await client.get(f"{base_url}/auth/v1/user", headers=common_headers)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=503, detail="Supabase Auth could not be reached.") from exc
        _raise_remote_error(auth_response, auth=True)
        try:
            auth_user = auth_response.json()
            user_id = UUID(str(auth_user["id"]))
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(status_code=401, detail="Supabase returned an invalid user identity.") from exc

        membership_params: dict[str, str] = {
            "select": "organization_id",
            "user_id": f"eq.{user_id}",
        }
        if organization_selector is not None:
            membership_params["organization_id"] = f"eq.{organization_selector}"
        try:
            membership_response = await client.get(
                f"{base_url}/rest/v1/organization_memberships",
                headers={**common_headers, "Accept": "application/json"},
                params=membership_params,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=503, detail="Supabase membership lookup failed.") from exc
        _raise_remote_error(membership_response)
        try:
            memberships = membership_response.json()
            organization_ids = [UUID(str(row["organization_id"])) for row in memberships]
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(status_code=502, detail="Supabase returned invalid membership data.") from exc

        if not organization_ids:
            raise HTTPException(status_code=403, detail="No organization membership was found for this user.")
        if len(organization_ids) > 1:
            raise HTTPException(
                status_code=409,
                detail="Select an organization with X-Organization-ID.",
            )

        context = CRMContext(
            client=client,
            base_url=base_url,
            anon_key=anon_key,
            access_token=access_token,
            user_id=user_id,
            organization_id=organization_ids[0],
        )
        yield context


async def crm_request(
    context: CRMContext,
    method: str,
    table: str,
    *,
    params: dict[str, str | int] | None = None,
    body: dict[str, Any] | None = None,
    return_representation: bool = False,
) -> Any:
    """Call PostgREST with the caller token, allowing Supabase RLS to decide."""
    headers = context.headers
    if return_representation:
        headers["Prefer"] = "return=representation"
    try:
        response = await context.client.request(
            method,
            f"{context.rest_url}/{table}",
            headers=headers,
            params=params,
            json=body,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Supabase CRM service could not be reached.") from exc
    _raise_remote_error(response)
    if not response.content:
        return None
    try:
        return json.loads(response.text, parse_float=Decimal)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Supabase returned an invalid CRM response.") from exc
