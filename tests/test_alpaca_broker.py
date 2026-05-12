import pytest

from app.execution.alpaca_broker import normalize_alpaca_base_url, validate_alpaca_credentials


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://paper-api.alpaca.markets/v2", "https://paper-api.alpaca.markets"),
        ("https://paper-api.alpaca.markets", "https://paper-api.alpaca.markets"),
        ("https://paper-api.alpaca.markets/v2/", "https://paper-api.alpaca.markets"),
        (None, "https://paper-api.alpaca.markets"),
    ],
)
def test_normalize_alpaca_base_url(raw: str | None, expected: str) -> None:
    assert normalize_alpaca_base_url(raw) == expected


@pytest.mark.parametrize(
    ("api_key", "secret_key"),
    [
        (None, "secret"),
        ("xxx", "secret"),
        ("https://paper-api.alpaca.markets/v2", "secret"),
        ("key", "xxx"),
    ],
)
def test_validate_alpaca_credentials_rejects_missing_or_placeholder_values(
    api_key: str | None,
    secret_key: str | None,
) -> None:
    with pytest.raises(ValueError):
        validate_alpaca_credentials(api_key, secret_key)


def test_validate_alpaca_credentials_accepts_non_placeholder_values() -> None:
    validate_alpaca_credentials("PKTESTKEY", "test-secret")
