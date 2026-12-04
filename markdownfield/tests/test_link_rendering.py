from copy import deepcopy

from django.template import Context, Template
from django.test import override_settings

import html5lib
import pytest

from markdownfield import rendering
from markdownfield.validators import (
    VALIDATOR_BASIC,
    VALIDATOR_CLASSY,
    VALIDATOR_NO_IMAGES,
    VALIDATOR_NULL,
    VALIDATOR_STANDARD,
    Validator,
)


# attribute text remains inert after link decoration in every sanitizing validator
@pytest.mark.parametrize('backend', ['markdownit', 'pymarkdown'])
@pytest.mark.parametrize('validator', [VALIDATOR_STANDARD, VALIDATOR_CLASSY, VALIDATOR_BASIC, VALIDATOR_NO_IMAGES])
def test_final_html_preserves_attribute_boundary(backend, validator):
    source = '<p><a href="https://outside.test" title="> <b>marker</b>">label</a></p>'
    with override_settings(
        MARKDOWNFIELD_BACKEND=f'markdownfield.backends.{backend}',
        MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True,
        MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=[],
    ):
        result = rendering.render_markdown(source, validator)
    fragment = html5lib.parseFragment(result, namespaceHTMLElements=False)
    anchor = fragment.find('.//a')
    assert anchor.get('title') == '> <b>marker</b>'
    assert anchor.get('target') == '_blank'
    assert anchor.get('class') == 'external'
    assert set(anchor.get('rel').split()) == {'nofollow', 'noopener', 'noreferrer'}
    assert fragment.find('.//b') is None
    assert ''.join(fragment.itertext()).strip() == 'label'


# user attributes must pass the original allowlist before link decoration
@pytest.mark.parametrize('backend', ['markdownit', 'pymarkdown'])
def test_final_policy_filters_user_attributes(backend):
    source = '<a href="https://outside.test" class="user" target="_self" aria-label="user">label</a>'
    original_attrs = deepcopy(VALIDATOR_STANDARD.allowed_attrs)
    with override_settings(
        MARKDOWNFIELD_BACKEND=f'markdownfield.backends.{backend}',
        MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True,
    ):
        result = rendering.render_markdown(source)
    anchor = html5lib.parseFragment(result, namespaceHTMLElements=False).find('.//a')
    assert anchor.get('class') == 'external'
    assert anchor.get('target') == '_blank'
    assert 'aria-label' not in anchor.attrib
    assert VALIDATOR_STANDARD.allowed_attrs == original_attrs


# final HTML keeps the blocked link's children and removes its destination
@pytest.mark.parametrize('backend', ['markdownit', 'pymarkdown'])
def test_domain_policy_applied_to_final_html(backend):
    with override_settings(
        MARKDOWNFIELD_BACKEND=f'markdownfield.backends.{backend}',
        MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=['example.test'],
    ):
        result = rendering.render_markdown('<a href="https://sub.example.test:8443"><b>label</b></a>')
    fragment = html5lib.parseFragment(result, namespaceHTMLElements=False)
    assert fragment.find('.//a') is None
    assert fragment.find('.//b').text == 'label'


# a second sanitization pass runs only when link processing changes HTML
@pytest.mark.parametrize(
    ('source', 'mark_external', 'passes'),
    [
        ('**bold**', True, 1),
        ('[link](https://example.com)', True, 1),
        ('[link](https://outside.test)', False, 1),
        ('[link](https://outside.test)', True, 2),
    ],
)
def test_sanitization_passes(monkeypatch, source, mark_external, passes):
    original = rendering.nh3.clean
    calls = []

    def record_clean(*args, **kwargs):
        calls.append(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(rendering.nh3, 'clean', record_clean)
    with override_settings(MARKDOWNFIELD_MARK_EXTERNAL_LINKS=mark_external, MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=[]):
        rendering.render_markdown(source)
    assert len(calls) == passes


# the trusted rendering policy leaves HTML and links untouched
def test_unsanitized_policy_remains_unchanged():
    source = '<a href="https://example.test" class="custom">label</a>'
    with override_settings(MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=['example.test']):
        assert source in rendering.render_markdown(source, VALIDATOR_NULL)


# saved fields and the template filter use the same sanitizer as direct rendering
def test_stored_and_template_output(post):
    source = '<a href="https://outside.test" title="> <b>marker</b>">label</a>'
    with override_settings(MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True):
        post.body = source
        post.save()
        post.refresh_from_db()
        template = Template('{% load markdownfield %}{{ source|render_markdown }}')
        rendered = template.render(Context({'source': source}))
    for result in (post.body_rendered, rendered):
        fragment = html5lib.parseFragment(result, namespaceHTMLElements=False)
        assert fragment.find('.//b') is None
        assert fragment.find('.//a').get('title') == '> <b>marker</b>'


# decoration preserves validator-permitted classes and generic attributes
def test_classy_external_class_preserved():
    source = '<a href="https://outside.test" class="button" data-tooltip="tip">label</a>'
    with override_settings(MARKDOWNFIELD_MARK_EXTERNAL_LINKS=True):
        result = rendering.render_markdown(source, VALIDATOR_CLASSY)
    anchor = html5lib.parseFragment(result, namespaceHTMLElements=False).find('.//a')
    assert anchor.get('class').split() == ['button', 'external']
    assert anchor.get('data-tooltip') == 'tip'


# the standard server preview applies the same block policy as stored renders
@pytest.mark.django_db
def test_server_preview_link_policy(staff_client):
    with override_settings(MARKDOWNFIELD_BLOCKED_LINK_DOMAINS=['example.test']):
        response = staff_client.post(
            '/markdownfield/preview/', {'text': '[**label**](https://sub.example.test)', 'validator': 'standard'}
        )
    assert response.status_code == 200
    fragment = html5lib.parseFragment(response.json()['html'], namespaceHTMLElements=False)
    assert fragment.find('.//a') is None
    assert fragment.find('.//strong').text == 'label'


# custom validators keep the SVG link attribute namespace through the second sanitization pass
def test_custom_svg_links():
    validator = Validator(
        allowed_tags={'svg', 'a', 'text'},
        allowed_attrs={'a': frozenset({'xlink:href', 'href', 'target'})},
        name='svg_links',
    )
    source = (
        '<svg><a xlink:href="https://blocked.test/"><text>blocked</text></a>'
        '<a xlink:href="https://outside.test/" target="_self"><text>outside</text></a></svg>'
    )
    with override_settings(MARKDOWNFIELD_BLOCKED_LINK_DOMAINS='blocked.test'):
        result = rendering.render_markdown(source, validator)
    fragment = html5lib.parseFragment(result)
    svg = fragment.find('{http://www.w3.org/2000/svg}svg')
    (anchor,) = svg.findall('{http://www.w3.org/2000/svg}a')
    assert svg.find('{http://www.w3.org/2000/svg}text').text == 'blocked'
    assert anchor.get('{http://www.w3.org/1999/xlink}href') == 'https://outside.test/'
    assert anchor.get('href') is None
    assert anchor.get('target') == '_self'
    assert anchor.get('class') == 'external'
