import httpx
from fastapi import APIRouter, Depends, Request, HTTPException, status
from fastapi.responses import RedirectResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.api.deps import get_db
from app.core.config import settings
from app.core.logging import get_logger
from app.models.instagram_account import InstagramAccount

logger = get_logger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/login")
async def login():
    """Redirect the user to Facebook OAuth Dialog."""
    if not settings.meta_app_id or not settings.meta_redirect_uri:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Meta App credentials are not configured in settings/environment.",
        )
    # Required scopes for managing pages, reading comments and sending DMs
    scopes = [
        "instagram_basic",
        "instagram_manage_comments",
        "instagram_manage_messages",
        "pages_show_list",
        "pages_read_engagement",
        "pages_manage_metadata"
    ]
    scope_str = ",".join(scopes)
    fb_oauth_url = (
        f"https://www.facebook.com/v20.0/dialog/oauth?"
        f"client_id={settings.meta_app_id}&"
        f"redirect_uri={settings.meta_redirect_uri}&"
        f"scope={scope_str}&"
        f"response_type=code"
    )
    return RedirectResponse(fb_oauth_url)


@router.get("/callback")
async def callback(code: str, db: AsyncSession = Depends(get_db)):
    """Handle Facebook redirect code, fetch page tokens and link Instagram accounts."""
    if not code:
        raise HTTPException(status_code=400, detail="Missing authorization code")

    async with httpx.AsyncClient() as client:
        # 1. Exchange authorization code for short-lived User Access Token
        token_url = "https://graph.facebook.com/v20.0/oauth/access_token"
        params = {
            "client_id": settings.meta_app_id,
            "redirect_uri": settings.meta_redirect_uri,
            "client_secret": settings.meta_app_secret,
            "code": code,
        }
        resp = await client.get(token_url, params=params)
        if resp.status_code != 200:
            logger.error("oauth_token_exchange_failed", response=resp.text)
            raise HTTPException(status_code=400, detail=f"Failed token exchange: {resp.text}")
        
        short_lived_token = resp.json().get("access_token")

        # 2. Exchange for Long-Lived User Access Token
        exchange_params = {
            "grant_type": "fb_exchange_token",
            "client_id": settings.meta_app_id,
            "client_secret": settings.meta_app_secret,
            "fb_exchange_token": short_lived_token,
        }
        exchange_resp = await client.get(token_url, params=exchange_params)
        if exchange_resp.status_code != 200:
            logger.error("oauth_long_lived_exchange_failed", response=exchange_resp.text)
            raise HTTPException(status_code=400, detail="Failed to get long-lived user token")

        long_lived_user_token = exchange_resp.json().get("access_token")

        # 3. Retrieve Facebook Pages associated with the user and their Page Access Tokens
        pages_url = "https://graph.facebook.com/v20.0/me/accounts"
        pages_resp = await client.get(pages_url, params={"access_token": long_lived_user_token})
        if pages_resp.status_code != 200:
            logger.error("oauth_fetch_pages_failed", response=pages_resp.text)
            raise HTTPException(status_code=400, detail="Failed to retrieve Facebook pages")

        pages_data = pages_resp.json().get("data", [])
        connected_accounts = []

        for page in pages_data:
            page_id = page.get("id")
            page_access_token = page.get("access_token")
            page_name = page.get("name")

            # 4. For each page, query for connected Instagram Business Account ID
            ig_url = f"https://graph.facebook.com/v20.0/{page_id}"
            ig_resp = await client.get(
                ig_url,
                params={
                    "fields": "instagram_business_account,name",
                    "access_token": page_access_token,
                },
            )
            if ig_resp.status_code != 200:
                continue

            ig_data = ig_resp.json()
            ig_business_account = ig_data.get("instagram_business_account")
            if not ig_business_account:
                continue

            ig_business_id = ig_business_account.get("id")

            # 5. Fetch Instagram username
            ig_detail_url = f"https://graph.facebook.com/v20.0/{ig_business_id}"
            ig_detail_resp = await client.get(
                ig_detail_url,
                params={"fields": "username", "access_token": page_access_token},
            )
            if ig_detail_resp.status_code != 200:
                continue

            ig_username = ig_detail_resp.json().get("username", page_name)

            # 6. Store or update Instagram account record in DB
            stmt = select(InstagramAccount).where(InstagramAccount.instagram_business_id == ig_business_id)
            existing_result = await db.execute(stmt)
            acc = existing_result.scalar_one_or_none()

            if not acc:
                acc = InstagramAccount(
                    instagram_business_id=ig_business_id,
                    username=ig_username,
                    page_id=page_id,
                    page_access_token=page_access_token,
                )
                db.add(acc)
            else:
                acc.username = ig_username
                acc.page_id = page_id
                acc.page_access_token = page_access_token

            # Trigger Webhook Subscription on Facebook Page
            # Register the page to receive 'instagram_mentions' and 'comments'
            sub_url = f"https://graph.facebook.com/v20.0/{page_id}/subscribed_apps"
            sub_resp = await client.post(
                sub_url,
                params={
                    "subscribed_fields": "feed,mention,comments",
                    "access_token": page_access_token
                }
            )
            logger.info("page_webhook_subscription_status", page_id=page_id, response=sub_resp.text)

            await db.flush()
            connected_accounts.append(ig_username)

        await db.commit()
        logger.info("oauth_flow_completed", connected=connected_accounts)

    # Redirect back to home/dashboard
    return RedirectResponse(url="/")


@router.get("/accounts", response_model=list[dict])
async def list_connected_accounts(db: AsyncSession = Depends(get_db)):
    """List all connected Instagram Business accounts."""
    result = await db.execute(select(InstagramAccount).order_by(InstagramAccount.created_at.desc()))
    accounts = result.scalars().all()
    return [
        {
            "id": str(acc.id),
            "instagram_business_id": acc.instagram_business_id,
            "username": acc.username,
            "page_id": acc.page_id,
            "created_at": acc.created_at.isoformat() if acc.created_at else None,
        }
        for acc in accounts
    ]


@router.delete("/accounts/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_connected_account(account_id: str, db: AsyncSession = Depends(get_db)):
    """Deletes a connected Instagram Account and all associated rules."""
    try:
        uid = uuid.UUID(account_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid account ID format")

    result = await db.execute(select(InstagramAccount).where(InstagramAccount.id == uid))
    acc = result.scalar_one_or_none()
    if not acc:
        raise HTTPException(status_code=404, detail="Account not found")

    await db.delete(acc)
    await db.commit()
    logger.info("instagram_account_deleted", account_id=account_id)
