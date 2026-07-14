"""Integration tests for the served static frontend (T7): the real ported
SPA shell (`index.html`), the app logic (`app.js`), and the vendored React
UMD builds all load through the app's own `/static` mount and `/` route.

Frontend visual/behavioral fidelity (the state machine, the generative
background, component geometry) is reviewed at the human design-review
checkpoint (plan.md/AC8 — "no JS unit lane"); this file only asserts the
served-`/` contract: the right files are reachable, with the right
content-types, and are the REAL ported artifacts (not the T5 placeholder).

T8 adds the bundled-sample-serving contract (AC9): the three sample JPEGs
`app.js`'s sample dropdown fetches as a Blob and posts through the real
`/analyze` path must themselves be served correctly AND be genuinely
decodable images — a corrupt or non-JPEG "sample" would make AC9's frontend
routing claim (real analyzer, not a mock) vacuous even though it would still
serve *some* 200 response.
"""

from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app

client = TestClient(app)

SAMPLE_FILENAMES = ["portrait.jpg", "scenic.jpg", "landscape.jpg"]


def test_root_serves_the_real_ported_shell_not_the_placeholder():
    """GET / now serves the real design port, not the T5 placeholder text,
    and references the real script tags the app depends on."""
    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "LightNotes" in response.text
    assert "placeholder shell" not in response.text
    assert '<div id="root">' in response.text
    assert "/static/vendor/react.production.min.js" in response.text
    assert "/static/vendor/react-dom.production.min.js" in response.text
    assert "/static/app.js" in response.text


def test_app_js_is_served_with_a_javascript_content_type():
    """`X-Content-Type-Options: nosniff` is set app-wide (app/middleware.py) —
    if app.js were served with a non-JS content-type, browsers would refuse
    to execute it. Confirm the served type is a real JS MIME type."""
    response = client.get("/static/app.js")

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


def test_app_js_contains_the_ported_state_machine_and_background():
    """Sanity-checks that the served app.js is the real T7 port (state
    machine + generative background), not a stub — without re-testing
    frontend behavior itself (no JS unit lane per plan.md)."""
    response = client.get("/static/app.js")
    body = response.text

    assert "bgCfg" in body
    assert "bladeT" in body
    assert "renderLetter" in body
    assert "recipeText" in body
    assert "Lightnotes" in body


def test_vendored_react_is_served_with_a_javascript_content_type():
    """The vendored react.production.min.js loads with a JS content-type
    (react@18.3.1, per plan.md's pinned frontend dependency)."""
    response = client.get("/static/vendor/react.production.min.js")

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert "React" in response.text


def test_vendored_react_dom_is_served_with_a_javascript_content_type():
    """The vendored react-dom.production.min.js loads with a JS content-type
    and exposes createRoot (React 18's mount API, used by app.js)."""
    response = client.get("/static/vendor/react-dom.production.min.js")

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert "createRoot" in response.text


@pytest.mark.parametrize("filename", SAMPLE_FILENAMES)
def test_sample_photo_is_served_with_a_jpeg_content_type(filename):
    """Each bundled sample (app.js's `SAMPLES` dropdown fetches these by URL,
    T8/AC9) is reachable at its documented `/static/samples/` path with a
    real JPEG content-type."""
    response = client.get(f"/static/samples/{filename}")

    assert response.status_code == 200
    assert "image/jpeg" in response.headers["content-type"]


@pytest.mark.parametrize("filename", SAMPLE_FILENAMES)
def test_sample_photo_is_a_genuinely_decodable_jpeg(filename):
    """Each sample must survive a REAL decode (Pillow, the same library
    `app/services/decode.py` uses for the raster path) — AC9's promise that
    a sample pick exercises the real analyzer is only meaningful if the
    bundled bytes are a real, decodable image, not a corrupt/mislabeled
    file that happens to 200."""
    response = client.get(f"/static/samples/{filename}")

    image = Image.open(BytesIO(response.content))
    image.load()  # forces the actual pixel decode, not just header parsing

    assert image.format == "JPEG"
    assert image.width > 0
    assert image.height > 0
