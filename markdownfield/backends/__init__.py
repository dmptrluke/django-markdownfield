import importlib

from django.test.signals import setting_changed

from ..util import get_setting

_backend = None

DEFAULT_BACKEND = 'markdownfield.backends.markdownit'


def get_backend():
    """Return the configured Markdown renderer, cached per process."""
    global _backend
    if _backend is None:
        _backend = _resolve_backend()
    return _backend


def _resolve_backend():
    path = get_setting('MARKDOWNFIELD_BACKEND', DEFAULT_BACKEND)
    module = importlib.import_module(path)
    importlib.reload(module)
    render = getattr(module, 'render', None)
    if not callable(render):
        raise TypeError(f'MARKDOWNFIELD_BACKEND module {path!r} must define a callable render()')
    return render


def _clear_backend_cache(setting, **kwargs):
    global _backend
    _backend = None


setting_changed.connect(_clear_backend_cache)
