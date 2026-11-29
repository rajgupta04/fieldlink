"""Forms for daily site progress capture."""

from __future__ import annotations

from datetime import date

from django import forms
from django.conf import settings

from .models import ProgressEntry


class ProgressEntryForm(forms.ModelForm):
    """Mobile-friendly form for submitting a field update."""

    class Meta:
        model = ProgressEntry
        fields = ["project", "report_date", "raw_text", "quantity", "unit", "photo"]
        widgets = {
            "project": forms.Select(
                attrs={
                    "class": "fl-input w-full rounded-xl px-3.5 py-3 text-base",
                }
            ),
            "report_date": forms.DateInput(
                attrs={
                    "type": "date",
                    "class": "fl-input w-full rounded-xl px-3.5 py-3 text-base",
                }
            ),
            "raw_text": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": 'e.g. "Laid 120m 300mm DI pipe near ch 2+400, dewatering ongoing"',
                    "class": "fl-input w-full rounded-xl px-3.5 py-3 text-base",
                }
            ),
            "quantity": forms.NumberInput(
                attrs={
                    "step": "0.01",
                    "placeholder": "Optional (auto-extracted from text)",
                    "class": "fl-input w-full rounded-xl px-3.5 py-3 text-base",
                }
            ),
            "unit": forms.TextInput(
                attrs={
                    "placeholder": "Optional (m / m3 / nos)",
                    "class": "fl-input w-full rounded-xl px-3.5 py-3 text-base",
                }
            ),
            "photo": forms.ClearableFileInput(
                attrs={
                    "accept": "image/*",
                    "class": "w-full text-sm text-emerald-100/80 file:mr-3 file:rounded-full file:border file:border-emerald-200/30 file:bg-emerald-900/60 file:px-4 file:py-2 file:font-medium file:text-emerald-100 hover:file:bg-emerald-800/70",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.initial.get("report_date"):
            self.initial["report_date"] = getattr(
                settings, "DEMO_AS_OF_DATE", date.today().isoformat()
            )
        self.fields["raw_text"].required = False
        self.fields["quantity"].required = False
        self.fields["unit"].required = False
        self.fields["photo"].required = False

    def clean(self):
        cleaned = super().clean()
        raw_text = (cleaned.get("raw_text") or "").strip()
        photo = cleaned.get("photo")
        if not raw_text and not photo:
            raise forms.ValidationError("Provide site update text or upload a DPR photo for OCR.")
        if not raw_text and photo:
            cleaned["raw_text"] = "DPR photo uploaded"
        return cleaned
