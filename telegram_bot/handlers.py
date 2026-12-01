"""Bot commands. Every answer is a fixed query over the app's data (no AI)."""

import html
from dataclasses import dataclass, field
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from django.db.models import Q, Sum
from django.utils import timezone

from core.templatetags.brl import format_brl
from finance import services as finance_services
from finance.models import EntryType, Installment

from .api import keyboard

MAX_ITEMS = 15  # per section, to stay far below Telegram's 4096-character limit

COMMANDS = [
    ("pendentes", "Contas a receber e a pagar deste mês"),
    ("atrasados", "Parcelas vencidas"),
    ("semana", "O que vence nos próximos 7 dias"),
    ("resumo", "Resumo financeiro do mês"),
    ("saldo", "Saldo da conta Asaas"),
    ("cliente", "Parcelas em aberto de um cliente: /cliente nome"),
    ("agenda", "Compromissos dos próximos 7 dias"),
    ("anuncios", "Investimento e resultados dos anúncios"),
    ("ajuda", "Lista de comandos"),
]


@dataclass
class Reply:
    text: str
    buttons: list = field(default_factory=list)  # rows of (label, callback_data)
    parse_mode: str | None = "HTML"

    @property
    def markup(self):
        return keyboard(self.buttons) if self.buttons else None


def esc(value) -> str:
    return html.escape(str(value), quote=False)


def _today() -> date:
    return timezone.localdate()


def _month_bounds(today: date) -> tuple[date, date]:
    start = today.replace(day=1)
    return start, start + relativedelta(months=1, days=-1)


def _open(qs):
    return qs.filter(status=Installment.Status.PENDING).select_related(
        "transaction", "transaction__client"
    ).order_by("due_date", "transaction_id", "number")


def _line(index: int, inst: Installment) -> str:
    tx = inst.transaction
    parts = f" ({inst.number}/{tx.installments_count})" if tx.installments_count > 1 else ""
    who = f" · {esc(tx.client.name)}" if tx.client_id else ""
    flag = " ⚠️" if inst.is_overdue else ""
    return f"{index}. {inst.due_date:%d/%m} · {esc(tx.description)}{parts}{who} · <b>{format_brl(inst.amount)}</b>{flag}"


def _section(title: str, items: list, start_index: int) -> tuple[str, list]:
    """Text block for a list of installments plus (index, installment) pairs for buttons."""
    if not items:
        return f"<b>{title}</b>\nNada. ✅", []
    total = sum((i.amount for i in items), 0)
    shown = items[:MAX_ITEMS]
    lines = [_line(start_index + n, inst) for n, inst in enumerate(shown)]
    if len(items) > len(shown):
        lines.append(f"…e mais {len(items) - len(shown)} (veja no sistema)")
    text = f"<b>{title}</b> — {format_brl(total)}\n" + "\n".join(lines)
    return text, list(enumerate(shown, start=start_index))


def _pay_buttons(indexed: list) -> list:
    buttons = [(f"✅ #{n}", f"pay:{inst.pk}") for n, inst in indexed]
    return [buttons[i:i + 5] for i in range(0, len(buttons), 5)]


def _receivable_payable_reply(title: str, qs, empty: str) -> Reply:
    receivable = list(_open(qs.filter(transaction__type=EntryType.SALE)))
    payable = list(_open(qs.filter(transaction__type=EntryType.EXPENSE)))
    if not receivable and not payable:
        return Reply(f"<b>{title}</b>\n{empty}")
    text_in, idx_in = _section("💰 A receber", receivable, 1)
    text_out, idx_out = _section("💸 A pagar", payable, len(idx_in) + 1)
    footer = "\nToque em ✅ #n para marcar a parcela como paga." if idx_in or idx_out else ""
    return Reply(f"<b>{title}</b>\n\n{text_in}\n\n{text_out}{footer}", _pay_buttons(idx_in + idx_out))


# --- commands ------------------------------------------------------------------

