"""Verify the discreet archival PayPal support link is rendered on every page."""

import pytest
from flask.testing import FlaskClient

PATHS = [
    ("/", 200),
    ("/board", 200),
    ("/detective-board-template", 200),
    ("/guides/", 200),
    ("/guides/how-to-make-a-detective-board", 200),
    ("/updates/", 200),
    ("/this-page-does-not-exist", 404),
]


@pytest.mark.parametrize(("path", "expected_status"), PATHS)
def test_paypal_support_link_is_present_without_external_gifs(
    client: FlaskClient, path: str, expected_status: int
) -> None:
    response = client.get(path)
    assert response.status_code == expected_status
    html = response.get_data(as_text=True)
    assert html.count('id="paypal-donate"') == 1
    assert 'action="https://www.paypal.com/donate"' in html
    assert 'target="_blank"' in html
    assert 'rel="noopener noreferrer"' in html
    assert 'name="business" value="G6YNC8JEYJ8NN"' in html
    assert 'name="currency_code" value="EUR"' in html
    assert 'class="support-btn"' in html
    assert "Support DetectiveBoard" in html
    # Zero external PayPal GIF images or tracking pixels.
    assert "paypalobjects.com" not in html
    assert "pixel.gif" not in html
    assert "btn_donate" not in html
    assert 'type="image"' not in html


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/detective-board-template",
        "/guides/",
        "/guides/how-to-make-a-detective-board",
        "/updates/",
    ],
)
def test_paypal_support_link_is_integrated_in_footer_on_public_pages(
    client: FlaskClient, path: str
) -> None:
    response = client.get(path)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    footer_start = html.index('<footer id="home-footer">')
    footer_end = html.index("</footer>", footer_start)
    donate_pos = html.index('id="paypal-donate"')
    assert footer_start < donate_pos < footer_end
