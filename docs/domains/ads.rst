Ads (Meta + Google Ads)
=======================

The ``ads`` app imports campaign, ad set/ad group and ad performance from **Meta** (Facebook and
Instagram) and **Google Ads**, and shows it in the app and in Telegram. It is read-only: nothing
is changed on the ad platforms.

What you see
------------

* **Dashboard** (``/anuncios/``):

  * filters by platform and by period (7, 30 or 90 days, or a custom range);
  * totals: spend, impressions, clicks with CTR, average CPC, and results with cost per result;
  * a per-platform comparison and a daily chart of spend, clicks and results;
  * the campaign table, sorted by spend.
* **Campaign page**: the same indicators and chart for one campaign, plus tables of its ad sets
  (Meta) or ad groups (Google) and its ads.
* **Telegram**: ``/anuncios`` shows yesterday, the last 7 days per platform and the top campaigns
  by spend. The morning digest adds "📣 Anúncios ontem" when there was spend.

Definitions
~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Metric
     - Meaning
   * - Clicks
     - Google: clicks. Meta: **link clicks** (``inline_link_clicks``), which are comparable to
       Google's; Meta's "all clicks" also counts likes and expansions.
   * - Results
     - Google: conversions. Meta: the sum of the action types listed in
       ``META_RESULT_ACTION_TYPES`` (by default leads and messaging conversations started).
   * - CTR / CPC / cost per result
     - clicks ÷ impressions, spend ÷ clicks, spend ÷ results, over the selected period.

Reach isn't stored: it can't be added across days or ads.

Data model
----------

The hierarchy is the same on both platforms: campaign → ad group (Meta "ad set") → ad. Daily
metrics are stored at **two levels**:

* **campaign level**: the source of truth for every total. It includes Google **Performance Max**
  campaigns, which have no ad-level rows. The campaign page shows any spend not broken down by ad.
* **ad level**: used for the ad set / ad group and ad tables (ad group figures are sums of their
  ads).

Spend is stored in each account's currency. The dashboard warns if accounts use different
currencies.

Import
------

``python manage.py ads_sync`` (daily, on Heroku Scheduler) re-imports the **last 7 days**
(``--days N`` to change it, ``--platform meta|google`` for one platform). The **Sincronizar agora**
button imports the last 30 days in the background.

* For the re-imported window, existing metrics are **replaced** rather than added. Late conversion
  attributions and platform corrections are picked up, and re-runs never double-count.
* Each run is recorded (``SyncRun``), and the dashboard shows the last run and error per platform.
* A failing platform never stops the other one.

Setup: Meta
-----------

1. In **Meta Business Suite → Business settings → Users → System users**, create a system user
   (Admin or Employee). Assign it your **ad account** with view (or "Manage campaigns")
   permission.
2. At **developers.facebook.com**, create an app (type *Business*) and add the **Marketing API**
   product. Under the system user, **Add assets → Apps**, add the app, then **Generate new token**
   with the ``ads_read`` permission. System-user tokens don't expire.
3. Set:

   * ``META_ACCESS_TOKEN``: the token;
   * ``META_AD_ACCOUNT_IDS``: the ad account ID(s) from Ads Manager, with or without ``act_``,
     comma-separated;
   * ``META_RESULT_ACTION_TYPES``: optional, the action types to count as results.

Reading your own ad accounts works with the app's default (development) access; no App Review is
needed for that. ``META_API_VERSION`` (default ``v23.0``) should be raised as Meta retires old
versions, roughly two years after release.

Setup: Google Ads
-----------------

Google Ads needs more setup than Meta:

1. **Developer token**: in a Google Ads **manager account** (MCC), go to **Tools → API Center**
   and apply for a token. Until Google approves *Basic access* it only works with test accounts,
   and approval can take a few days.
2. **OAuth client**: in Google Cloud console, enable the **Google Ads API**. Create an **OAuth
   client ID** of type *Desktop app* and note the client ID and secret. Set the OAuth consent
   screen's publishing status to **In production**: in *Testing*, refresh tokens expire after
   7 days.
3. **Refresh token**: in the `OAuth 2.0 Playground <https://developers.google.com/oauthplayground>`_,
   open the settings (⚙), tick *Use your own OAuth credentials*, and enter the client ID and
   secret. Authorise the scope ``https://www.googleapis.com/auth/adwords`` with the Google user
   that can see the ad account, then exchange the code and copy the **refresh token**.
4. Set:

   * ``GOOGLE_ADS_DEVELOPER_TOKEN``, ``GOOGLE_ADS_CLIENT_ID``, ``GOOGLE_ADS_CLIENT_SECRET`` and
     ``GOOGLE_ADS_REFRESH_TOKEN``;
   * ``GOOGLE_ADS_CUSTOMER_IDS``: the ad account number(s) shown at the top of Google Ads, dashes
     allowed;
   * ``GOOGLE_ADS_LOGIN_CUSTOMER_ID``: the manager account's number, when access goes through it.

``GOOGLE_ADS_API_VERSION`` (default ``v21``) must be raised when Google sunsets old versions,
roughly yearly; the sync error says so when it happens.

.. note::

   The API details (URLs, field names, response formats) are isolated in ``ads/meta.py`` and
   ``ads/google_ads.py``. They were written without access to the platforms' docs and tested
   against fakes of their responses, so check them on the first real sync.

Models
------

.. autoclass:: ads.models.Campaign

.. autoclass:: ads.models.AdGroup

.. autoclass:: ads.models.Ad

.. autoclass:: ads.models.CampaignDailyMetric

.. autoclass:: ads.models.AdDailyMetric

.. autoclass:: ads.models.SyncRun

Services
--------

.. automodule:: ads.services
   :members: sync_platform, sync_all, store_rows, summary, campaign_detail

.. autofunction:: ads.meta.fetch_rows

.. autofunction:: ads.meta.results_from_actions

.. autofunction:: ads.google_ads.fetch_rows
