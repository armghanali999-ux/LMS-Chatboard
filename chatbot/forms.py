from django import forms


class ChatMessageForm(forms.Form):
    message = forms.CharField(
        max_length=1000,
        strip=True,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 2,
                "placeholder": "Ask about marks, attendance, grades, patterns, or improvement areas…",
                "aria-label": "Chat message",
            }
        ),
    )
