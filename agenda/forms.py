from django import forms

from .models import Appointment

DT_WIDGET = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


class AppointmentForm(forms.ModelForm):
    class Meta:
        model = Appointment
        fields = ["title", "kind", "start", "end", "all_day", "location", "client", "transaction", "description"]
        widgets = {
            "start": DT_WIDGET,
            "end": DT_WIDGET,
            "description": forms.Textarea(attrs={"rows": 3}),
            "location": forms.TextInput(attrs={"placeholder": "Endereço ou link da reunião"}),
        }
        help_texts = {"all_day": "Ignora os horários; ocupa os dias inteiros de início a fim."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("start", "end"):
            self.fields[name].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"]
        self.fields["transaction"].queryset = self.fields["transaction"].queryset.order_by("-transaction_date")
        self.fields["transaction"].label = "Venda (opcional)"
        self.fields["client"].label = "Cliente (opcional)"

    def clean(self):
        data = super().clean()
        start, end = data.get("start"), data.get("end")
        if data.get("all_day") and start and end:
            data["start"], data["end"] = Appointment.all_day_bounds(start.date(), end.date())
        if data.get("start") and data.get("end") and data["end"] < data["start"]:
            self.add_error("end", "O fim deve ser depois do início.")
        transaction = data.get("transaction")
        if transaction and transaction.client_id and not data.get("client"):
            data["client"] = transaction.client  # a sale's client is the natural default
        return data