def cmd_help(args="") -> Reply:
    lines = "\n".join(f"/{name} — {esc(desc)}" for name, desc in COMMANDS)
    return Reply(f"<b>JuContract</b> 🤖\n\n{lines}")


def cmd_pendentes(args="") -> Reply:
    today = _today()
    start, end = _month_bounds(today)
    qs = Installment.objects.filter(due_date__range=(start, end))
    return _receivable_payable_reply(f"Pendentes de {today:%m/%Y}", qs, "Nada pendente neste mês. ✅")


def cmd_atrasados(args="") -> Reply:
    return _receivable_payable_reply("Parcelas vencidas", Installment.objects.overdue(), "Nenhuma parcela vencida. ✅")


def cmd_semana(args="") -> Reply:
    today = _today()
    qs = Installment.objects.filter(due_date__range=(today, today + timedelta(days=7)))
    return _receivable_payable_reply("Próximos 7 dias", qs, "Nada vence nos próximos 7 dias. ✅")


def cmd_resumo(args="") -> Reply:
    today = _today()
    start, end = _month_bounds(today)
    k = finance_services.dashboard_data(start, end)["kpis"]
    paid_sales = Installment.objects.filter(
        transaction__type=EntryType.SALE, status=Installment.Status.PAID, payment_date__range=(start, end)
    ).aggregate(v=Sum("amount"))["v"] or 0
    text = (
        f"<b>Resumo de {today:%m/%Y}</b>\n\n"
        f"Entradas previstas: <b>{format_brl(k['income'])}</b>\n"
        f"Já recebido no mês: <b>{format_brl(paid_sales)}</b>\n"
        f"Saídas previstas: <b>{format_brl(k['expense'])}</b>\n"
        f"Resultado previsto: <b>{format_brl(k['profit'])}</b>\n"
        f"Ticket médio (vendas): {format_brl(k['avg_ticket'])}\n"
        f"Total atrasado (geral): <b>{format_brl(k['overdue'])}</b>"
    )
    return Reply(text)


def cmd_saldo(args="") -> Reply:
    from asaas.client import is_configured
    from asaas.services import get_balance

    if not is_configured():
        return Reply("A integração com o Asaas não está configurada.")
    balance = get_balance()
    if balance is None:
        return Reply("Não foi possível consultar o saldo no Asaas agora. Tente novamente mais tarde.")
    return Reply(f"Saldo no Asaas: <b>{format_brl(balance)}</b>")


def cmd_cliente(args="") -> Reply:
    from clients.models import Client, only_digits

    term = args.strip()
    if not term:
        return Reply("Use: /cliente <i>nome ou CPF/CNPJ</i>")
    cond = Q(name__icontains=term)
    if digits := only_digits(term):
        cond |= Q(document__contains=digits)
    matches = list(Client.objects.filter(cond).order_by("name")[:6])
    if not matches:
        return Reply(f"Nenhum cliente encontrado para “{esc(term)}”.")
    if len(matches) > 1:
        names = "\n".join(f"• {esc(c.name)} ({c.document_display})" for c in matches[:5])
        more = "\n…" if len(matches) > 5 else ""
        return Reply(f"Encontrei {len(matches)}{'+' if len(matches) > 5 else ''} clientes:\n{names}{more}\n\nSeja mais específico.")

    client = matches[0]
    items = list(_open(Installment.objects.filter(transaction__client=client, transaction__type=EntryType.SALE)))
    header = f"<b>{esc(client.name)}</b> · {client.document_display}"
    if not items:
        return Reply(f"{header}\nNenhuma parcela em aberto. ✅")
    text, indexed = _section("💰 Em aberto", items, 1)
    buttons = _pay_buttons(indexed)
    from asaas.sharing import shareable_charges

    seen = []
    for inst in items:
        tx = inst.transaction
        if tx.pk not in seen and shareable_charges(tx):
            seen.append(tx.pk)
            buttons.append([(f"🔗 Links: {tx.description[:40]}", f"links:{tx.pk}")])
    return Reply(f"{header}\n\n{text}", buttons)


