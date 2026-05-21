from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    get_current_user,
    get_db_session,
    get_settings_dependency,
    require_active_user,
    require_csrf,
)
from app.core.config import Settings
from app.models.users import User
from app.schemas.billing import (
    CheckoutSessionRequest,
    CheckoutSessionResponse,
    CustomerPortalSessionResponse,
    MembershipSnapshot,
    StripeWebhookResponse,
)
from app.services.billing import BillingService
from app.services.membership import MembershipPolicyService

router = APIRouter()


def get_billing_service(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> BillingService:
    return BillingService(session=session, settings=settings)


def get_membership_service(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> MembershipPolicyService:
    return MembershipPolicyService(session=session, settings=settings)


@router.get("/membership", response_model=MembershipSnapshot)
async def get_membership(
    user: User = Depends(require_active_user),
    service: MembershipPolicyService = Depends(get_membership_service),
) -> MembershipSnapshot:
    return await service.snapshot(user=user)


@router.post(
    "/checkout-sessions",
    response_model=CheckoutSessionResponse,
    dependencies=[Depends(require_csrf)],
)
async def create_checkout_session(
    payload: CheckoutSessionRequest,
    current_user: CurrentUser = Depends(get_current_user),
    service: BillingService = Depends(get_billing_service),
) -> CheckoutSessionResponse:
    return await service.create_checkout_session(current_user=current_user, payload=payload)


@router.post(
    "/customer-portal-sessions",
    response_model=CustomerPortalSessionResponse,
    dependencies=[Depends(require_csrf)],
)
async def create_customer_portal_session(
    current_user: CurrentUser = Depends(get_current_user),
    service: BillingService = Depends(get_billing_service),
) -> CustomerPortalSessionResponse:
    return await service.create_customer_portal_session(current_user=current_user)


@router.post(
    "/stripe/webhook",
    response_model=StripeWebhookResponse,
    status_code=status.HTTP_200_OK,
)
async def stripe_webhook(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    service: BillingService = Depends(get_billing_service),
) -> StripeWebhookResponse:
    return await service.handle_webhook(
        payload=await request.body(),
        signature=stripe_signature,
    )
