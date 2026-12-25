"""Read-only smoke check of the deployed guest experience, separate from pytest."""

import re

from playwright.sync_api import expect, sync_playwright

SITE = "https://twiggy-genie-pi-ochre.vercel.app"


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        try:
            # A new nonpersistent context has no login, cookies or saved cart.
            page = browser.new_context().new_page()
            page.goto(SITE, wait_until="domcontentloaded", timeout=90000)
            expect(page.get_by_role("button", name="Cart, 0 items")).to_be_visible()
            search = page.get_by_label("Search menu", exact=True)
            search.fill("idli")
            with page.expect_response(
                lambda r: "/api/restaurants?" in r.url and "query=idli" in r.url and r.ok,
                timeout=90000,
            ):
                search.press("Enter")
            expect(page.get_by_role("heading", name="Search results")).to_be_visible()
            dish = page.get_by_role("article").first.get_by_role("heading")
            expect(dish).to_contain_text(re.compile("idli", re.I))
            print("Live menu returned", dish.inner_text())
            page.get_by_role("button", name="Ask Genie", exact=True).click()
            chat = page.get_by_role("dialog")
            expect(chat.get_by_role("log")).to_be_visible()
            expect(chat.get_by_text("Your cart is empty", exact=True)).to_be_visible()
            print("Guest chat opened with an empty cart")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
