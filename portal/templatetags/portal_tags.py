import json

from django import template

register = template.Library()


@register.filter
def as_json(value):
    """JSON for a data attribute. Django still escapes it, so it is safe inside HTML."""
    return json.dumps(value, ensure_ascii=False)
