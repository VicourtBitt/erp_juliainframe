from datetime import date
from decimal import Decimal
from io import StringIO
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from ads import google_ads, meta, services
from ads.models import Ad, AdDailyMetric, AdGroup, Campaign, CampaignDailyMetric, SyncRun
from ads.rows import AdsAPIError

TODAY = date(2026, 12, 2)
META_SETTINGS = dict(META_ACCESS_TOKEN="meta-token", META_AD_ACCOUNT_IDS=["123"], META_API_VERSION="v23.0",
                     META_RESULT_ACTION_TYPES=["lead", "onsite_conversion.messaging_conversation_started_7d"])
GOOGLE_SETTINGS = dict(GOOGLE_ADS_DEVELOPER_TOKEN="dev", GOOGLE_ADS_CLIENT_ID="cid", GOOGLE_ADS_CLIENT_SECRET="sec",
                       GOOGLE_ADS_REFRESH_TOKEN="ref", GOOGLE_ADS_CUSTOMER_IDS=["111-222-3333"],
                       GOOGLE_ADS_LOGIN_CUSTOMER_ID="999-000-1111", GOOGLE_ADS_API_VERSION="v21")
NO_ADS = dict(META_ACCESS_TOKEN="", META_AD_ACCOUNT_IDS=[], GOOGLE_ADS_DEVELOPER_TOKEN="", GOOGLE_ADS_CUSTOMER_IDS=[])


class Resp:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def json(self):
        return self.body


def meta_insight(level, day, campaign="c1", spend="10.00", impressions="1000", link_clicks="20", leads="2", **extra):
    row = {"account_currency": "BRL", "campaign_id": campaign, "campaign_name": f"Campanha {campaign}",
           "impressions": impressions, "clicks": "50", "inline_link_clicks": link_clicks, "spend": spend,
           "actions": [{"action_type": "lead", "value": leads}, {"action_type": "link_click", "value": "99"}],
           "date_start": day, "date_stop": day}
    if level == "ad":
        row.update({"adset_id": extra.get("adset", "s1"), "adset_name": "Público quente",
                    "ad_id": extra.get("ad", "a1"), "ad_name": extra.get("ad_name", "Vídeo depoimento")})
    return row


class FakeMetaSession:
    def __init__(self, insights_by_level, error=None):
        self.insights, self.error, self.calls = insights_by_level, error, []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        if self.error:
            return Resp({"error": {"code": 190, "message": self.error}})
        if url == "https://graph.facebook.com/next-page":
            return Resp({"data": self.insights["ad"][1:]})
        path = urlparse(url).path
        if path.endswith("/campaigns"):
            return Resp({"data": [{"id": "c1", "effective_status": "ACTIVE"}]})
        if path.endswith("/adsets"):
            return Resp({"data": [{"id": "s1", "effective_status": "ACTIVE"}]})
        if path.endswith("/ads"):
            return Resp({"data": [{"id": "a1", "effective_status": "PAUSED"}]})
        level = params["level"]
        rows = self.insights[level]
        if level == "ad" and len(rows) > 1:  # exercise pagination
            return Resp({"data": rows[:1], "paging": {"next": "https://graph.facebook.com/next-page"}})
        return Resp({"data": rows})


def gads_row(day, cost_micros, campaign=("777", "Pesquisa - Ensaios"), ad=None, conversions=1.5):
    row = {"customer": {"currencyCode": "BRL"}, "campaign": {"id": campaign[0], "name": campaign[1], "status": "ENABLED"},
           "segments": {"date": day},
           "metrics": {"impressions": "500", "clicks": "25", "costMicros": str(cost_micros), "conversions": conversions}}
    if ad:
        row.update({"adGroup": {"id": "88", "name": "Ensaio gestante", "status": "ENABLED"},
                    "adGroupAd": {"ad": {"id": ad, "name": "", "type": "RESPONSIVE_SEARCH_AD"}, "status": "ENABLED"}})
    return row


class FakeGoogleSession:
    def __init__(self, campaign_rows, ad_rows, status=200, error_body=None):
        self.campaign_rows, self.ad_rows, self.status, self.error_body, self.calls = campaign_rows, ad_rows, status, error_body, []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers))
        if self.status >= 400:
            return Resp(self.error_body, self.status)
        rows = self.ad_rows if "FROM ad_group_ad" in json["query"] else self.campaign_rows
        return Resp([{"results": rows[:1]}, {"results": rows[1:]}])  # stream = list of batches


