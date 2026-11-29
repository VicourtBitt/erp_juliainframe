import threading
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from contracts.models import GeneratedContract
from core.ai import AIError, generate_text
from core.background import run_in_background

from .test_contracts import AI_RESPONSE

CONTEXT = "Contrato de prestação de serviços fotográficos para um casamento em Porto Alegre."


@override_settings(GEMINI_API_KEY="test", BACKGROUND_TASKS_SYNC=True, AI_BACKGROUND_TIMEOUT_SECONDS=240)
class AsyncGenerationTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("ju", password="pw"))

    def create(self):
        return self.client.post(reverse("contracts:creator"), {"context": CONTEXT})

    def test_request_returns_immediately_while_generating(self):
        # The AI call is not made inside the request any more.
        with mock.patch("contracts.views.run_in_background") as bg:
            response = self.create()
        contract = GeneratedContract.objects.get()
        self.assertRedirects(response, contract.get_absolute_url())
        self.assertEqual(contract.status, "generating")
        bg.assert_called_once()
        page = self.client.get(contract.get_absolute_url())
        self.assertTemplateUsed(page, "contracts/generated_pending.html")
        self.assertContains(page, "Gerando contrato com IA")
        status = self.client.get(reverse("contracts:generated_status", args=[contract.pk]))
        self.assertEqual(status.json(), {"status": "generating"})
        # Pages that need the finished contract send the user back to the waiting page.
        for name in ("generated_edit_html", "generated_archive"):
            self.assertRedirects(self.client.get(reverse(f"contracts:{name}", args=[contract.pk]))
                                 if name != "generated_archive" else
                                 self.client.post(reverse(f"contracts:{name}", args=[contract.pk])),
                                 contract.get_absolute_url(), fetch_redirect_response=False)
        download = self.client.get(reverse("contracts:generated_download", args=[contract.pk, "pdf"]))
        self.assertRedirects(download, contract.get_absolute_url(), fetch_redirect_response=False)
        preview = self.client.get(reverse("contracts:generated_preview", args=[contract.pk]))
        self.assertContains(preview, "ainda não disponível")

    @mock.patch("contracts.tasks.generate_text", return_value=AI_RESPONSE)
    def test_background_job_fills_the_draft_with_long_timeout(self, gen):
        self.create()
        contract = GeneratedContract.objects.get()
        self.assertEqual(contract.status, "ready")
        self.assertEqual(contract.title, "Contrato de Prestação de Serviços")
        self.assertEqual(contract.fields, ["client_name", "client_cpf", "total_value"])
        self.assertEqual(gen.call_args.kwargs["timeout"], 240)
        self.assertTemplateUsed(self.client.get(contract.get_absolute_url()), "contracts/generated_detail.html")

    def test_failure_is_shown_and_can_be_retried(self):
        with mock.patch("contracts.tasks.generate_text", side_effect=AIError("A IA demorou mais de 240 segundos")):
            self.create()
        contract = GeneratedContract.objects.get()
        self.assertEqual(contract.status, "failed")
        page = self.client.get(contract.get_absolute_url())
        self.assertContains(page, "demorou mais de 240 segundos")
        self.assertContains(page, "Tentar novamente")
        with mock.patch("contracts.tasks.generate_text", return_value=AI_RESPONSE):
            self.client.post(reverse("contracts:generated_retry", args=[contract.pk]))
        contract.refresh_from_db()
        self.assertEqual((contract.status, contract.error), ("ready", ""))

    def test_invalid_ai_output_fails_instead_of_hanging(self):
        with mock.patch("contracts.tasks.generate_text", return_value="sem blocos de código"):
            self.create()
        contract = GeneratedContract.objects.get()
        self.assertEqual(contract.status, "failed")
        self.assertIn("HTML válido", contract.error)

    def test_unexpected_error_fails_instead_of_hanging(self):
        with mock.patch("contracts.tasks.extract_canvases", side_effect=ValueError("boom")):
            with mock.patch("contracts.tasks.generate_text", return_value=AI_RESPONSE):
                self.create()
        self.assertEqual(GeneratedContract.objects.get().status, "failed")

    def test_stuck_job_is_marked_failed(self):
        contract = GeneratedContract.objects.create(title="x", prompt_context=CONTEXT, status="generating")
        GeneratedContract.objects.filter(pk=contract.pk).update(updated_at=timezone.now() - timedelta(minutes=10))
        status = self.client.get(reverse("contracts:generated_status", args=[contract.pk]))
        self.assertEqual(status.json(), {"status": "failed"})
        contract.refresh_from_db()
        self.assertIn("interrompida", contract.error)

    def test_recent_job_is_not_considered_stuck(self):
        contract = GeneratedContract.objects.create(title="x", prompt_context=CONTEXT, status="generating")
        self.assertFalse(contract.is_stuck)

    def test_list_shows_status(self):
        GeneratedContract.objects.create(title="A", prompt_context=CONTEXT, status="generating")
        GeneratedContract.objects.create(title="B", prompt_context=CONTEXT, status="failed", error="x")
        response = self.client.get(reverse("contracts:generated_list"))
        self.assertContains(response, "Gerando…")
        self.assertContains(response, "Falhou")


class BackgroundRunnerTests(TestCase):
    @override_settings(BACKGROUND_TASKS_SYNC=False)
    def test_runs_in_a_thread_and_swallows_errors(self):
        done = threading.Event()
        thread = run_in_background(lambda: done.set())
        thread.join(timeout=5)
        self.assertTrue(done.is_set())
        failing = run_in_background(mock.Mock(side_effect=RuntimeError("x"), __name__="failing"))
        failing.join(timeout=5)  # must not raise


class AiTimeoutTests(TestCase):
    @override_settings(GEMINI_API_KEY="k", AI_TIMEOUT_SECONDS=25)
    def test_timeout_passed_to_sdk_and_reported(self):
        class ReadTimeout(Exception):
            pass

        with mock.patch("google.genai.Client") as client_cls:
            client_cls.return_value.models.generate_content.side_effect = ReadTimeout("read timed out")
            with self.assertRaisesMessage(AIError, "mais de 25 segundos"):
                generate_text("oi")
            self.assertEqual(client_cls.call_args.kwargs["http_options"].timeout, 25_000)
            with self.assertRaisesMessage(AIError, "mais de 240 segundos"):
                generate_text("oi", timeout=240)
            self.assertEqual(client_cls.call_args.kwargs["http_options"].timeout, 240_000)
