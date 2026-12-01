"""Meta Marketing API (Facebook/Instagram ads) → normalised rows.

Auth: a long-lived access token, ideally a Business Manager *system user*
token, which doesn't expire, with the ``ads_read`` permission on the ad
accounts. Endpoints used: ``/act_<id>/insights`` (daily metrics at campaign
and ad level) and ``/act_<id>/campaigns|adsets|ads`` (names and statuses).
"""

import json
import logging
from decimal import Decimal

import requests
from django.conf import settings

from .rows import AdsAPIError, MetricRow

logger = logging.getLogger(__name__)
GRAPH = "https://graph.facebook.com"


def is_configured() -> bool:
    return bool(settings.META_ACCESS_TOKEN and settings.META_AD_ACCOUNT_IDS)


def account_ids() -> list[str]:
    return [a if a.startswith("act_") else f"act_{a}" for a in settings.META_AD_ACCOUNT_IDS]


def configured_accounts() -> list[str]:
    return account_ids()


def results_from_actions(actions) -> Decimal:
    """Sum of the configured action types (META_RESULT_ACTION_TYPES), e.g. leads or conversations started."""
    wanted = set(settings.META_RESULT_ACTION_TYPES)
    return sum((Decimal(str(a.get("value", 0))) for a in actions or [] if a.get("action_type") in wanted),
               Decimal("0"))


class MetaClient:
    def __init__(self, session=None, token=None, version=None, timeout=30):
        self.session = session or requests.Session()
        self.token = token or settings.META_ACCESS_TOKEN
        self.version = version or settings.META_API_VERSION
        self.timeout = timeout

    def _get_all(self, path: str, params: dict) -> list[dict]:
        url = f"{GRAPH}/{self.version}/{path}"
        params = {**params, "access_token": self.token, "limit": 500}
        items = []
        while url:
            try:
                response = self.session.get(url, params=params, timeout=self.timeout)
                data = response.json()
            except (requests.RequestException, ValueError) as exc:
                raise AdsAPIError(f"Falha de comunicação com a Meta ({type(exc).__name__}).") from exc
            if "error" in data:
                err = data["error"]
                raise AdsAPIError(f"Meta recusou ({err.get('code', '?')}): {err.get('message', 'erro desconhecido')}")
            items.extend(data.get("data", []))
            url = data.get("paging", {}).get("next")
            params = None  # the "next" URL already carries every parameter, including the token
        return items

    def statuses(self, account: str) -> dict[str, str]:
        result = {}
        for edge in ("campaigns", "adsets", "ads"):
            for item in self._get_all(f"{account}/{edge}", {"fields": "id,effective_status"}):
                result[item["id"]] = item.get("effective_status", "")
        return result

    def insights(self, account: str, level: str, date_from, date_to) -> list[dict]:
        fields = ["account_currency", "campaign_id", "campaign_name", "impressions", "clicks",
                  "inline_link_clicks", "spend", "actions", "date_start"]
        if level == "ad":
            fields += ["adset_id", "adset_name", "ad_id", "ad_name"]
        return self._get_all(f"{account}/insights", {
            "level": level,
            "fields": ",".join(fields),
            "time_range": json.dumps({"since": date_from.isoformat(), "until": date_to.isoformat()}),
            "time_increment": 1,
        })


def fetch_rows(date_from, date_to, client: MetaClient | None = None) -> list[MetricRow]:
    client = client or MetaClient()
    rows = []
    for account in account_ids():
        status = client.statuses(account)
        for level in ("campaign", "ad"):
            for item in client.insights(account, level, date_from, date_to):
                rows.append(MetricRow(
                    level=level,
                    date=item["date_start"],
                    account_id=account,
                    currency=item.get("account_currency") or "BRL",
                    campaign_id=item["campaign_id"],
                    campaign_name=item.get("campaign_name") or item["campaign_id"],
                    campaign_status=status.get(item["campaign_id"], ""),
                    ad_group_id=item.get("adset_id", ""),
                    ad_group_name=item.get("adset_name", ""),
                    ad_group_status=status.get(item.get("adset_id", ""), ""),
                    ad_id=item.get("ad_id", ""),
                    ad_name=item.get("ad_name", ""),
                    ad_status=status.get(item.get("ad_id", ""), ""),
                    impressions=int(item.get("impressions") or 0),
                    # Link clicks are comparable to Google's clicks; "clicks" counts every click.
                    clicks=int(item.get("inline_link_clicks") or item.get("clicks") or 0),
                    spend=Decimal(str(item.get("spend") or 0)),
                    results=results_from_actions(item.get("actions")),
                ))
    return rows
