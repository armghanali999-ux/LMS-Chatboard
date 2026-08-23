import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe


register = template.Library()


@register.filter
def safe_markdown(value):
    """Render a deliberately small Markdown subset after escaping all HTML."""
    text = escape(value or "")
    text = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*\n]+)\*\*", r"<strong>\1</strong>", text)
    return mark_safe(text.replace("\n", "<br>"))
