"""The public landing page and the files it depends on."""

import re


def test_the_landing_page_shows_the_product(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert "Track every bug from found to fixed." in html
    assert 'href="/register"' in html and 'href="/login"' in html


def test_sign_up_links_disappear_when_registration_is_closed(client, monkeypatch):
    monkeypatch.setitem(client.application.config, "ALLOW_REGISTRATION", False)
    html = client.get("/").text
    assert 'href="/register"' not in html and 'href="/login"' in html


def test_every_screenshot_and_font_on_the_landing_page_is_served(client):
    html = client.get("/").text
    css = client.get("/static/landing.css").text
    assets = set(re.findall(r'src="(/static/[^"]+)"', html))
    assets |= set(re.findall(r'href="(/static/[^"]+\.woff)"', html))
    assets |= {f"/static/{path}" for path in re.findall(r'url\("([^"]+\.woff)"\)', css)}
    assert len(assets) >= 9  # five screenshots and four font files
    for url in sorted(assets):
        response = client.get(url)
        assert response.status_code == 200, url
        assert len(response.data) > 1000, url


def test_every_landing_image_describes_itself(client):
    html = client.get("/").text
    images = re.findall(r"<img\b[^>]*>", html)
    assert len(images) == 5
    assert all(re.search(r'alt="[^"]{20,}"', tag) for tag in images)
    assert all("width=" in tag and "height=" in tag for tag in images)  # no layout jump


def test_landing_page_scripts_are_not_needed(client):
    assert "<script" not in client.get("/").text  # the page works under the strict CSP
