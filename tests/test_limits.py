import pytest
from pydantic import ValidationError

from genesis.config import HARD_BODY_BYTES, Limits, Policy


def test_nonconfigurable_ceiling():
    assert HARD_BODY_BYTES == 2097152
    with pytest.raises(ValidationError):
        Limits(message_bytes=65537)
    with pytest.raises(ValidationError):
        Limits(storage_bytes=True)
    with pytest.raises(ValidationError):
        Policy(execution_enabled=True)