def _appointments_between(first_day: date, last_day: date):
    from agenda.models import Appointment

    start, end = Appointment.all_day_bounds(first_day, last_day)
    return list(Appointment.objects.filter(start__lte=end, end__gte=start).select_related("client"))


def _appointment_line(appt) -> str:
    when = "dia inteiro" if appt.all_day else f"{appt.local_start:%H:%M}–{appt.local_end:%H:%M}"
    extra = "".join(f" · {esc(v)}" for v in (appt.client.name if appt.client_id else "", appt.location) if v)
    return f"• {appt.local_start:%d/%m} {when} · <b>{esc(appt.title)}</b>{extra}"


def cmd_agenda(args="") -> Reply:
    today = _today()
    items = _appointments_between(today, today + timedelta(days=7))
    if not items:
        return Reply("<b>Agenda – próximos 7 dias</b>\nNada agendado. ✅")
    shown = items[:MAX_ITEMS]
    more = f"\n…e mais {len(items) - len(shown)}" if len(items) > len(shown) else ""
    return Reply("<b>Agenda – próximos 7 dias</b>\n" + "\n".join(_appointment_line(a) for a in shown) + more)


def _ads_line(label: str, t: dict) -> str:
    cpr = f" ({format_brl(t['cpr'])} cada)" if t.get("cpr") is not None else ""
    return (f"{label}: <b>{format_brl(t['spend'])}</b> · {t['clicks']} cliques · "
            f"{t['results']:.0f} resultados{cpr}")


def cmd_anuncios(args="") -> Reply:
    from ads import services as ads_services

    if not ads_services.configured_platforms():
        return Reply("A integração de anúncios (Meta / Google Ads) não está configurada.")
    today = _today()
    yesterday = today - timedelta(days=1)
    week = ads_services.summary(today - timedelta(days=7), yesterday)
    day = ads_services.summary(yesterday, yesterday)
    lines = ["<b>📣 Anúncios</b>", _ads_line(f"Ontem ({yesterday:%d/%m})", day["totals"]),
             _ads_line("Últimos 7 dias", week["totals"])]
    names = {"meta": "Meta", "google": "Google Ads"}
    for key, totals in week["by_platform"].items():
        lines.append("  " + _ads_line(names.get(key, key), totals))
    top = week["campaigns"][:3]
    if top:
        lines.append("\n<b>Maiores investimentos (7 dias)</b>")
        lines += [f"• {esc(c['campaign__name'])} – {format_brl(c['spend'])}" for c in top]
    return Reply("\n".join(lines))


COMMAND_HANDLERS = {
    "agenda": cmd_agenda,
    "anuncios": cmd_anuncios,
    "start": cmd_help,
    "ajuda": cmd_help,
    "help": cmd_help,
    "pendentes": cmd_pendentes,
    "atrasados": cmd_atrasados,
    "semana": cmd_semana,
    "resumo": cmd_resumo,
    "saldo": cmd_saldo,
    "cliente": cmd_cliente,
}


def handle_text(text: str) -> Reply:
    text = (text or "").strip()
    if not text.startswith("/"):
        return Reply("Use um dos comandos abaixo.\n\n" + cmd_help().text)
    command, _, args = text[1:].partition(" ")
    command = command.split("@", 1)[0].lower()  # "/pendentes@MeuBot" in groups
    handler = COMMAND_HANDLERS.get(command)
    if handler is None:
        return Reply("Comando desconhecido.\n\n" + cmd_help().text)
    return handler(args)


# --- inline buttons ------------------------------------------------------------------

def _describe(inst: Installment) -> str:
    tx = inst.transaction
    parts = f" – parcela {inst.number}/{tx.installments_count}" if tx.installments_count > 1 else ""
    return f"{esc(tx.description)}{parts} · {format_brl(inst.amount)} · vence {inst.due_date:%d/%m/%Y}"


