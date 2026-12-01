"""Append a field table to the autodoc output of every Django model.

The table is built from the model definition itself, so the documentation
always matches the code (field names, types, help texts and relations).
"""

from django.db import models


def _describe(field) -> tuple[str, str, str]:
    kind = type(field).__name__
    if field.is_relation and field.related_model is not None:
        target = field.related_model._meta.label
        kind = f"{kind} → ``{target}``"
    notes = []
    if getattr(field, "choices", None):
        notes.append("choices: " + ", ".join(f"``{value}``" for value, _ in field.flatchoices))
    if getattr(field, "unique", False) and not field.primary_key:
        notes.append("unique")
    if getattr(field, "null", False):
        notes.append("optional")
    if field.help_text:
        notes.append(str(field.help_text))
    label = str(getattr(field, "verbose_name", "")).strip()
    return f"``{field.name}``", kind, "; ".join(filter(None, [label] + notes)) or "—"


def add_field_table(app, what, name, obj, options, lines):
    if what != "class" or not isinstance(obj, type) or not issubclass(obj, models.Model) or obj._meta.abstract:
        return
    fields = [f for f in obj._meta.get_fields() if getattr(f, "concrete", False)]
    if not fields:
        return
    lines.extend(["", f"**Fields** (table ``{obj._meta.db_table}``)", "", ".. list-table::",
                  "   :header-rows: 1", "   :widths: 22 30 48", "",
                  "   * - Field", "     - Type", "     - Description"])
    for field in fields:
        fname, kind, desc = _describe(field)
        lines.extend([f"   * - {fname}", f"     - {kind}", f"     - {desc.replace(chr(10), ' ')}"])
    lines.append("")


def skip_django_internals(app, what, name, obj, skip, options):
    if name in {"DoesNotExist", "MultipleObjectsReturned", "objects"}:
        return True
    return None


def setup(app):
    app.connect("autodoc-process-docstring", add_field_table)
    app.connect("autodoc-skip-member", skip_django_internals)
    return {"parallel_read_safe": True}
