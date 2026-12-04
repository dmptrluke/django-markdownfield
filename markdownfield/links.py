import re
from xml.dom import Node

from django.core.exceptions import ImproperlyConfigured

import html5lib
from ada_url import URL
from html5lib.constants import namespaces, prefixes
from html5lib.serializer import HTMLSerializer

from .util import get_setting

_HTML_NS = namespaces['html']
_SVG_NS = namespaces['svg']
_XLINK_NS = namespaces['xlink']
_ANCHOR_START = re.compile(r'<a[\t\n\f\r />]', re.IGNORECASE | re.ASCII)
_WEB_PROTOCOLS = {'http:', 'https:'}
_HTTP_BASE = 'http://markdownfield-http.invalid'
_HTTPS_BASE = 'https://markdownfield-https.invalid'


def process_links(html: str) -> str:
    """Unwrap blocked links and mark external links."""
    blocked = get_setting('MARKDOWNFIELD_BLOCKED_LINK_DOMAINS', [], legacy='MARKDOWN_LINK_BLACKLIST')
    mark_external = get_setting('MARKDOWNFIELD_MARK_EXTERNAL_LINKS', True, legacy='MARKDOWN_MARK_EXTERNAL_LINKS')
    if not (blocked or mark_external) or not _ANCHOR_START.search(html):
        return html

    internal = get_setting('MARKDOWNFIELD_INTERNAL_URL', legacy='SITE_URL')
    blocked_domains = {_blocked_hostname(value) for value in _values(blocked)}
    internal_origins = {_internal_origin(value) for value in _values(internal)} if mark_external else set()
    fragment = html5lib.parseFragment(html, treebuilder='dom')
    changed = False
    for anchor in _anchors(fragment):
        href = _href(anchor)
        if href is None:
            continue
        destination = _classify_url(href, blocked_domains, internal_origins)
        if destination == 'blocked':
            _unwrap(anchor)
            changed = True
        elif destination == 'external' and mark_external:
            changed = _decorate(anchor) or changed

    # if no changes, return the HTML un-altered without generating new html
    # this allows the caller to skip the second sanitiser change
    if not changed:
        return html

    serializer = HTMLSerializer(
        quote_attr_values='always',
        omit_optional_tags=False,
        escape_lt_in_attrs=True,
        minimize_boolean_attributes=False,
    )
    return serializer.render(_serialization_tokens(fragment))


def _values(value):
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return value


def _blocked_hostname(value):
    try:
        domain = value.strip()
        if not domain or any(char in domain for char in '/?#@\\'):
            raise ValueError('Expected a hostname')
        hostname = URL(f'https://{domain}').hostname.rstrip('.')
        if not hostname:
            raise ValueError('Expected a hostname')
        return hostname
    except (AttributeError, ValueError) as exc:
        raise ImproperlyConfigured(f'Invalid blocked link domain: {value!r}') from exc


def _internal_origin(value):
    try:
        url = URL(value)
        if url.protocol not in _WEB_PROTOCOLS:
            raise ValueError('Expected an HTTP(S) URL')
        return url.origin
    except (AttributeError, ValueError) as exc:
        raise ImproperlyConfigured(f'Invalid internal URL: {value!r}') from exc


def _anchors(fragment):
    nodes = list(reversed(fragment.childNodes))
    while nodes:
        node = nodes.pop()
        nodes.extend(reversed(node.childNodes))
        if node.nodeType == Node.ELEMENT_NODE and node.namespaceURI in {_HTML_NS, _SVG_NS} and node.localName == 'a':
            yield node


def _href(anchor):
    if anchor.hasAttribute('href'):
        return anchor.getAttribute('href')
    if anchor.namespaceURI == _SVG_NS and anchor.hasAttributeNS(_XLINK_NS, 'href'):
        return anchor.getAttributeNS(_XLINK_NS, 'href')
    return None


def _classify_url(href, blocked_domains, internal_origins):
    """Return whether to block, mark external, or leave a destination unchanged."""
    try:
        http = URL(href, _HTTP_BASE)
        https = URL(href, _HTTPS_BASE)
    except ValueError:
        return 'blocked'

    if http.protocol not in _WEB_PROTOCOLS and https.protocol not in _WEB_PROTOCOLS:
        return 'unchanged'

    # Resolve against distinct bases to distinguish relative references from
    # network destinations, including browser-specific URL normalization.
    if http.origin == _HTTP_BASE and https.origin == _HTTPS_BASE:
        return 'unchanged'

    if http.hostname != https.hostname:
        return 'blocked'

    hostname = http.hostname.rstrip('.')
    if any(hostname == domain or hostname.endswith('.' + domain) for domain in blocked_domains):
        return 'blocked'

    if http.origin in internal_origins or https.origin in internal_origins:
        return 'unchanged'

    return 'external'


def _unwrap(anchor):
    """Take an anchor, and return it unwrappd."""
    parent = anchor.parentNode
    for child in list(anchor.childNodes):
        parent.insertBefore(child, anchor)
    parent.removeChild(anchor)


def _decorate(anchor):
    """Add missing external link attributes and report whether the anchor changed."""
    changed = not anchor.hasAttribute('target')
    if changed:
        anchor.setAttribute('target', '_blank')
    classes = anchor.getAttribute('class')
    if 'external' not in re.split(r'[\t\n\f\r ]+', classes):
        anchor.setAttribute('class', f'{classes} external' if classes else 'external')
        changed = True
    return changed


def _serialization_tokens(fragment):
    for token in html5lib.getTreeWalker('dom')(fragment):
        if token['type'] in {'StartTag', 'EmptyTag'}:
            # The serializer writes attribute local names, so retain prefixes explicitly.
            token['data'] = {
                (namespace, f'{prefixes[namespace]}:{name}' if namespace and name != 'xmlns' else name): value
                for (namespace, name), value in token['data'].items()
            }
        yield token
