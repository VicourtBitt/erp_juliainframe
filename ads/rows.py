"""Platform-independent row format produced by ads.meta and ads.google_ads."""

from dataclasses import dataclass
from decimal import Decimal


class AdsAPIError(Exception):
    pass


@dataclass
class MetricRow:
    """One day of metrics for a campaign (level="campaign") or an ad (level="ad")."""

    level: str
    date: str  # YYYY-MM-DD
    account_id: str
    currency: str
    campaign_id: str
    campaign_name: str
    campaign_status: str = ""
    ad_group_id: str = ""
    ad_group_name: str = ""
    ad_group_status: str = ""
    ad_id: str = ""
    ad_name: str = ""
    ad_status: str = ""
    impressions: int = 0
    clicks: int = 0
    spend: Decimal = Decimal("0")
    results: Decimal = Decimal("0")
