"""Browser regressions for brand modules, main-list membership and displayed prices."""
import csv
import io
import json
import os
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright
from sqlalchemy import select

from service import database as db, research as research
from test_server import env, login, post
from test_browser_collector import advance, call, submit

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def parser_page():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("https://parser.test/**", lambda route: route.fulfill(status=200, content_type="text/html", body="<!doctype html><title>Parser fixture</title>"))
        page.goto("https://parser.test/")
        page.add_script_tag(path=os.getenv("WALMART_TEST_PARSER_PATH", str(ROOT / "static/page-parser.js")))
        yield page
        browser.close()


def parse(page, html, number=1, keyword="floor lamp", host="www.walmart.com"):
    return page.evaluate("""async ([html, url]) => {
        try { return {data: await WalmartPage.parse(new DOMParser().parseFromString(html, 'text/html'), url)}; }
        catch (error) { return {error: error.message}; }
    }""", [html, f"https://{host}/search?q={keyword.replace(' ', '+')}&sort=best_seller&page={number}"])


@pytest.mark.parametrize("value,expected", [(250, 250), ("250", 250), (0, 0), (None, None), (True, None), (1.5, None)])
def test_order_limit_belongs_to_the_main_product(parser_page, value, expected):
    parser_page.add_script_tag(path=str(ROOT / "companion/top100-parser.js"))
    root = {"props": {"pageProps": {"initialData": {"data": {
        "product": {"usItemId": "90000000044", "name": "Cooler", "orderLimit": value},
        "recommendations": [{"usItemId": "999", "orderLimit": 91}],
    }}}}}
    html = '<header>Sacramento, 95829</header><script id="__NEXT_DATA__" type="application/json">' + json.dumps(root) + "</script>"
    result = parser_page.evaluate("""async (html) => {
        const doc = new DOMParser().parseFromString(html, 'text/html');
        const url = 'https://www.walmart.com/ip/90000000044';
        const keyword = await WalmartPage.parse(doc, url);
        const top100 = WalmartTop100.parse(doc, url, 'top100-detail');
        return [keyword.row.order_limit, top100.orderLimit, keyword.zip_code, top100.actualZip];
    }""", html)
    assert result == [expected, expected, "95829", "95829"]


@pytest.mark.parametrize("embedded,expected", [("90060", "90060"), (None, "90060"), ("10001", None)])
def test_product_shipping_location_takes_priority_and_stale_data_is_rejected(parser_page, embedded, expected):
    product = {"usItemId": "90000000044", "orderLimit": 250, "postalAddress": {"postalCode": embedded}}
    data = json.dumps({"props": {"pageProps": {"initialData": {"data": {"product": product}}}}})
    html = ('<header>Pickup store: Sacramento, 95829</header>'
            '<div data-testid="ip-fulfillment-container-div"><span>Ships to</span>'
            '<button data-seo-id="fulfillment-info" aria-label="Los Angeles, 90060, Change shipping address">'
            'Los Angeles, 90060</button></div><script id="__NEXT_DATA__" type="application/json">' + data + '</script>')
    result = parser_page.evaluate("""async (html) => {
        const doc = new DOMParser().parseFromString(html, 'text/html');
        try { return await WalmartPage.parse(doc, 'https://www.walmart.com/ip/90000000044'); }
        catch (error) { return {error: error.message}; }
    }""", html)
    if expected:
        assert result["zip_code"] == expected and result["row"]["order_limit"] == 250
    else:
        assert "90060" in result["error"] and "10001" in result["error"]


def card(iid, price="$109.99", sponsored=False, stack=0):
    return (f'<div data-item-id="{iid}"><a href="/ip/{iid}" data-dca-extras="itemStacks[{stack}]">'
            f'<span data-automation-id="product-title">Floor lamp {iid}</span></a>'
            f'<div data-automation-id="product-price">{price}</div>'
            f'{"<span>Sponsored</span>" if sponsored else ""}</div>')


