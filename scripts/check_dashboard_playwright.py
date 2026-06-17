from __future__ import annotations

from playwright.sync_api import expect, sync_playwright


def main() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1050})
        console_messages: list[str] = []
        page.on("console", lambda message: console_messages.append(f"{message.type}: {message.text}"))
        page.goto("http://127.0.0.1:8765/", wait_until="networkidle")
        expect(page.locator("h1")).to_have_text("固定版本影子盘控制台")
        expect(page.locator("#strategySwitch button")).to_have_count(4)
        expect(page.locator("#equityValue")).not_to_have_text("-")
        expect(page.locator("#longPositions .position")).not_to_have_count(0)
        expect(page.locator("#ordersRows tr")).not_to_have_count(0)
        page.locator('#strategySwitch button[data-strategy="v1_2"]').click()
        expect(page.locator("#activeStrategyName")).to_contain_text("v1.2")
        expect(page.locator("#holdingsValue")).to_have_text("7")
        page.screenshot(path="/tmp/shadow-dashboard.png", full_page=True)
        browser.close()

    errors = [item for item in console_messages if item.startswith("error")]
    if errors:
        raise RuntimeError("\n".join(errors))


if __name__ == "__main__":
    main()
