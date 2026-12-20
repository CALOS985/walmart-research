import uuid

from playwright.sync_api import TimeoutError as PlaywrightTimeout, expect, sync_playwright

from service import auth, database as db, research as r
from test_wfs_ui import running_server


def test_empty_product_input_and_shared_browser_account_switch(test_database_url, acknowledge_release):
    with running_server(test_database_url) as (app, base):
        engine = app.state.engine
        password, private_id = "privacy-test-password!", "880011002233"
        with engine.begin() as c:
            for name, iid in [("alice", private_id), ("bob", "880011002244")]:
                uid = str(uuid.uuid4())
                c.execute(db.users.insert().values(id=uid, username=name, role="user", enabled=True,
                    password_hash=auth.hash_password(password), created_at=auth.now(), settings=r.DEFAULTS))
                key, _ = r.ensure_keyword(c, uid, "bed")
                rid = r.enqueue(c, uid, [key], r.settings(r.DEFAULTS), source="import")[0]
                r.save_search(c, uid, rid, dict(kind="search", site_host=r.HOSTS[0], keyword="bed", sort="best_seller",
                    page=1, max_page=1, zip_code="90060", rows=[dict(item_id=iid, name=name+" confidential product", price=29)]))
                r.finish(c, uid, r.load_run(c, uid, rid), "completed")
        errors = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context()
            context.on("page", lambda page: page.on("pageerror",
                lambda err: errors.append(f"{page.url} · {err.stack or err}")))
            tab = context.new_page()

            def early_input(route):
                # A shared-browser login can reload this tab between pointer and
                # keyboard events. Exercise the actual listeners before app.js loads.
                response = route.fetch()
                route.fulfill(response=response, body=response.text() + """
                    document.body.click();
                    document.dispatchEvent(new KeyboardEvent("keydown", {key:"Escape"}));
                """)
            tab.route("**/assets/agent.js*", early_input, times=1)

            def sign_in(page, name, *, show_notice=True):
                page.goto(base+"/login")
                page.locator("#username").fill(name)
                page.locator("#password").fill(password)
                page.get_by_role("button", name="登录", exact=True).click()
                if show_notice:
                    acknowledge_release(page)
                expect(page.locator("#account-open")).to_have_text(name)
                page.locator(".data-table tbody tr").wait_for()

            def empty_product(page):
                page.locator('[data-view="product"]').click()
                expect(page).to_have_url(base + "/product")
                expect(page.locator("#item-input")).to_have_value("")
                assert page.locator("#item-input").get_attribute("autocomplete") == "off"
                expect(page.get_by_role("heading", name="输入 Item ID 开始追踪")).to_be_visible()

            sign_in(tab, "alice")
            empty_product(tab)
            # Explicit queries and row trend links keep working for the signed-in owner.
            tab.locator("#item-input").fill(private_id)
            tab.locator("#item-input").press("Enter")
            expect(tab.get_by_role("heading", name="alice confidential product")).to_be_visible()
            expect(tab).to_have_url(base + "/product/" + private_id)
            tab.locator('[data-view="overview"]').click()
            expect(tab.locator("a[data-detail]")).to_have_attribute("href", "/product/" + private_id)
            tab.locator("[data-detail]").click()
            expect(tab.locator("#item-input")).to_have_value(private_id)
            tab.reload()
            expect(tab.locator("#account-open")).to_have_text("alice")
            expect(tab.locator("#item-input")).to_have_value(private_id)
            expect(tab.get_by_role("heading", name="alice confidential product")).to_be_visible()
            # Product links are explicit. Do not persist the Item ID as a remembered query.
            assert private_id not in tab.evaluate("JSON.stringify([localStorage,sessionStorage])")
            empty_product(tab)
            tab.locator("#item-input").fill(private_id)
            tab.locator("#item-input").press("Enter")
            expect(tab.get_by_role("heading", name="alice confidential product")).to_be_visible()
            # A login in another tab changes shared cookies: old page must discard A's UI.
            second = context.new_page()
            sign_in(second, "bob", show_notice=False)
            expect(tab.locator("#account-open")).to_have_text("bob")
            second.bring_to_front()
            try:
                second.locator("#release-notice[open]").wait_for(timeout=2500)
            except PlaywrightTimeout:
                acknowledge_release(tab)
            else:
                acknowledge_release(second)
            assert private_id not in tab.url
            assert "alice confidential product" not in tab.locator("body").inner_text()
            empty_product(tab)
            assert private_id not in tab.locator("body").inner_text()
            assert "alice confidential product" not in tab.locator("body").inner_text()
            # Opening A's shared link in B's account may prefill the Item ID, never A's data.
            tab.goto(base + "/product/" + private_id)
            expect(tab.locator("#account-open")).to_have_text("bob")
            expect(tab.locator("#item-input")).to_have_value(private_id)
            expect(tab.get_by_role("heading", name="还没有这个产品的观测数据")).to_be_visible()
            assert "alice confidential product" not in tab.locator("body").inner_text()
            # Change cookies without a BroadcastChannel event: API response identity still protects tabs.
            response = context.request.post(base+"/api/auth/login", data={"username": "alice", "password": password},
                                            headers={"Origin": base})
            assert response.ok
            tab.evaluate("extensionAPI('/api/state').catch(()=>{})")
            expect(tab.locator("#account-open")).to_have_text("alice")
            empty_product(tab)
            # Returning to a cached page must reload, rather than restore a previous Item ID.
            tab.locator("#item-input").fill(private_id)
            tab.evaluate("dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
            expect(tab.locator("#account-open")).to_have_text("alice")
            empty_product(tab)
            # The cookie-only switch may already have sent Bob's tab to the
            # login page. Verify logout with two live pages of Alice's session.
            second.goto(base + "/overview")
            expect(second.locator("#account-open")).to_have_text("alice")
            expect(second.locator("#product-table")).to_contain_text("alice confidential product")
            tab.locator("#logout").click()
            tab.wait_for_url(base+"/login")
            second.wait_for_url(base+"/login")
            assert not errors, errors
            browser.close()
