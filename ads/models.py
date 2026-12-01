"""Advertising data pulled from Meta (Facebook/Instagram) and Google Ads.

The hierarchy is the same on both platforms: campaign → ad group → ad. Meta
calls the middle level an "ad set". Daily metrics are stored at two levels:

* campaign level (``CampaignDailyMetric``): the source of truth for totals,
  which includes Google Performance Max campaigns that have no ad-level rows;
* ad level (``AdDailyMetric``): used to drill down. Ad group figures are the
  sum of their ads.
"""

from decimal import Decimal

from django.db import models


class Platform(models.TextChoices):
    META = "meta", "Meta"
    GOOGLE = "google", "Google Ads"


class Campaign(models.Model):
    """An ad campaign on Meta or Google Ads."""

    platform = models.CharField("plataforma", max_length=10, choices=Platform.choices)
    account_id = models.CharField("conta de anúncios", max_length=40)
    external_id = models.CharField("ID na plataforma", max_length=40)
    name = models.CharField("nome", max_length=255)
    status = models.CharField(max_length=40, blank=True)
    currency = models.CharField("moeda", max_length=3, default="BRL")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "campanha"
        ordering = ["platform", "name"]
        constraints = [models.UniqueConstraint(fields=["platform", "external_id"], name="unique_campaign")]

    def __str__(self):
        return f"{self.get_platform_display()}: {self.name}"


class AdGroup(models.Model):
    """A Meta ad set or a Google Ads ad group."""

    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="ad_groups")
    external_id = models.CharField("ID na plataforma", max_length=40)
    name = models.CharField("nome", max_length=255)
    status = models.CharField(max_length=40, blank=True)

    class Meta:
        verbose_name = "conjunto / grupo de anúncios"
        verbose_name_plural = "conjuntos / grupos de anúncios"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["campaign", "external_id"], name="unique_ad_group")]

    def __str__(self):
        return self.name


class Ad(models.Model):
    """A single ad."""

    ad_group = models.ForeignKey(AdGroup, on_delete=models.CASCADE, related_name="ads")
    external_id = models.CharField("ID na plataforma", max_length=40)
    name = models.CharField("nome", max_length=255)
    status = models.CharField(max_length=40, blank=True)

    class Meta:
        verbose_name = "anúncio"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["ad_group", "external_id"], name="unique_ad")]

    def __str__(self):
        return self.name


class MetricFields(models.Model):
    """Additive daily metrics shared by both levels."""

    date = models.DateField("dia")
    impressions = models.PositiveBigIntegerField("impressões", default=0)
    clicks = models.PositiveBigIntegerField("cliques", default=0)
    spend = models.DecimalField("investimento", max_digits=14, decimal_places=2, default=Decimal("0"))
    results = models.DecimalField(
        "resultados", max_digits=14, decimal_places=2, default=Decimal("0"),
        help_text="Meta: soma das ações configuradas em META_RESULT_ACTION_TYPES; Google Ads: conversões.",
    )

    class Meta:
        abstract = True


class CampaignDailyMetric(MetricFields):
    """One campaign's metrics for one day (the source of truth for totals)."""

    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="daily_metrics")

    class Meta:
        verbose_name = "métrica diária de campanha"
        verbose_name_plural = "métricas diárias de campanhas"
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["campaign", "date"], name="unique_campaign_day")]


class AdDailyMetric(MetricFields):
    """One ad's metrics for one day (used for the ad group / ad drill-down)."""

    ad = models.ForeignKey(Ad, on_delete=models.CASCADE, related_name="daily_metrics")

    class Meta:
        verbose_name = "métrica diária de anúncio"
        verbose_name_plural = "métricas diárias de anúncios"
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["ad", "date"], name="unique_ad_day")]


class SyncRun(models.Model):
    """One import run per platform, for the "last updated" display and error reporting."""

    class Status(models.TextChoices):
        RUNNING = "running", "Em andamento"
        OK = "ok", "Concluída"
        FAILED = "failed", "Falhou"

    platform = models.CharField(max_length=10, choices=Platform.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    date_from = models.DateField()
    date_to = models.DateField()
    rows = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "sincronização de anúncios"
        verbose_name_plural = "sincronizações de anúncios"
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.get_platform_display()} {self.date_from}–{self.date_to} ({self.status})"
