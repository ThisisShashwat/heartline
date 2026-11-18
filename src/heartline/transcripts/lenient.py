"""A pydantic base whose fields are each decoded on their own, as wakatime-cli decodes them.

`claudeDecodeField` in pkg/ai/claude.go decodes every field of a transcript line independently and
ignores the error, "because Claude Code's JSONL schema evolves frequently, so a new shape for one
field must not discard other usable data from the same line". A model that inherits `Lenient` does
the same: a field with a shape it does not expect is left at its default and every other field of
the same object is kept. Keys it does not know are ignored. The same holds for the models nested
inside it, since each is a `Lenient` too.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator
from pydantic_core.core_schema import ValidatorFunctionWrapHandler

# A model with a field of this name records which keys the JSON object had, as `Raw` does in the Go.
PRESENT_KEYS = "present_keys"


class Lenient(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    @model_validator(mode="wrap")
    @classmethod
    def _field_by_field(cls, data: Any, handler: ValidatorFunctionWrapHandler) -> Any:
        if isinstance(data, cls):
            return data
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        try:
            model = handler(data)  # the common case: every field has the shape expected
        except ValidationError:
            model = handler(_fields_that_validate(data, handler))
        if PRESENT_KEYS in cls.model_fields:
            setattr(model, PRESENT_KEYS, frozenset(data))
        return model


def _fields_that_validate(data: dict, handler: ValidatorFunctionWrapHandler) -> dict:
    """The entries of `data` that are valid on their own. Every field is optional, so one entry is
    enough to try a field, and a key the model does not know passes and is ignored later."""
    kept = {}
    for key, value in data.items():
        try:
            handler({key: value})
        except ValidationError:
            continue
        kept[key] = value
    return kept
