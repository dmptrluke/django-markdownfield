from django.conf import settings


def get_setting(name, default=None, *, legacy=None):
    """Read a Django setting, falling back to its legacy name or the default."""
    try:
        return getattr(settings, name)
    except AttributeError:
        return getattr(settings, legacy, default) if legacy is not None else default