@override_settings(**META_SETTINGS, **GOOGLE_SETTINGS)
class ImportTests(TestCase):
    def meta_session(self):
        return FakeMetaSession({
            "campaign": [meta_insight("campaign", "2026-12-01", spend="30.00", impressions="3000", link_clicks="60", leads="6")],
            "ad": [meta_insight("ad", "2026-12-01", spend="20.00", leads="4"),
                   meta_insight("ad", "2026-12-01", spend="10.00", leads="2", ad="a2", ad_name="Carrossel")],
        })

    def test_meta_import(self):
        session = self.meta_session()
        run = services.sync_platform("meta", days=7, today=TODAY, client=meta.MetaClient(session=session))
        self.assertEqual((run.status, run.rows, run.date_from), ("ok", 3, date(2026, 11, 26)))
        campaign = Campaign.objects.get()
        self.assertEqual((campaign.platform, campaign.account_id, campaign.status), ("meta", "act_123", "ACTIVE"))
        day = campaign.daily_metrics.get()
        self.assertEqual((day.spend, day.impressions, day.clicks, day.results), (Decimal("30.00"), 3000, 60, Decimal("6")))
        self.assertEqual(AdGroup.objects.get().name, "Público quente")
        self.assertEqual(sorted(Ad.objects.values_list("name", flat=True)), ["Carrossel", "Vídeo depoimento"])
        self.assertEqual(Ad.objects.get(external_id="a1").status, "PAUSED")
        url, params = next(c for c in session.calls if "insights" in c[0])
        self.assertEqual(url, "https://graph.facebook.com/v23.0/act_123/insights")
        self.assertEqual((params["access_token"], params["time_increment"]), ("meta-token", 1))
        self.assertEqual(parse_qs(f"t={params['time_range']}")["t"][0], '{"since": "2026-11-26", "until": "2026-12-02"}')

    def test_meta_results_use_configured_actions(self):
        self.assertEqual(meta.results_from_actions([{"action_type": "lead", "value": "3"},
                                                    {"action_type": "link_click", "value": "40"},
                                                    {"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "2"}]),
                         Decimal("5"))

    def test_reimport_replaces_window_idempotently(self):
        for _ in range(2):
            services.sync_platform("meta", days=7, today=TODAY, client=meta.MetaClient(session=self.meta_session()))
        self.assertEqual(CampaignDailyMetric.objects.count(), 1)
        self.assertEqual(AdDailyMetric.objects.count(), 2)
        # An account with no rows in the window has its stale numbers cleared too.
        empty = FakeMetaSession({"campaign": [], "ad": []})
        services.sync_platform("meta", days=7, today=TODAY, client=meta.MetaClient(session=empty))
        self.assertFalse(CampaignDailyMetric.objects.exists())
        self.assertEqual(Campaign.objects.count(), 1)  # entities are kept

    def test_meta_error_is_recorded(self):
        run = services.sync_platform("meta", today=TODAY,
                                     client=meta.MetaClient(session=FakeMetaSession({}, error="Invalid OAuth access token.")))
        self.assertEqual(run.status, "failed")
        self.assertIn("Meta recusou (190): Invalid OAuth access token.", run.error)
        self.assertIsNotNone(run.finished_at)

    def test_google_import_and_performance_max_gap(self):
        session = FakeGoogleSession(
            campaign_rows=[gads_row("2026-12-01", 12_340_000), gads_row("2026-12-01", 5_000_000, campaign=("900", "PMax"))],
            ad_rows=[gads_row("2026-12-01", 12_340_000, ad="555")],
        )
        run = services.sync_platform("google", days=7, today=TODAY, client=google_ads.GoogleAdsClient(session=session))
        self.assertEqual((run.status, run.rows), ("ok", 3))
        url, body, headers = session.calls[0]
        self.assertEqual(url, "https://googleads.googleapis.com/v21/customers/1112223333/googleAds:searchStream")
        self.assertEqual(headers, {"developer-token": "dev", "login-customer-id": "9990001111"})
        self.assertIn("BETWEEN '2026-11-26' AND '2026-12-02'", body["query"])
        search = Campaign.objects.get(external_id="777")
        self.assertEqual(search.daily_metrics.get().spend, Decimal("12.34"))
        self.assertEqual(search.daily_metrics.get().results, Decimal("1.50"))
        self.assertEqual(Ad.objects.get().name, "Responsive Search Ad 555")
        # PMax spend counts in totals even though it has no ads.
        totals = services.summary(date(2026, 11, 26), TODAY)["totals"]
        self.assertEqual(totals["spend"], Decimal("17.34"))
        detail = services.campaign_detail(Campaign.objects.get(external_id="900"), date(2026, 11, 26), TODAY)
        self.assertEqual(detail["unattributed_spend"], Decimal("5.00"))

    def test_google_error_detail(self):
        session = FakeGoogleSession([], [], status=401, error_body=[{"error": {"message": "Request had invalid authentication credentials.",
            "details": [{"errors": [{"message": "The developer token is not approved."}]}]}}])
        run = services.sync_platform("google", today=TODAY, client=google_ads.GoogleAdsClient(session=session))
        self.assertIn("Google Ads recusou (401): The developer token is not approved.", run.error)

    def test_token_refresh_failure_is_reported(self):
        session = mock.Mock()
        session.post.side_effect = RuntimeError("invalid_grant: Token has been expired or revoked.")
        with self.assertRaisesMessage(AdsAPIError, "invalid_grant"):
            google_ads.GoogleAdsClient(session=session).search("1", "SELECT 1")


@override_settings(**META_SETTINGS, **GOOGLE_SETTINGS)
class ReportAndViewTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("ju", password="pw"))
        self.meta_c = Campaign.objects.create(platform="meta", account_id="act_123", external_id="c1", name="Leads Ensaio", status="ACTIVE")
        self.google_c = Campaign.objects.create(platform="google", account_id="1112223333", external_id="777", name="Pesquisa", status="ENABLED")
        for d, spend, clicks, results in [(date(2026, 12, 1), "40", 80, "4"), (date(2026, 11, 30), "20", 20, "0")]:
            CampaignDailyMetric.objects.create(campaign=self.meta_c, date=d, impressions=4000, clicks=clicks, spend=Decimal(spend), results=Decimal(results))
        CampaignDailyMetric.objects.create(campaign=self.google_c, date=date(2026, 12, 1), impressions=1000, clicks=50, spend=Decimal("25"), results=Decimal("5"))
        group = AdGroup.objects.create(campaign=self.meta_c, external_id="s1", name="Público quente")
        ad = Ad.objects.create(ad_group=group, external_id="a1", name="Vídeo")
        AdDailyMetric.objects.create(ad=ad, date=date(2026, 12, 1), impressions=4000, clicks=80, spend=Decimal("40"), results=Decimal("4"))
        patcher = mock.patch("django.utils.timezone.localdate", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_summary_ratios(self):
        data = services.summary(date(2026, 11, 26), TODAY)
        t = data["totals"]
        self.assertEqual((t["spend"], t["clicks"], t["results"]), (Decimal("85"), 150, Decimal("9")))
        self.assertAlmostEqual(float(t["ctr"]), 150 / 9000 * 100, places=4)
        self.assertAlmostEqual(float(t["cpr"]), 85 / 9, places=4)
        self.assertEqual([c["campaign__name"] for c in data["campaigns"]], ["Leads Ensaio", "Pesquisa"])
        self.assertEqual(data["chart"]["spend"][-2], 65.0)  # 01/12: 40 + 25
        self.assertEqual(set(data["by_platform"]), {"meta", "google"})
        self.assertIsNone(services.summary(date(2025, 1, 1), date(2025, 1, 2))["totals"]["cpc"])

    def test_dashboard_page(self):
        response = self.client.get(reverse("ads:dashboard"), {"periodo": "7"})
        self.assertContains(response, "R$ 85,00")
        self.assertContains(response, "Leads Ensaio")
        self.assertContains(response, f"/anuncios/campanhas/{self.meta_c.pk}/")
        self.assertContains(response, "Ativa")
        self.assertNotContains(response, ">ACTIVE<")
        only_google = self.client.get(reverse("ads:dashboard"), {"periodo": "7", "plataforma": "google"})
        self.assertContains(only_google, "R$ 25,00")
        self.assertNotContains(only_google, "Leads Ensaio")
        custom = self.client.get(reverse("ads:dashboard"), {"de": "2026-11-30", "ate": "2026-11-30"})
        self.assertEqual(custom.context["totals"]["spend"], Decimal("20"))

    def test_campaign_page(self):
        response = self.client.get(reverse("ads:campaign", args=[self.meta_c.pk]), {"periodo": "7"})
        self.assertContains(response, "Conjuntos de anúncios")
        self.assertContains(response, "Público quente")
        self.assertContains(response, "Vídeo")
        self.assertContains(response, "R$ 20,00 deste período")  # 30/11 has no ad-level rows

    def test_sync_button_runs_in_background(self):
        with mock.patch("ads.views.run_in_background") as bg:
            self.client.post(reverse("ads:sync"))
        bg.assert_called_once_with(services.sync_all, 30)

    @override_settings(**NO_ADS)
    def test_not_configured(self):
        response = self.client.get(reverse("ads:dashboard"))
        self.assertContains(response, "não configurado")
        self.client.post(reverse("ads:sync"))
        out = StringIO()
        call_command("ads_sync", stdout=out)
        self.assertIn("Nenhuma plataforma", out.getvalue())

    def test_sync_command_reports_failure(self):
        failed = SyncRun(platform="meta", status="failed", error="token expirado", date_from=TODAY, date_to=TODAY)
        ok = SyncRun(platform="google", status="ok", rows=4, date_from=TODAY, date_to=TODAY)
        with mock.patch("ads.services.sync_platform", side_effect=[failed, ok]):
            with self.assertRaisesMessage(CommandError, "Meta: token expirado"):
                call_command("ads_sync", stdout=StringIO())

    def test_telegram(self):
        from telegram_bot.handlers import digest_text, handle_text

        text = handle_text("/anuncios").text
        self.assertIn("Ontem (01/12): <b>R$ 65,00</b> · 130 cliques · 9 resultados", text)
        self.assertIn("Últimos 7 dias: <b>R$ 85,00</b>", text)
        self.assertIn("• Leads Ensaio – R$ 60,00", text)
        self.assertIn("📣 Anúncios ontem: <b>R$ 65,00</b>", digest_text(TODAY))

    @override_settings(**NO_ADS)
    def test_telegram_not_configured(self):
        from telegram_bot.handlers import handle_text

        self.assertIn("não está configurada", handle_text("/anuncios").text)
