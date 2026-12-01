from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


def _br(number: str) -> str:
    return number.replace(",", "X").replace(".", ",").replace("X", ".")


@register.filter
def num(value, places=0):
    """1234567 -> '1.234.567'; with places=2 -> '1.234.567,00'. None -> '—'."""
    if value is None or value == "":
        return "—"
    try:
        return _br(f"{Decimal(value):,.{int(places)}f}")
    except (InvalidOperation, TypeError, ValueError):
        return str(value)


@register.filter
def pct(value):
    """2.345 -> '2,35%'. None -> '—'."""
    return "—" if value is None else _br(f"{Decimal(value):,.2f}") + "%"


@register.filter
def money(value):
    """Currency without the R$ sign problem for None: None -> '—'."""
    from core.templatetags.brl import format_brl

    return "—" if value is None else format_brl(value)


@register.filter
def get_item(mapping, key):
    return mapping.get(key) if mapping else None


STATUS_PT = {
    "ACTIVE": "Ativa", "ENABLED": "Ativa", "PAUSED": "Pausada", "CAMPAIGN_PAUSED": "Campanha pausada",
    "ADSET_PAUSED": "Conjunto pausado", "ARCHIVED": "Arquivada", "DELETED": "Excluída", "REMOVED": "Removida",
    "IN_PROCESS": "Em processamento", "WITH_ISSUES": "Com problemas", "PENDING_REVIEW": "Em análise",
    "DISAPPROVED": "Reprovada",
}


@register.filter
def status_pt(value):
    """Platform status code -> Portuguese label (unknown codes are shown as they come)."""
    return STATUS_PT.get(value, value) if value else "—"
