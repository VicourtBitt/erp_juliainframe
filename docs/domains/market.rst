Market analysis
===============

The ``market`` app looks up a stock ticker on Yahoo Finance (``yfinance``) and asks Gemini for a
short analysis: overview, geopolitical context, volatility and risk, and a conclusion.

* **Ticker normalisation**: B3 tickers (four letters plus one or two digits, optionally ``F``,
  e.g. ``PETR4``, ``TAEE11``) get the ``.SA`` suffix. Anything else is looked up as typed, e.g.
  ``AAPL``.
* **Display**: the asset's real currency is shown (``R$``, ``US$``…). The last 20 closing prices are
  included in the prompt, and quotes are cached for 10 minutes.
* **Rendering**: the AI's Markdown is converted to HTML and sanitised with ``bleach``; only plain
  formatting tags are allowed.
* **History**: every analysis is saved and listed with pagination. Opening one shows the saved
  text and a fresh 30-day price chart.
* **Timeout**: the AI call runs inside the request, with ``AI_TIMEOUT_SECONDS`` (25 s), so it fails
  with a clear message instead of a Heroku timeout.

The analysis is not investment advice; the prompt asks the model to say so.

Model
-----

.. autoclass:: market.models.MarketAnalysis

Services
--------

.. automodule:: market.services
   :members: normalize_ticker, fetch_quote, build_prompt
