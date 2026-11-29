"""Background generation of AI contracts (see core.background)."""

import logging

from django.conf import settings
from django.utils import timezone

from core.ai import AIError, generate_text

from .models import GeneratedContract
from .prompts import build_contract_prompt
from .rendering import extract_canvases

logger = logging.getLogger(__name__)


def generate_contract(contract_id: int):
    contract = GeneratedContract.objects.filter(pk=contract_id).first()
    if contract is None or contract.status != GeneratedContract.Status.GENERATING:
        return
    try:
        raw = generate_text(build_contract_prompt(contract.prompt_context),
                            timeout=settings.AI_BACKGROUND_TIMEOUT_SECONDS)
        parsed = extract_canvases(raw)
        if not parsed.html:
            raise AIError("A IA não retornou um contrato em HTML válido. Tente novamente.")
    except AIError as exc:
        _fail(contract_id, str(exc))
        return
    except Exception as exc:  # parsing bugs etc.: never leave the draft stuck in "generating"
        logger.exception("Contract generation %s failed", contract_id)
        _fail(contract_id, f"Erro inesperado na geração: {exc}")
        return
    GeneratedContract.objects.filter(pk=contract_id).update(
        status=GeneratedContract.Status.READY,
        error="",
        title=(parsed.title or "Contrato gerado")[:255],
        template_html=parsed.html,
        fields=parsed.fields,
        updated_at=timezone.now(),
    )


def _fail(contract_id: int, message: str):
    GeneratedContract.objects.filter(pk=contract_id).update(
        status=GeneratedContract.Status.FAILED, error=message, updated_at=timezone.now()
    )
