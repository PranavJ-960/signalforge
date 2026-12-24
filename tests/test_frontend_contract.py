"""Static accessibility contracts; these do not claim browser rendering checks."""

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from signalforge.app import create_app

STATIC = Path(__file__).resolve().parents[1] / "signalforge" / "static"


class Markup(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.nodes = []
        self.feed(source)

    def handle_starttag(self, tag, attributes):
        self.nodes.append((tag, dict(attributes)))


def test_unique_ids_and_resolvable_accessibility_references():
    page = Markup((STATIC / "index.html").read_text(encoding="utf-8"))
    ids = [attrs["id"] for _, attrs in page.nodes if "id" in attrs]
    assert len(ids) == len(set(ids))
    for _, attrs in page.nodes:
        for key in ("aria-labelledby", "aria-describedby"):
            for target in attrs.get(key, "").split():
                assert target in ids, (key, target)


def test_all_static_inputs_and_selects_have_explicit_labels():
    page = Markup((STATIC / "index.html").read_text(encoding="utf-8"))
    labels = {attrs["for"] for tag, attrs in page.nodes if tag == "label" and "for" in attrs}
    for tag, attrs in page.nodes:
        if tag in ("input", "select"):
            assert attrs.get("id") in labels, attrs


def test_navigation_skip_target_and_programmatic_heading_focus():
    page = Markup((STATIC / "index.html").read_text(encoding="utf-8"))
    by_id = {attrs["id"]: (tag, attrs) for tag, attrs in page.nodes if "id" in attrs}
    assert by_id["main-content"][0] == "main"
    assert by_id["main-content"][1]["tabindex"] == "-1"
    assert any(tag == "a" and attrs.get("href") == "#main-content" for tag, attrs in page.nodes)
    for view in ("research", "datasets", "experiments", "methodology"):
        tag, attrs = by_id[f"title-{view}"]
        assert tag == "h1" and attrs["tabindex"] == "-1"


def test_chart_has_native_keyboard_control_readout_and_data_alternative():
    page = Markup((STATIC / "index.html").read_text(encoding="utf-8"))
    by_id = {attrs["id"]: (tag, attrs) for tag, attrs in page.nodes if "id" in attrs}
    assert by_id["chart-cursor"][1]["type"] == "range"
    assert by_id["chart-readout"][0] == "output"
    assert by_id["chart-readout"][1]["aria-live"] == "polite"
    assert "chart-table" in by_id
    assert "download" in by_id["export-link"][1]
    assert "download" in by_id["report-link"][1]


def test_import_dialog_is_named_and_described():
    page = Markup((STATIC / "index.html").read_text(encoding="utf-8"))
    dialog = next(attrs for tag, attrs in page.nodes if tag == "dialog")
    assert dialog["aria-labelledby"] == "import-title"
    assert dialog["aria-describedby"] == "import-help"
    assert any(tag == "input" and attrs.get("id") == "dataset-name" and "autofocus" in attrs for tag, attrs in page.nodes)


@pytest.mark.parametrize("foreground", ["text", "muted", "accent"])
def test_primary_theme_text_pairs_exceed_chosen_contrast_target(foreground):
    # This measures these six theme pairs only, not overall accessibility.
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    colors = dict(re.findall(r"--([a-z]+):\s*(#[0-9a-f]{6})", css))

    def luminance(color):
        values = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in values]
        return sum(weight * value for weight, value in zip((.2126, .7152, .0722), linear))

    light = luminance(colors[foreground])
    for background in ("bg", "panel"):
        dark = luminance(colors[background])
        assert (max(light, dark) + .05) / (min(light, dark) + .05) >= 4.5


def test_overview_and_retry_controls_are_served_with_security_headers(tmp_path):
    with TestClient(create_app(tmp_path / "ui.db"), base_url="http://127.0.0.1") as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "From a question to a research trail" in response.text
        assert "No live data or real orders" in response.text
        assert 'id="retry-workspace"' in response.text
        assert 'id="history-search"' in response.text
        assert "script-src 'self'" in response.headers["content-security-policy"]
