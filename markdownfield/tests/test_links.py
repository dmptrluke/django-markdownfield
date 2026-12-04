from html import escape

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

import html5lib
import pytest

from markdownfield.links import process_links


def _fragment(html):
    return html5lib.parseFragment(html, namespaceHTMLElements=False)


def _link(href, content='label'):
    return f'<a href="{escape(href, quote=True)}">{content}</a>'


# blocking uses the destination's canonical hostname and includes its subdomains
@pytest.mark.parametrize(
    'href',
    [
        'https://example.test/',
        'https://EXAMPLE.TEST/',
        'https://example.test:443/',
        'http://example.test:8080/',
        'https://example.test./',
        'https://www.example.test/',
        'https://a.b.example.test/',
        '//example.test/path',
        'https://user@example.test/',
        'https://%65xample.test/',
        'https://example\u3002test/',
        'https://example.test\\path',
        'https://exa\tmple.test/',
    ],
)
def test_blocked_domain_and_subdomains(href):
    with override_settings(MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=['example.test']):
        result = _fragment(process_links(_link(href, '<strong>label</strong>')))
    assert result.find('.//a') is None
    assert result.find('.//strong').text == 'label'


# unrelated hostnames and same-document references remain links
@pytest.mark.parametrize('href', ['https://notexample.test/', 'https://example.test.other.test/', '/page', '#heading'])
def test_unrelated_destinations_allowed(href):
    with override_settings(MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=['example.test']):
        result = _fragment(process_links(_link(href)))
    assert result.find('.//a').get('href') == href


# Unicode and ASCII domain spellings resolve to the same blocked hostname
@pytest.mark.parametrize('href', ['https://b\u00fccher.test/', 'https://xn--bcher-kva.test/'])
def test_international_domain(href):
    with override_settings(MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=['B\u00dcCHER.test']):
        assert _fragment(process_links(_link(href))).find('.//a') is None


# origin matching includes scheme and port, with either scheme allowed for scheme-relative links
@pytest.mark.parametrize(
    ('href', 'external'),
    [
        ('https://example.test/', False),
        ('https://EXAMPLE.test:443/path', False),
        ('http://example.test/', True),
        ('https://example.test:8443/', True),
        ('https://example.test./', True),
        ('https://www.example.test/', True),
        ('//example.test/path', False),
        ('//other.test/path', True),
        ('https://cdn.example.test:444/', False),
        ('/page', False),
        ('../page', False),
        ('?q=1', False),
        ('#heading', False),
        ('mailto:user@example.test', False),
    ],
)
def test_origin_classification(href, external):
    with override_settings(
        MARKDOWNFIELD_INTERNAL_URL=['https://example.test', 'https://cdn.example.test:444/'],
        MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True,
        MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=[],
    ):
        anchor = _fragment(process_links(_link(href))).find('.//a')
    assert anchor.get('href') == href
    assert (anchor.get('target') == '_blank') is external
    assert ('external' in anchor.get('class', '').split()) is external


# invalid or ambiguous web references have no navigable destination
@pytest.mark.parametrize('href', ['https://[invalid]/', 'https://example.test:99999/', 'https:example.test'])
def test_ambiguous_or_invalid_web_destination_unwrapped(href):
    with override_settings(MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True):
        result = _fragment(process_links(_link(href)))
    assert result.find('.//a') is None
    assert result.text == 'label'


# domain blocking takes precedence over the internal origin and preserves the surrounding nodes
def test_blocked_precedence_and_unwrap_preserves_surrounding_content():
    with override_settings(
        MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=['example.test'],
        MARKDOWNFIELD_INTERNAL_URL='https://example.test',
    ):
        result = _fragment(process_links('<p>before <a href="https://example.test">a<b>b</b>c</a> after</p>'))
    assert result.find('.//a') is None
    assert ''.join(result.itertext()) == 'before abc after'
    assert result.find('.//b').text == 'b'


# decorating an anchor leaves its attribute text inside the attribute
def test_attribute_text_stays_inert():
    source = '<a href="https://outside.test" title="> <b>marker</b>">label</a>'
    with override_settings(MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True):
        result = _fragment(process_links(source))
    anchor = result.find('.//a')
    assert anchor.get('title') == '> <b>marker</b>'
    assert anchor.get('target') == '_blank'
    assert result.find('.//b') is None
    assert ''.join(result.itertext()) == 'label'


# existing external decoration leaves the original HTML byte for byte
def test_existing_classes_and_explicit_target_preserved():
    source = "<a href='https://outside.test' class='button external' target='_self'>label</a>"
    with override_settings(MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True):
        assert process_links(source) == source


# disabled link processing leaves the original HTML untouched
def test_disabled_processing_returns_original():
    source = '<a href="https://outside.test">label</a>'
    with override_settings(MARKDOWNFIELD_MARK_EXTERNAL_LINKS=False, MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=[]):
        assert process_links(source) == source


# legacy settings apply when their replacements are absent
def test_legacy_settings():
    with override_settings(
        MARKDOWN_LINK_BLACKLIST=['blocked.test'],
        MARKDOWN_MARK_EXTERNAL_LINKS=True,
        SITE_URL='https://example.test',
    ):
        del settings.MARKDOWNFIELD_INTERNAL_URL
        result = _fragment(
            process_links(
                '<a href="https://blocked.test">blocked</a> '
                '<a href="https://example.test">internal</a> '
                '<a href="https://outside.test">external</a>'
            )
        )
    anchors = result.findall('.//a')
    assert [anchor.text for anchor in anchors] == ['internal', 'external']
    assert anchors[0].get('target') is None
    assert anchors[1].get('target') == '_blank'


