from markdown import markdown

from ..util import get_setting

_extensions = get_setting('MARKDOWN_EXTENSIONS', ['fenced_code'])
_extension_configs = get_setting('MARKDOWN_EXTENSION_CONFIGS', {})


def render(text):
    """Render Markdown to unsanitized HTML with Python-Markdown."""
    return markdown(text=text, extensions=_extensions, extension_configs=_extension_configs)
