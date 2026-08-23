from pathlib import Path

from django import forms


class CSVUploadForm(forms.Form):
    dataset = forms.FileField(
        help_text="UTF-8 CSV, maximum 2 MB.",
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".csv,text/csv"}),
    )

    def clean_dataset(self):
        uploaded = self.cleaned_data["dataset"]
        if Path(uploaded.name).suffix.lower() != ".csv":
            raise forms.ValidationError("Unsupported file type. Upload a .csv file.")
        if uploaded.size == 0:
            raise forms.ValidationError("The uploaded CSV file is empty.")
        if uploaded.size > 2 * 1024 * 1024:
            raise forms.ValidationError("The CSV file must not exceed 2 MB.")
        return uploaded
