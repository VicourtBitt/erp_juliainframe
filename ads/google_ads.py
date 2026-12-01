"""Google Ads API (REST, GAQL ``searchStream``) → normalised rows.

Auth needs four things: a **developer token** (Google Ads → Tools → API
Center; Google must approve it before it can read real accounts), an OAuth
**client ID/secret**, and a **refresh token** for a Google user with access
to the account. The access token is refreshed automatically with google-auth.
"""

import logging
from decimal import Decimal

from django.conf import settings

from .rows import AdsAPIError, MetricRow

logger = logging.getLogger(__name__)
API = "https://googleads.googleapis.com"
TOKEN_URI = "https://oauth2.googleapis.com/token"
SCOPES = ["https://www.googleapis.com/auth/adwords"]

CAMPAIGN_QUERY = """
SELECT customer.currency_code, campaign.id, campaign.name, campaign.status, segments.date,
       metrics.impressions, metrics.clicks, metrics.cost_micros, metrics.conversions
FROM campaign
WHERE segments.date BETWEEN '{start}' AND '{end}'
"""

AD_QUERY = """
SELECT customer.currency_code, campaign.id, campaign.name, campaign.status,
       ad_group.id, ad_group.name, ad_group.status,
       ad_group_ad.ad.id, ad_group_ad.ad.name, ad_group_ad.ad.type, ad_group_ad.status, segments.date,
       metrics.impressions, metrics.clicks, metrics.cost_micros, metrics.conversions
FROM ad_group_ad
WHERE segments.date BETWEEN '{start}' AND '{end}'
"""


def is_configured() -> bool:
    return all([settings.GOOGLE_ADS_DEVELOPER_TOKEN, settings.GOOGLE_ADS_CLIENT_ID,
                settings.GOOGLE_ADS_CLIENT_SECRET, settings.GOOGLE_ADS_REFRESH_TOKEN,
                settings.GOOGLE_ADS_CUSTOMER_IDS])


def _digits(value: str) -> str:
    return "".join(ch for ch in value or "" if ch.isdigit())


def configured_accounts() -> list[str]:
    return [_digits(c) for c in settings.GOOGLE_ADS_CUSTOMER_IDS]


class GoogleAdsClient:
    def __init__(self, session=None, version=None, timeout=60):
        self.version = version or settings.GOOGLE_ADS_API_VERSION
        self.timeout = timeout
        if session is None:
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2.credentials import Credentials

            credentials = Credentials(
                token=None, refresh_token=settings.GOOGLE_ADS_REFRESH_TOKEN, token_uri=TOKEN_URI,
                client_id=settings.GOOGLE_ADS_CLIENT_ID, client_secret=settings.GOOGLE_ADS_CLIENT_SECRET,
                scopes=SCOPES,
            )
            session = AuthorizedSession(credentials)
        self.session = session

    def search(self, customer_id: str, query: str) -> list[dict]:
        headers = {"developer-token": settings.GOOGLE_ADS_DEVELOPER_TOKEN}
        if settings.GOOGLE_ADS_LOGIN_CUSTOMER_ID:
            headers["login-customer-id"] = _digits(settings.GOOGLE_ADS_LOGIN_CUSTOMER_ID)
        url = f"{API}/{self.version}/customers/{_digits(customer_id)}/googleAds:searchStream"
        try:
            response = self.session.post(url, json={"query": query}, headers=headers, timeout=self.timeout)
            data = response.json()
        except Exception as exc:  # network, token refresh (invalid_grant), bad JSON
            raise AdsAPIError(f"Falha de comunicação com o Google Ads: {exc}") from exc
        if response.status_code >= 400:
            err = (data[0] if isinstance(data, list) and data else data).get("error", {})
            detail = ""
            for d in err.get("details", []):
                for e in d.get("errors", []):
                    detail = e.get("message", "")
                    break
            raise AdsAPIError(f"Google Ads recusou ({response.status_code}): {detail or err.get('message', '')}")
        batches = data if isinstance(data, list) else [data]
        return [result for batch in batches for result in batch.get("results", [])]


def _metrics(item: dict) -> dict:
    m = item.get("metrics", {})
    return {
        "impressions": int(m.get("impressions") or 0),
        "clicks": int(m.get("clicks") or 0),
        "spend": (Decimal(str(m.get("costMicros") or 0)) / Decimal(1_000_000)).quantize(Decimal("0.01")),
        "results": Decimal(str(m.get("conversions") or 0)).quantize(Decimal("0.01")),
    }


def fetch_rows(date_from, date_to, client: GoogleAdsClient | None = None) -> list[MetricRow]:
    client = client or GoogleAdsClient()
    dates = {"start": date_from.isoformat(), "end": date_to.isoformat()}
    rows = []
    for customer in settings.GOOGLE_ADS_CUSTOMER_IDS:
        customer = _digits(customer)
        for level, query in (("campaign", CAMPAIGN_QUERY), ("ad", AD_QUERY)):
            for item in client.search(customer, query.format(**dates)):
                campaign = item.get("campaign", {})
                group = item.get("adGroup", {})
                ad_group_ad = item.get("adGroupAd", {})
                ad = ad_group_ad.get("ad", {})
                ad_name = ad.get("name") or f"{(ad.get('type') or 'Anúncio').replace('_', ' ').title()} {ad.get('id', '')}"
                rows.append(MetricRow(
                    level=level,
                    date=item.get("segments", {}).get("date", ""),
                    account_id=customer,
                    currency=item.get("customer", {}).get("currencyCode") or "BRL",
                    campaign_id=str(campaign.get("id", "")),
                    campaign_name=campaign.get("name") or str(campaign.get("id", "")),
                    campaign_status=campaign.get("status", ""),
                    ad_group_id=str(group.get("id", "")),
                    ad_group_name=group.get("name", ""),
                    ad_group_status=group.get("status", ""),
                    ad_id=str(ad.get("id", "")) if level == "ad" else "",
                    ad_name=ad_name.strip() if level == "ad" else "",
                    ad_status=ad_group_ad.get("status", ""),
                    **_metrics(item),
                ))
    return rows
