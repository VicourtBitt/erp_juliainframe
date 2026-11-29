"""Minimal HTTP client for the Asaas v3 REST API.

Everything that depends on Asaas' wire format (URLs, header names, field
names) lives in this module and in ``constants.py`` so it can be checked
against the official docs (https://docs.asaas.com) in one place.
"""

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


class AsaasError(Exception):
    def __init__(self, message, status=None, errors=None):
        super().__init__(message)
        self.status = status
        self.errors = errors or []


class AsaasNotConfigured(AsaasError):
    pass


def is_configured() -> bool:
    return bool(settings.ASAAS_API_KEY)


class AsaasClient:
    def __init__(self, api_key=None, base_url=None, timeout=None, session=None):
        self.api_key = api_key if api_key is not None else settings.ASAAS_API_KEY
        if not self.api_key:
            raise AsaasNotConfigured("ASAAS_API_KEY não configurada.")
        self.base_url = (base_url or settings.ASAAS_BASE_URL).rstrip("/")
        self.timeout = timeout or settings.ASAAS_TIMEOUT
        self.session = session or requests.Session()

    # --- transport ---------------------------------------------------------
    def _request(self, method, path, *, json=None, params=None):
        url = f"{self.base_url}/{path.lstrip('/')}"
        headers = {
            "access_token": self.api_key,
            "Content-Type": "application/json",
            "User-Agent": "jucontract-erp",
        }
        try:
            response = self.session.request(
                method, url, json=json, params=params, headers=headers, timeout=self.timeout
            )
        except requests.RequestException as exc:
            logger.warning("Asaas %s %s failed: %s", method, path, exc)
            raise AsaasError(f"Falha de comunicação com o Asaas: {exc}") from exc

        try:
            data = response.json() if response.content else {}
        except ValueError:
            data = {}
        if response.status_code >= 400:
            errors = data.get("errors") if isinstance(data, dict) else None
            detail = "; ".join(e.get("description", "") for e in errors or []) or response.reason
            logger.warning("Asaas %s %s -> %s: %s", method, path, response.status_code, detail)
            raise AsaasError(f"Asaas recusou a operação ({response.status_code}): {detail}",
                             status=response.status_code, errors=errors)
        return data

    # --- customers ---------------------------------------------------------
    def create_customer(self, payload: dict) -> dict:
        return self._request("POST", "customers", json=payload)

    def update_customer(self, customer_id: str, payload: dict) -> dict:
        return self._request("PUT", f"customers/{customer_id}", json=payload)

    # --- payments ----------------------------------------------------------
    def create_payment(self, payload: dict) -> dict:
        return self._request("POST", "payments", json=payload)

    def get_payment(self, payment_id: str) -> dict:
        return self._request("GET", f"payments/{payment_id}")

    def delete_payment(self, payment_id: str) -> dict:
        return self._request("DELETE", f"payments/{payment_id}")

    def get_pix_qr_code(self, payment_id: str) -> dict:
        """{"encodedImage": <base64 png>, "payload": <copia e cola>, "expirationDate": ...}"""
        return self._request("GET", f"payments/{payment_id}/pixQrCode")

    def get_identification_field(self, payment_id: str) -> dict:
        """{"identificationField": <linha digitável>, "nossoNumero": ..., "barCode": ...}"""
        return self._request("GET", f"payments/{payment_id}/identificationField")

    # --- account -----------------------------------------------------------
    def get_balance(self) -> dict:
        return self._request("GET", "finance/balance")
