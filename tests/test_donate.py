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
    assert html.count('id="paypal-donate"') == 1
    assert 'action="https://www.paypal.com/donate"' in html
    assert 'target="_blank"' in html
    assert 'name="business" value="G6YNC8JEYJ8NN"' in html
    assert 'name="currency_code" value="EUR"' in html


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/detective-board-template",
        "/guides/",
        "/guides/how-to-make-a-detective-board",
    ],
)
def test_paypal_donate_button_is_inside_main_on_public_pages(
    client: FlaskClient, path: str
) -> None:
    response = client.get(path)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    main_start = html.index("<main>")
    main_end = html.index("</main>")
    donate_pos = html.index('id="paypal-donate"')
    footer_pos = html.index('id="home-footer"')
    assert main_start < donate_pos < main_end < footer_pos
