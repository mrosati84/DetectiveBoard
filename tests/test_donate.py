"""Verify the PayPal donate button is rendered on every page."""

import pytest
from flask.testing import FlaskClient

PATHS = [
    ("/", 200),
    ("/board", 200),
    ("/detective-board-template", 200),
    ("/guides/", 200),
    ("/guides/how-to-make-a-detective-board", 200),
    ("/this-page-does-not-exist", 404),
]


@pytest.mark.parametrize(("path", "expected_status"), PATHS)
def test_paypal_donate_button_is_present_on_all_pages(
    client: FlaskClient, path: str, expected_status: int
) -> None:
    response = client.get(path)
    assert response.status_code == expected_status
    html = response.get_data(as_text=True)
    assert 'id="paypal-donate"' in html
    assert 'action="https://www.paypal.com/donate"' in html
    assert 'target="_blank"' in html
    assert 'name="business" value="G6YNC8JEYJ8NN"' in html
    assert 'name="currency_code" value="EUR"' in html
