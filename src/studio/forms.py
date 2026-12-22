from pathlib import Path

from django import forms
from django.conf import settings

from .limits import RobotCheck
from .models import ContactMessage, Service, TrialRequest

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".psd", ".heic"}


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_clean = super().clean
        if isinstance(data, (list, tuple)):
            return [single_clean(item, initial) for item in data if item]
        return [single_clean(data, initial)] if data else []


NEWS_LABEL = "Send me occasional news and offers"


class TrialRequestForm(forms.ModelForm):
    news = forms.BooleanField(label=NEWS_LABEL, required=False)

    photos = MultipleFileField(
        required=False,
        label="Upload up to 3 photos",
        help_text="",
    )

    class Meta:
        model = TrialRequest
        fields = ["name", "email", "company", "website", "service", "volume", "photos_link", "notes"]
        labels = {
            "name": "Your name",
            "email": "Work email",
            "company": "Company or studio",
            "website": "Store or website",
            "service": "What do you need?",
            "volume": "How many photos, roughly?",
            "photos_link": "Or share a link",
            "notes": "Anything we should know?",
        }
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "company": forms.TextInput(attrs={"autocomplete": "organization"}),
            "website": forms.TextInput(attrs={"placeholder": "yourstore.com"}),
            "photos_link": forms.URLInput(attrs={"placeholder": "Google Drive, Dropbox or WeTransfer link"}),
            "notes": forms.Textarea(
                attrs={"rows": 4, "placeholder": "Background color, image size, a style guide link, a deadline..."}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service"].queryset = Service.objects.filter(is_active=True)
        self.fields["service"].empty_label = "Not sure yet"
        self.fields["photos"].help_text = (
            f"JPG, PNG, TIFF, WebP or PSD, up to {settings.TRIAL_MAX_FILE_MB} MB each. "
            "Bigger files? Share a link instead."
        )
        self.fields["photos"].widget.attrs.update({"accept": ",".join(sorted(ALLOWED_EXTENSIONS))})
        self.order_fields(["name", "email", "company", "website", "service", "volume", "photos", "photos_link", "notes", "news"])

    def clean_photos(self):
        files = self.cleaned_data.get("photos") or []
        if len(files) > settings.TRIAL_MAX_FILES:
            raise forms.ValidationError(f"Please send at most {settings.TRIAL_MAX_FILES} photos for the free test.")
        limit = settings.TRIAL_MAX_FILE_MB * 1024 * 1024
        for f in files:
            if Path(f.name).suffix.lower() not in ALLOWED_EXTENSIONS:
                raise forms.ValidationError(f"{f.name} isn't an image file we can open.")
            if f.size > limit:
                raise forms.ValidationError(
                    f"{f.name} is over {settings.TRIAL_MAX_FILE_MB} MB. Share it as a link instead."
                )
        return files

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("photos") and not cleaned.get("photos_link") and not self.errors.get("photos"):
            raise forms.ValidationError("Upload your photos or paste a link to them, so we have something to edit.")
        return cleaned


class ContactForm(RobotCheck, forms.ModelForm):
    news = forms.BooleanField(label=NEWS_LABEL, required=False)

    class Meta:
        model = ContactMessage
        fields = ["name", "email", "subject", "message"]
        labels = {"name": "Your name", "email": "Email", "subject": "Subject", "message": "Message"}
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "message": forms.Textarea(attrs={"rows": 6}),
        }
