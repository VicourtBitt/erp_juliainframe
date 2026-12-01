JuContract ERP
==============

JuContract ERP is a contract manager and mini-ERP for a small creative business (photography and
audiovisual services). It is a Django application that covers:

* **cash flow** with installment plans, a dashboard and an audit view;
* **clients** (CPF/CNPJ registry) and **payment receipts** with generated PDFs;
* an **agenda** of appointments mirrored to Google Calendar;
* **contracts**: an AI contract drafter, reusable templates, a file archive and e-signature links;
* **payments through Asaas** (Pix, boleto, card) with automatic confirmation by webhook;
* a **Telegram bot** to check pending items and mark payments from chat;
* **ad performance** from Meta and Google Ads (campaigns, ad sets/ad groups and ads);
* an **AI market analyst** for stock tickers.

It is a port of the earlier Streamlit app ``st_jucontract``. The user interface is in Brazilian
Portuguese; this documentation is in English.

.. toctree::
   :maxdepth: 2
   :caption: Getting started

   overview
   setup
   deployment
   configuration

.. toctree::
   :maxdepth: 2
   :caption: Domains

   domains/core
   domains/finance
   domains/clients
   domains/agenda
   domains/receipts
   domains/contracts
   domains/asaas
   domains/telegram
   domains/ads
   domains/market

.. toctree::
   :maxdepth: 2
   :caption: Operations

   operations
   security
   api

Indices
=======

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
