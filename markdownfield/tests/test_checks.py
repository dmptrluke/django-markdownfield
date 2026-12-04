from django.db import models
from django.test import override_settings
from django.test.utils import isolate_apps

import pytest

from markdownfield.apps import check_preview_urls, check_rendered_fields
from markdownfield.models import MarkdownField, RenderedMarkdownField

pytestmark = pytest.mark.django_db


class TestRenderedFieldCheck:
    # warns when rendered_field references a nonexistent field
    def test_missing_rendered_field_warns(self):
        from .models import SamplePost

        original = SamplePost._meta.get_field('body').rendered_field
        try:
            SamplePost._meta.get_field('body').rendered_field = 'nonexistent'
            errors = check_rendered_fields(app_configs=None)
            warning_ids = [e.id for e in errors]
            assert 'markdownfield.W001' in warning_ids
        finally:
            SamplePost._meta.get_field('body').rendered_field = original

    # correctly ordered rendered field pairs pass the system check
    def test_valid_rendered_field_passes(self):
        assert check_rendered_fields(app_configs=None) == []

    # the system check rejects declarations that can save old HTML with new Markdown
    def test_rendered_field_before_source_is_an_error(self):
        with isolate_apps('markdownfield.tests') as isolated_apps:

            class ReversedPost(models.Model):
                body_rendered = RenderedMarkdownField()
                body = MarkdownField(rendered_field='body_rendered')

                class Meta:
                    app_label = 'tests'

                def __str__(self):
                    return str(self.pk)

            (error,) = check_rendered_fields(app_configs=isolated_apps.get_app_configs())

        assert error.id == 'markdownfield.E001'
        assert error.obj is ReversedPost._meta.get_field('body')
        assert error.hint == "Move 'body_rendered' below 'body' in the model definition."


class TestPreviewUrlCheck:
    # warns when markdownfield:preview URL is not registered
    @override_settings(ROOT_URLCONF='markdownfield.tests.empty_urls')
    def test_missing_preview_url_warns(self):
        errors = check_preview_urls(app_configs=None)
        warning_ids = [e.id for e in errors]
        assert 'markdownfield.W002' in warning_ids

    # no warning when preview URL is registered
    def test_preview_url_present_no_warning(self):
        errors = check_preview_urls(app_configs=None)
        assert len(errors) == 0
