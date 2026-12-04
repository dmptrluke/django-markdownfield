import nh3

from .backends import get_backend
from .links import process_links
from .validators import VALIDATOR_STANDARD

_CLEAN_CONTENT_TAGS = {'script', 'style', 'iframe'}


def render_markdown(text, validator=VALIDATOR_STANDARD):
    """Render Markdown using the configured backend and the selected HTML policy

    For sanitizing validators:
    markdown -> backend -> nh3 -> link processing -> (if changed) nh3

    If link processing changes the HTML, nh3 is run a second time (with added
    link attributes allowed)

    For non sanitizing validators:
    markdown -> backend -> output

    """
    if not text:
        return ''

    dirty = get_backend()(text)
    if not validator.sanitize:
        return dirty

    attributes = validator.allowed_attrs
    clean = _sanitize(dirty, validator, attributes=attributes)
    processed = process_links(clean)
    if processed == clean:
        return clean

    # add generated link attributes to the allowlist and re-run sanitiser
    final_attributes = {**attributes, 'a': attributes.get('a', set()) | {'target', 'class'}}
    return _sanitize(processed, validator, attributes=final_attributes)


def _sanitize(html, validator, *, attributes):
    """Sanitize HTML with the validator and the supplied attribute allowlist."""
    return nh3.clean(
        html,
        tags=validator.allowed_tags,
        attributes=attributes,
        clean_content_tags=_CLEAN_CONTENT_TAGS - validator.allowed_tags,
        link_rel='nofollow noopener noreferrer',
        filter_style_properties=validator.filter_style_properties,
        generic_attribute_prefixes=validator.generic_attribute_prefixes,
        url_schemes=validator.url_schemes,
    )
