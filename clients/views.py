from django.contrib import messages
from django.db.models import Count, ProtectedError, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render

from agenda.views import new_url, upcoming_for
from core.pagination import paginate
from finance.models import EntryType, Installment

from .forms import ClientForm
from .models import Client, only_digits


def client_list(request):
    q = request.GET.get("q", "").strip()
    clients = Client.objects.annotate(n_sales=Count("transactions")).order_by("name")
    if q:
        cond = Q(name__icontains=q) | Q(email__icontains=q)
        if digits := only_digits(q):
            cond |= Q(document__contains=digits)
        clients = clients.filter(cond)
    return render(
        request, "clients/list.html", {"clients": paginate(request, clients), "q": q}
    )


def client_form(request, pk=None):
    obj = get_object_or_404(Client, pk=pk) if pk else None
    form = ClientForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        messages.success(request, f"Cliente '{obj}' salvo.")
        return redirect(obj)
    return render(request, "clients/form.html", {"form": form, "client": obj})


def client_detail(request, pk):
    client = get_object_or_404(Client, pk=pk)
    sales = client.transactions.select_related("category").order_by("-transaction_date")
    sale_installments = Installment.objects.filter(transaction__client=client, transaction__type=EntryType.SALE)
    open_installments = (
        sale_installments.filter(status=Installment.Status.PENDING).select_related("transaction").order_by("due_date")
    )
    totals = {
        "billed": sales.filter(type=EntryType.SALE).aggregate(v=Sum("total_amount"))["v"] or 0,
        "paid": sale_installments.filter(status=Installment.Status.PAID).aggregate(v=Sum("amount"))["v"] or 0,
        "open": open_installments.aggregate(v=Sum("amount"))["v"] or 0,
    }
    return render(
        request,
        "clients/detail.html",
        {"client": client, "sales": sales, "open_installments": open_installments, "totals": totals,
         "appointments": upcoming_for(client=client), "new_appointment_url": new_url(cliente=client.pk)},
    )


def client_delete(request, pk):
    obj = get_object_or_404(Client, pk=pk)
    if request.method == "POST":
        try:
            obj.delete()
        except ProtectedError:
            messages.error(request, "Não é possível apagar um cliente com vendas registradas.")
            return redirect(obj)
        messages.success(request, "Cliente apagado.")
        return redirect("clients:list")
    return render(
        request, "core/confirm_delete.html", {"object": obj, "kind": "cliente", "cancel_url": obj.get_absolute_url()}
    )
