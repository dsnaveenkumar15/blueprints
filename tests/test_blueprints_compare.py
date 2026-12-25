import re

import pytest

from tests.test_blueprints_site import EVIL, build_release, client, good, settings  # noqa: F401  (fixture re-export)

ALL = ("support-agent", "docs-rag", "dispute-handling", "code-review-agent")


def shown(html):
    return [i for i, tail in re.findall(r'<th scope="col" data-d="([^"]+)"([^>]*)>', html) if "hidden" not in tail]


def test_compare_opens_filled_with_three_designs_and_offers_all(settings):
    build_release(settings)
    html = client(settings).get("/compare").text
    assert shown(html) == list(ALL[:3]) and all(f'name="d" value="{i}"' in html for i in ALL)
    assert html.count('class="grp"') == 13 and html.count('class="row" hidden') == 87 and "Not stated" not in html
    assert all(f'href="/b/{i}"' in html for i in ALL) and html.count("Start here when") == 4


@pytest.mark.parametrize("query, want", [("d=docs-rag&d=code-review-agent", ["docs-rag", "code-review-agent"]), ("a=support-agent&b=docs-rag", ["support-agent", "docs-rag"]),
                                         ("d=" + "&d=".join(ALL), list(ALL)), ("d=code-review-agent", ["code-review-agent", "support-agent", "docs-rag"]),
                                         ("a=docs-rag&b=docs-rag", ["docs-rag", "support-agent", "dispute-handling"])])
def test_a_link_chooses_the_designs_and_one_alone_gets_company(settings, query, want):
    build_release(settings)
    assert shown(client(settings).get("/compare?" + query).text) == want


@pytest.mark.parametrize("query", ["d=docs-rag&d=nope", "a=docs-rag&b=nope", "d=..%2Fx", "d=" + "x" * 80, "d=UPPER"])
def test_unknown_or_odd_ids_are_404(settings, query):
    build_release(settings)
    assert client(settings).get("/compare?" + query).status_code == 404


def test_a_design_without_its_own_text_gets_a_column_from_the_rules(settings):
    body = {**good(), "id": "evil-one", "title": EVIL}
    build_release(settings, extra=[body])
    html = client(settings).get("/compare?d=evil-one&d=docs-rag").text
    assert sorted(shown(html)) == ["docs-rag", "evil-one"] and "Not stated" in html and EVIL not in html


def test_one_broken_design_leaves_the_others(settings, monkeypatch):
    from blueprints import facts
    build_release(settings)
    real = facts.groups
    monkeypatch.setattr(facts, "groups", lambda b, *a: real(b, *a) if b["id"] != "docs-rag" else 1 / 0)
    assert shown(client(settings).get("/compare").text) == ["support-agent", "dispute-handling"]


def test_an_empty_library_says_so(settings):
    assert "No blueprints published yet" in client(settings).get("/compare").text


def test_the_library_links_to_compare_and_the_nav_has_it(settings):
    build_release(settings)
    html = client(settings).get("/").text
    assert 'action="/compare"' in html and 'href="/compare"' in html
