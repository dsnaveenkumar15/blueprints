# tests/test_blueprints_home.py
import re

from fastapi.testclient import TestClient

from tests.test_blueprints_site import build_release, settings  # noqa: F401
from web.app import create_app


def home(settings, query=""):
    return TestClient(create_app(settings), base_url="http://blueprints.localhost").get("/" + query).text


def test_home_is_a_gallery_with_the_filters_in_the_hero(settings):
    build_release(settings)
    html = home(settings)
    assert 'class="hero bp-hero"' in html and html.index('name="use_case"') < html.index('class="gallery"')
    assert html.count('class="bp-card"') == 4 and html.count('class="topo') >= 4
    assert 'href="/b/support-agent"' in html and "/mo" in html and "Passes linter" in html
    for href in ('href="/finder"', 'href="/patterns"', 'href="/architect"'):
        assert href in html
    assert 'href="/custom"' not in html


def test_the_menu_names_the_two_ways_in_by_what_they_do(settings):
    build_release(settings)
    html = home(settings)
    nav = html[html.index('aria-label="Blueprints"'):]
    nav = nav[:nav.index("</nav>")]
    assert re.findall(r">([^<>]+)</a>", nav) == ["Ready designs", "Design my agent", "Compare", "Building blocks"]
    assert ">Finder<" not in nav and ">Architect<" not in nav and ">Custom<" not in nav


def test_both_ways_to_get_a_design_share_one_menu_entry_and_link_to_each_other(settings):
    c = TestClient(create_app(settings), base_url="http://blueprints.localhost")
    for path in ("/finder", "/architect"):
        html = c.get(path).text
        nav = html[html.index('aria-label="Blueprints"'):html.index("</nav>")]
        assert re.findall(r'aria-current="page">([^<]+)<', nav) == ["Design my agent"], path
        row = html[html.index('aria-label="Two ways to get a design"'):]
        row = row[:row.index("</nav>")]
        assert 'href="/finder"' in row and 'href="/architect"' in row and f'href="{path}" aria-current="page"' in row


def test_the_old_custom_page_sends_visitors_to_the_architect_and_its_api_is_gone(settings):
    c = TestClient(create_app(settings), base_url="http://blueprints.localhost")
    r = c.get("/custom", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/architect"
    assert c.post("/api/custom/prompt", json={}).status_code == 404 and c.post("/api/custom/check", json={}).status_code == 404
    assert c.get("/static/blueprints-custom.js").status_code == 404


def test_filtered_gallery_shows_only_matches(settings):
    build_release(settings)
    html = home(settings, "?topology=workflow")
    assert html.count('class="bp-card"') == 1 and 'href="/b/docs-rag"' in html


def test_empty_site_is_still_a_product_page(settings):
    html = home(settings)
    assert "No blueprints published yet" in html and 'class="hero bp-hero"' in html and 'href="/finder"' in html


def test_the_detail_page_draws_its_parts_with_numbered_steps(settings):
    build_release(settings)
    html = TestClient(create_app(settings), base_url="http://blueprints.localhost").get("/b/support-agent").text
    figure = html[html.index('class="arch canvas"'):html.index("</figure>")]
    steps = html[html.index('class="path"'):]
    assert figure.count("<circle") >= 5 and figure.count('class="n model"') >= 2 and 'class="n human"' in figure
    assert steps[:steps.index("</ol>")].count("<li>") >= 5


def test_every_topology_has_its_own_thumbnail():
    from pathlib import Path
    from jinja2 import Environment, FileSystemLoader
    from blueprints.models import TOPOLOGIES
    env = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "web" / "templates")), autoescape=True)
    macro = env.get_template("blueprints_topology.html").module.topology
    drawings = {kind: str(macro(kind, kind)) for kind in TOPOLOGIES}
    bodies = {kind: svg[svg.index(">") + 1:] for kind, svg in drawings.items()}    # the drawing, not the labelled root
    assert len(set(bodies.values())) == len(TOPOLOGIES), "two topologies share one drawing"
    assert "Orchestrator" not in bodies["supervisor"] + bodies["evaluator-optimizer"] + bodies["autonomous"]


def test_filter_bar_may_wrap_rather_than_push_the_page_sideways():
    from pathlib import Path
    css = (Path(__file__).resolve().parent.parent / "web" / "static" / "themes" / "blueprints" / "theme.css").read_text(encoding="utf-8")
    assert "nowrap" not in "".join(m for m in __import__("re").findall(r"\.filter-bar\s*\{([^}]*)\}", css))


def test_the_diagram_scrolls_inside_its_box_on_a_phone():
    import re
    from pathlib import Path
    css = (Path(__file__).resolve().parent.parent / "web" / "static" / "themes" / "blueprints" / "theme.css").read_text(encoding="utf-8")
    assert re.search(r"\.scroll\s*\{[^}]*overflow-x:\s*auto", css) and re.search(r"\.arch \.scroll svg\s*\{[^}]*min-width: \d+px", css)


def test_the_architect_questions_are_compact():
    import re
    from pathlib import Path
    css = (Path(__file__).resolve().parent.parent / "web" / "static" / "themes" / "blueprints" / "theme.css").read_text(encoding="utf-8")
    assert re.search(r"\.arch-questions fieldset p\s*\{[^}]*margin:\s*0", css)