def search_html(body="", ids=("101", "102", "103"), number=1, stale=False, stacks=None):
    products = [dict(usItemId=iid, name="Floor lamp " + iid, price=109.99) for iid in ids]
    data = dict(props=dict(pageProps=dict(initialData=dict(searchResult=dict(
        itemStacks=stacks or [dict(layoutEnum="GRID", items=products)],
        aggregatedCount=1000, paginationV2=dict(maxPage=3))),
        initialSearchQueryVariables=dict(page=4 if stale else number,
                                         query="old query" if stale else "floor lamp",
                                         sort="best_match" if stale else "best_seller"))))
    return ('<header>Sacramento, 95829</header><script id="__NEXT_DATA__" type="application/json">'
            + json.dumps(data) + '</script>' + body)


def heading(number=1):
    return (f'<h1>Results for "floor lamp"</h1><button>Sort by | Best Seller</button>'
            f'<a aria-current="page">{number}</a>')


@pytest.mark.parametrize("stale", [False, True])
@pytest.mark.parametrize("host", ["www.walmart.com", "business.walmart.com"])
def test_brand_banner_excluded_but_same_item_and_list_ad_preserved(parser_page, stale, host):
    # A brand placement can reuse both the ID and itemStacks index of a real list result.
    banner = '<section><h2>Floor Made Simple</h2><p>Sponsored by Example Home</p>' + card("101") + card("102") + card("103") + '</section>'
    body = '<main>' + banner + heading() + '<div data-testid="item-stack">' + card("103", sponsored=True) + card("101") + card("102") + '</div></main>'
    result = parse(parser_page, search_html(body, stale=stale), host=host)["data"]
    assert [row["item_id"] for row in result["rows"]] == ["103", "101", "102"]
    assert [row["position"] for row in result["rows"]] == [1, 2, 3]
    assert result["rows"][0]["sponsored"] is True


@pytest.mark.parametrize("marker", ['data-testid="sba-container"', 'data-testid="sponsored-brands"', 'aria-label="Sponsored brands"', ''])
def test_brand_module_inside_results_and_unrelated_dom_card_excluded(parser_page, marker):
    brand = f'<section {marker}><p>Sponsored by <strong>Example Home</strong></p>' + card("102") + '</section>'
    body = '<main>' + heading() + card("101") + brand + card("999") + card("102") + '</main>'
    result = parse(parser_page, search_html(body, ids=("101", "102")))["data"]
    assert [row["item_id"] for row in result["rows"]] == ["101", "102"]


def test_brand_only_dom_does_not_fall_back_to_embedded_ranks(parser_page):
    body = '<section><p>Sponsored by Example Home</p>' + card("101") + '</section>'
    assert "error" in parse(parser_page, search_html(body, ids=("101",)))


def test_embedded_brand_stack_excluded_from_saved_page_fallback(parser_page):
    stacks = [dict(layoutEnum="GRID", meta=dict(subType="SPONSORED_BRANDS"), items=[dict(usItemId="999", name="Brand ad")]),
              dict(layoutEnum="GRID", items=[dict(usItemId="101", name="Main result", price=109.99)])]
    result = parse(parser_page, search_html(stacks=stacks))["data"]
    assert [row["item_id"] for row in result["rows"]] == ["101"]


@pytest.mark.parametrize("markup,expected", [
    ('Now <span>$</span><span>109</span><sup>99</sup><s>$125.99</s>', 109.99),
    ('Now <span>$</span><span>123</span><span>49</span><s>$249.99</s>', 123.49),
    ('<span>$</span><span>1,234</span><sup>56</sup>', 1234.56),
    ('<span aria-label="current price $109.99">$10999</span>', 109.99),
    ('<span itemprop="price" content="109.99">$10999</span>', 109.99),
    ('Now $209.30 <s>$268.00</s>', 209.30),
    ('$1,234.56', 1234.56),
    ('$299', 299.0),
])
def test_price_markup_keeps_decimal_cents(parser_page, markup, expected):
    body = '<main>' + heading() + card("101", markup) + '</main>'
    assert parse(parser_page, search_html(body, ids=("101",)))["data"]["rows"][0]["price"] == expected


