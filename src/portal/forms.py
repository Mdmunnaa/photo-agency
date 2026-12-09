from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password

from studio.models import Service, TrialRequest

from .models import Project

User = get_user_model()


class LoginForm(AuthenticationForm):
    username = forms.CharField(label="Email", max_length=254, widget=forms.TextInput(attrs={"autocomplete": "email", "autofocus": True}))

    def clean(self):
        # Clients log in with their email; staff may also use their username.
        value = (self.cleaned_data.get("username") or "").strip()
        if "@" in value:
            value = value.lower()
            if not User.objects.filter(username=value).exists():
                match = User.objects.filter(email__iexact=value).first()
                if match:
                    value = match.get_username()
        self.cleaned_data["username"] = value
        return super().clean()


class SignupForm(forms.Form):
    name = forms.CharField(label="Your name", max_length=120, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    email = forms.EmailField(label="Work email", widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    company = forms.CharField(label="Company or studio", max_length=120, required=False, widget=forms.TextInput(attrs={"autocomplete": "organization"}))
    password = forms.CharField(
        label="Password", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="At least 8 characters.",
    )
    news = forms.BooleanField(label="Send me occasional news and offers", required=False)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(username=email).exists() or User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("There's already an account with this email. Try logging in instead.")
        return email

    def clean(self):
        data = super().clean()
        if data.get("password") and data.get("email"):
            probe = User(username=data["email"], email=data["email"], first_name=data.get("name", ""))
            try:
                validate_password(data["password"], probe)
            except forms.ValidationError as exc:
                self.add_error("password", exc)
        return data


class ProjectForm(forms.ModelForm):
    message = forms.CharField(
        label="What do you need?",
        widget=forms.Textarea(attrs={"rows": 5, "placeholder": "How many photos, what to do with them, background color, size, deadline..."}),
    )

    class Meta:
        model = Project
        fields = ["title", "service"]
        labels = {"title": "Project name", "service": "Type of work"}
        widgets = {"title": forms.TextInput(attrs={"placeholder": "Spring catalog, 120 shoes"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service"].queryset = Service.objects.filter(is_active=True)
        self.fields["service"].empty_label = "Not sure yet"
        self.fields["service"].required = False


class FreeTestForm(forms.Form):
    service = forms.ModelChoiceField(
        label="Type of work", queryset=Service.objects.none(), required=False, empty_label="Not sure yet"
    )
    volume = forms.ChoiceField(label="How many photos do you usually need?", choices=TrialRequest.VOLUMES)
    website = forms.CharField(label="Your website or shop", max_length=200, required=False,
                              widget=forms.TextInput(attrs={"placeholder": "yourshop.com"}))
    notes = forms.CharField(
        label="What should we do with the photo?",
        widget=forms.Textarea(attrs={"rows": 5, "placeholder": "Background color, shadow, size, anything from your style guide..."}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service"].queryset = Service.objects.filter(is_active=True)


class QuoteForm(forms.Form):
    photos = forms.IntegerField(label="Photos", min_value=1, max_value=100000)
    price = forms.DecimalField(label="Price per photo (USD)", min_value=0, max_digits=8, decimal_places=2)
    extras = forms.DecimalField(label="Extras (USD)", min_value=0, max_digits=9, decimal_places=2, required=False)
    extras_note = forms.CharField(label="What the extras are for", max_length=120, required=False)
    delivery_date = forms.DateField(label="Delivery by", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    note = forms.CharField(label="Note for the client", required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def cents(self, field):
        from decimal import Decimal

        value = self.cleaned_data.get(field) or Decimal(0)
        return int((Decimal(value) * 100).to_integral_value())
