from functools import wraps

from django.db.models import TextField
from django.utils.safestring import mark_safe

from .forms import MarkdownFormField
from .rendering import render_markdown
from .validators import VALIDATOR_STANDARD, Validator
from .widgets import MDEAdminWidget, MDEWidget


class MarkdownField(TextField):
    """Django text field for Markdown source with an optional companion column for rendered HTML."""

    def __init__(
        self,
        *args,
        rendered_field: str | None = None,
        validator: Validator = VALIDATOR_STANDARD,
        use_editor: bool = True,
        use_admin_editor: bool = True,
        **kwargs,
    ):
        self.rendered_field = rendered_field
        self.use_editor = use_editor
        self.use_admin_editor = use_admin_editor
        self.validator = validator
        super().__init__(*args, **kwargs)

    def contribute_to_class(self, cls, name, **kwargs):
        super().contribute_to_class(cls, name, **kwargs)
        if self.rendered_field:
            # Django's default save(update_fields=['body']) leaves body_rendered stale.
            # Wrap save_base here so models with paired fields write both columns together.
            cls.save_base = _save_with_rendered_fields(cls.save_base)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        if self.rendered_field is not None:
            kwargs['rendered_field'] = self.rendered_field
        if self.use_editor is not True:
            kwargs['use_editor'] = self.use_editor
        if self.use_admin_editor is not True:
            kwargs['use_admin_editor'] = self.use_admin_editor
        return name, path, args, kwargs

    def formfield(self, **kwargs):
        defaults = {}
        if self.use_editor:
            defaults = {
                'form_class': MarkdownFormField,
                'widget': MDEWidget(validator_name=self.validator.name),
            }

        # The default admin widget identifies admin forms without a separate form field type.
        from django.contrib.admin.widgets import AdminTextareaWidget

        widget_kwarg = kwargs.get('widget')
        is_admin = isinstance(widget_kwarg, type) and issubclass(widget_kwarg, AdminTextareaWidget)

        defaults.update(kwargs)

        if is_admin and self.use_admin_editor:
            defaults['widget'] = MDEAdminWidget(validator_name=self.validator.name)

        return super().formfield(**defaults)

    def pre_save(self, model_instance, add):
        value = super().pre_save(model_instance, add)

        if not self.rendered_field:
            return value

        setattr(model_instance, self.rendered_field, render_markdown(value, self.validator))
        return value


class RenderedMarkdownField(TextField):
    """
    RenderedMarkdownField is pretty much just a plain textfield that doesn't show up in the admin panel.

    Using a custom field type also allows more functionality (eg; custom display rules, automatic mark_safe)
    to be added in the future.
    """

    def __init__(self, *args, **kwargs):
        kwargs['editable'] = False
        kwargs['blank'] = False
        super().__init__(*args, **kwargs)

    def from_db_value(self, value, expression, connection):
        if value is None:
            return value
        return mark_safe(value)  # noqa: S308

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        del kwargs['editable']
        return name, path, args, kwargs


def _save_with_rendered_fields(save_base):
    """Wrap model saves to include paired columns in non-raw partial updates."""
    if getattr(save_base, '_markdownfield_partial_save', False):
        return save_base

    @wraps(save_base)
    def save(self, raw=False, force_insert=False, force_update=False, using=None, update_fields=None):
        if update_fields and not raw:
            rendered_fields = {
                field.rendered_field
                for field in self._meta.concrete_fields
                if isinstance(field, MarkdownField) and field.rendered_field and field.attname in update_fields
            }
            update_fields = frozenset(update_fields).union(rendered_fields)

        return save_base(
            self,
            raw=raw,
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=update_fields,
        )

    save._markdownfield_partial_save = True
    return save