def test_three_pages_preserve_filtered_rank_offsets_and_csv(parser_page, env):
    client, engine = env
    csrf = login(client)
    post(client, "/api/settings", {"site_host": "www.walmart.com"}, csrf)
    rid = post(client, "/api/search", {"keyword": "floor lamp"}, csrf).json()["run_ids"][0]
    for number in range(1, 4):
        ids = (str(number * 100 + 1), str(number * 100 + 2))
        hero = '<section><p>Sponsored by Example Home</p>' + card(ids[1]) + '</section>'
        body = '<main>' + hero + heading(number) + card(ids[0], 'Now <span>$</span><span>109</span><sup>99</sup>') + card(ids[1]) + '</main>'
        parsed = parse(parser_page, search_html(body, ids=ids, number=number), number)["data"]
        if number > 1:
            advance(engine, rid)
        job = call(client, csrf, "next").json()
        response = submit(client, csrf, job, parsed)
        assert response.status_code == 200, response.text
    assert response.json()["action"] == "finished"
    with engine.connect() as connection:
        rows = connection.execute(select(db.observations).order_by(db.observations.c.rank)).mappings().all()
        assert [row["item_id"] for row in rows] == ["101", "102", "201", "202", "301", "302"]
        assert [row["rank"] for row in rows] == [1, 2, 3, 4, 5, 6]
        assert [row["price"] for row in rows] == [109.99] * 6
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    export = client.get(f"/api/export?keyword_id={kid}&period=7d").text
    assert "10999" not in export
    exported = list(csv.DictReader(io.StringIO(export.lstrip("\ufeff"))))
    assert [row["price"] for row in exported] == ["109.99"] * 6
    assert [row["search_price"] for row in exported] == ["109.99"] * 6


@pytest.mark.parametrize(("route_id", "product_id", "declared_id", "page_kind", "accepted"), [
    ("9000000011", "9000000011", None, "reviews", True),
    ("9000000011", None, None, "reviews", False),
    ("9000000011", "777", None, "reviews", False),
    ("9000000011", "9000000011", "777", "reviews", False),
    ("777", "9000000011", None, "reviews", False),
    ("9000000011", "9000000011", None, "product", False),
])
def test_shared_review_canonical_is_only_accepted_for_verified_product(
    parser_page, route_id, product_id, declared_id, page_kind, accepted
):
    product = {"name": "Bed frame"}
    if product_id:
        product["canonicalUrl"] = f"/ip/Bed-frame/{product_id}"
    if declared_id:
        product["usItemId"] = declared_id
    root = {
        "page": "/reviews/product/[id]" if page_kind == "reviews" else "/ip/[...itemParams]",
        "query": {"id": route_id, "page": "2"},
        "props": {"pageProps": {"initialData": {"data": {
            "product": product,
            "reviews": {"customerReviews": [{"reviewId": "test-review", "itemId": "9000000022",
                                             "reviewText": "Test review", "rating": 5}]},
        }}}},
    }
    source = ('<link rel="canonical" href="/reviews/product/9000000033">'
              '<meta property="og:url" content="/reviews/product/9000000033">'
              '<script type="application/json" id="__NEXT_DATA__">' + json.dumps(root) + "</script>")
    path = "/reviews/product/9000000011?page=2" if page_kind == "reviews" else "/ip/9000000011"
    result = parser_page.evaluate("""async ([source, url, mode]) => {
        const doc = new DOMParser().parseFromString(source, 'text/html');
        try { return {data: await WalmartPage.parse(doc, url, mode)}; }
        catch (error) { return {error: error.message}; }
    }""", [source, "https://www.walmart.com" + path, f"voc-{page_kind}"])
    if accepted:
        assert result["data"]["observed_page"] == 2
        assert result["data"]["shared_variant_reviews"] is True
        assert result["data"]["reviews"]["customerReviews"][0]["itemId"] == "9000000022"
    else:
        assert "Item ID" in result["error"]