# non-ASCII whitespace inside a class token is preserved
def test_class_tokens_preserved():
    source = '<a href="https://outside.test" class="one\u00a0external">label</a>'
    with override_settings(MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True):
        anchor = _fragment(process_links(source)).find('.//a')
    assert anchor.get('class') == 'one\u00a0external external'


# equivalent IP representations match the same blocked destination
@pytest.mark.parametrize(
    ('domain', 'href'),
    [
        ('192.0.2.1', 'https://0xc0000201/'),
        ('[2001:db8::1]', 'https://[2001:0db8:0:0:0:0:0:1]/'),
    ],
)
def test_ip_destination_normalization(domain, href):
    with override_settings(MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=[domain]):
        assert _fragment(process_links(_link(href))).find('.//a') is None


# explicitly empty and false settings override their legacy counterparts
def test_explicit_settings_override_legacy():
    source = _link('https://example.test/')
    with override_settings(
        MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=[],
        MARKDOWN_LINK_BLACKLIST=['example.test'],
        MARKDOWNFIELD_MARK_EXTERNAL_LINKS=False,
        MARKDOWN_MARK_EXTERNAL_LINKS=True,
    ):
        assert process_links(source) == source

    with override_settings(MARKDOWNFIELD_INTERNAL_URL='', SITE_URL='https://example.test'):
        assert _fragment(process_links(source)).find('.//a').get('target') == '_blank'


# malformed active settings report a configuration error
@pytest.mark.parametrize(
    ('option', 'value', 'message'),
    [
        ('MARKDOWNFIELD_BLOCKED_LINK_DOMAINS', ['https://example.test'], 'Invalid blocked link domain'),
        ('MARKDOWNFIELD_INTERNAL_URL', 'example.test', 'Invalid internal URL'),
    ],
)
def test_invalid_link_settings(option, value, message):
    with override_settings(**{option: value}), pytest.raises(ImproperlyConfigured, match=message):
        process_links(_link('https://example.test/'))


# the synthetic bases do not make an explicitly addressed host relative
@pytest.mark.parametrize('host', ['markdownfield-http.invalid', 'markdownfield-https.invalid'])
def test_explicit_host_matching_synthetic_base_is_blocked(host):
    with override_settings(MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=[host]):
        assert _fragment(process_links(_link(f'//{host}/'))).find('.//a') is None


class TestExternalLinkMarking:
    # external links get target=_blank and class=external
    @override_settings(MARKDOWNFIELD_INTERNAL_URL='https://example.com', MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True)
    def test_external_link_marked(self):
        html = '<a href="https://other.com">link</a>'
        result = process_links(html)
        assert 'target="_blank"' in result
        assert 'class="external"' in result

    # links matching MARKDOWNFIELD_INTERNAL_URL are left alone
    @override_settings(MARKDOWNFIELD_INTERNAL_URL='https://example.com', MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True)
    def test_internal_link_not_marked(self):
        html = '<a href="https://example.com/page">link</a>'
        result = process_links(html)
        assert 'target="_blank"' not in result
        assert 'external' not in result

    # fragment-only links (#anchor) are not marked as external
    @override_settings(MARKDOWNFIELD_INTERNAL_URL='https://example.com', MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True)
    def test_fragment_link_not_marked(self):
        html = '<a href="#section">link</a>'
        result = process_links(html)
        assert 'external' not in result

    # relative paths are not marked as external
    @override_settings(MARKDOWNFIELD_INTERNAL_URL='https://example.com', MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True)
    def test_relative_link_not_marked(self):
        html = '<a href="/page">link</a>'
        result = process_links(html)
        assert 'external' not in result

    # web links are external when no internal origin is configured
    @override_settings(MARKDOWNFIELD_INTERNAL_URL=None, MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True)
    def test_no_site_url_all_external(self):
        html = '<a href="https://example.com">link</a>'
        result = process_links(html)
        assert 'class="external"' in result

    # external link with existing class gets "external" appended
    @override_settings(MARKDOWNFIELD_INTERNAL_URL='https://example.com', MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True)
    def test_existing_class_appended(self):
        html = '<a href="https://other.com" class="button">link</a>'
        result = process_links(html)
        assert 'class="button external"' in result

    # MARKDOWNFIELD_MARK_EXTERNAL_LINKS=False disables marking
    @override_settings(MARKDOWNFIELD_MARK_EXTERNAL_LINKS=False, MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=[])
    def test_external_marking_disabled(self):
        html = '<a href="https://other.com">link</a>'
        result = process_links(html)
        assert 'external' not in result


class TestBlockedDomains:
    # blocked domain links are stripped, text preserved
    @override_settings(MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=['evil.com'], MARKDOWNFIELD_MARK_EXTERNAL_LINKS=False)
    def test_blocked_domain_stripped(self):
        html = '<a href="https://evil.com/page">visible text</a>'
        result = process_links(html)
        assert '<a ' not in result
        assert 'visible text' in result

    # non-blocked links are kept
    @override_settings(MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=['evil.com'], MARKDOWNFIELD_MARK_EXTERNAL_LINKS=False)
    def test_non_blocked_link_kept(self):
        html = '<a href="https://good.com">link</a>'
        result = process_links(html)
        assert '<a ' in result
