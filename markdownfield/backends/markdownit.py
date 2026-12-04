from django.utils.module_loading import import_string

from markdown_it import MarkdownIt

from ..util import get_setting

md = MarkdownIt(
    'default',
    {
        'html': get_setting('MARKDOWNFIELD_ALLOW_HTML', True),
        'linkify': get_setting('MARKDOWNFIELD_LINKIFY', False),
        'typographer': get_setting('MARKDOWNFIELD_TYPOGRAPHER', False),
        'breaks': get_setting('MARKDOWNFIELD_BREAKS', False),
    },
)
md.enable('strikethrough')

for _plugin_path in get_setting('MARKDOWNFIELD_PLUGINS', []):
    _plugin = import_string(_plugin_path)
    _plugin(md)


def render(text):
    """Render Markdown to unsanitized HTML with markdown-it-py."""
    return md.render(text)