def handle_callback(data: str) -> Reply:
    action, _, value = (data or "").partition(":")
    if action == "cancel":
        return Reply("Cancelado. Nada foi alterado.")
    if action == "links":
        return _links_reply(value)
    if action not in {"pay", "payok"} or not value.isdigit():
        return Reply("Ação inválida ou expirada.")
    inst = Installment.objects.select_related("transaction").filter(pk=int(value)).first()
    if inst is None:
        return Reply("Essa parcela não existe mais.")
    if inst.status == Installment.Status.PAID:
        return Reply(f"Essa parcela já está paga ({inst.payment_date:%d/%m/%Y}).\n{_describe(inst)}")
    verb = "recebida" if inst.transaction.type == EntryType.SALE else "paga"
    if action == "pay":
        return Reply(
            f"Marcar como {verb} hoje?\n{_describe(inst)}",
            [[("✅ Confirmar", f"payok:{inst.pk}"), ("Cancelar", "cancel")]],
        )
    inst.mark_paid()
    text = f"✅ Parcela marcada como {verb}.\n{_describe(inst)}"
    open_charge = inst.asaas_charges.exclude(
        status__in=["RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH", "REFUNDED", "DELETED"]
    ).exists()
    if open_charge:
        text += "\n⚠️ Ainda há uma cobrança em aberto no Asaas: cancele-a no sistema para evitar pagamento em duplicidade."
    return Reply(text)


def _links_reply(value: str) -> Reply:
    from asaas.sharing import payment_message, shareable_charges
    from finance.models import Transaction

    tx = Transaction.objects.select_related("client").filter(pk=int(value) if value.isdigit() else 0).first()
    charges = shareable_charges(tx) if tx else []
    if not charges:
        return Reply("Não há cobranças em aberto com link para essa venda.")
    # Plain text so it can be forwarded to the client as-is.
    return Reply(payment_message(tx, charges), parse_mode=None)


# --- notifications -------------------------------------------------------------

def payment_received_text(inst: Installment) -> str:
    tx = inst.transaction
    who = f"{esc(tx.client.name)} – " if tx.client_id else ""
    parts = f" – parcela {inst.number}/{tx.installments_count}" if tx.installments_count > 1 else ""
    return f"💰 <b>Pagamento recebido</b>\n{who}{esc(tx.description)}{parts}\n<b>{format_brl(inst.amount)}</b>"


def _ads_yesterday(today: date) -> str | None:
    from ads import services as ads_services

    if not ads_services.configured_platforms():
        return None
    yesterday = today - timedelta(days=1)
    totals = ads_services.summary(yesterday, yesterday)["totals"]
    if not totals["spend"]:
        return None
    return "📣 " + _ads_line("Anúncios ontem", totals)


def digest_text(today: date | None = None) -> str | None:
    """Morning digest: today's appointments, overdue and due today. None when there's nothing to report."""
    today = today or _today()
    overdue = list(_open(Installment.objects.overdue()))
    due_today = list(_open(Installment.objects.filter(due_date=today)))
    appointments = _appointments_between(today, today)
    ads_line = _ads_yesterday(today)
    if not overdue and not due_today and not appointments and not ads_line:
        return None
    blocks = [f"☀️ <b>Bom dia! Resumo de {today:%d/%m/%Y}</b>"]
    if appointments:
        blocks.append("📅 <b>Hoje na agenda</b>\n" + "\n".join(_appointment_line(a) for a in appointments))
    for title, items in (("Vence hoje", due_today), ("Vencidas", overdue)):
        if not items:
            continue
        sale = [i for i in items if i.transaction.type == EntryType.SALE]
        expense = [i for i in items if i.transaction.type == EntryType.EXPENSE]
        if sale:
            blocks.append(_section(f"💰 {title} – a receber", sale, 1)[0])
        if expense:
            blocks.append(_section(f"💸 {title} – a pagar", expense, 1)[0])
    if ads_line:
        blocks.append(ads_line)
    blocks.append("Use /pendentes para ver o mês e marcar pagamentos.")
    return "\n\n".join(blocks)
