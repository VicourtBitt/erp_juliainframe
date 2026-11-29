from django import forms

from .models import Client, only_digits, validate_cpf_cnpj


class ClientForm(forms.ModelForm):
    class Meta:
        model = Client
        fields = [
            "name", "document", "email", "phone", "postal_code", "address", "address_number", "complement",
            "city", "notes",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Accept the formatted value (up to 18 chars); it's stored as digits.
        self.fields["document"].max_length = 18
        self.fields["document"].widget.attrs["maxlength"] = 18
        self.fields["document"].validators = []
        if self.instance.pk:
            self.initial["document"] = self.instance.document_display

    def clean_document(self):
        digits = only_digits(self.cleaned_data["document"])
        validate_cpf_cnpj(digits)
        if Client.objects.exclude(pk=self.instance.pk).filter(document=digits).exists():
            raise forms.ValidationError("Já existe um cliente com este CPF/CNPJ.")
        return digits
