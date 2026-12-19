import csv
import io

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from portal.models import PaymentSettings, Project

from .models import Campaign, Contact


class CampaignForm(forms.ModelForm):
    class Meta:
        model = Campaign
        fields = ["subject", "preview_text", "body", "button_text", "button_url", "audience"]
        widgets = {"body": forms.Textarea(attrs={"rows": 14})}


class ContactForm(forms.ModelForm):
    class Meta:
        model = Contact
        fields = ["email", "name", "company", "subscribed"]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Contact.objects.filter(email=email).exists():
            raise ValidationError("This email is already in your contacts.")
        return email


class ImportForm(forms.Form):
    data = forms.CharField(
        label="Paste from a spreadsheet",
        required=False,
        widget=forms.Textarea(attrs={"rows": 8, "placeholder": "email, name, company\nanna@studio.com, Anna Berg, Berg Studio"}),
        help_text="One person per line: email, then name and company if you have them.",
    )
    file = forms.FileField(label="Or upload a CSV file", required=False)
    agreed = forms.BooleanField(
        label="These people agreed to hear from us, or are business contacts we're allowed to email",
        required=True,
    )

    def rows(self):
        text = self.cleaned_data.get("data") or ""
        upload = self.cleaned_data.get("file")
        if upload:
            text += "\n" + upload.read().decode("utf-8-sig", "replace")
        found = []
        for row in csv.reader(io.StringIO(text)):
            cells = [c.strip() for c in row]
            if not cells or not cells[0]:
                continue
            email = cells[0].lower()
            try:
                validate_email(email)
            except ValidationError:
                continue
            found.append((email, cells[1] if len(cells) > 1 else "", cells[2] if len(cells) > 2 else ""))
        return found

    def clean(self):
        data = super().clean()
        if not data.get("data") and not data.get("file"):
            raise ValidationError("Paste some rows or choose a CSV file.")
        return data


class StatusForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ["status"]


class DeadlineForm(forms.ModelForm):
    """The delivery deadline, in studio time (Dhaka)."""

    class Meta:
        model = Project
        fields = ["deadline"]
        widgets = {"deadline": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["deadline"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"]


class PaymentSettingsForm(forms.ModelForm):
    class Meta:
        model = PaymentSettings
        fields = ["card_link", "bank_details", "instructions", "default_advance", "invoice_details"]
        widgets = {
            "card_link": forms.URLInput(attrs={"placeholder": "https://..."}),
            "bank_details": forms.Textarea(attrs={"rows": 7, "placeholder": "Account name: Edumi\nAccount number: ...\nBank: ...\nBranch address: ...\nSWIFT code: ..."}),
            "instructions": forms.Textarea(attrs={"rows": 3}),
            "invoice_details": forms.Textarea(attrs={"rows": 4, "placeholder": "Edumi\nMeghna, Bahadurpur, Pangsha, Rajbari 7721, Bangladesh\nTrade license: ..."}),
        }

    def clean_card_link(self):
        link = self.cleaned_data.get("card_link") or ""
        if link and not link.startswith("https://"):
            raise forms.ValidationError("The link should start with https://")
        return link
