from django import template
from django.utils.safestring import mark_safe

from ..rendering import render_markdown
from ..validators import VALIDATORS

register = template.Library()


@register.filter(name='render_markdown')
def render_markdown_filter(value, validator_name='standard'):
    """Render Markdown with a named validator and mark the result safe for templates."""
    validator = VALIDATORS.get(validator_name)
    if validator is None:
        raise ValueError(f'Unknown markdown validator: {validator_name!r}')
    return mark_safe(render_markdown(value, validator))
