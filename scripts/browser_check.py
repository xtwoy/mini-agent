"""Optional UI check against a disposable demo database on localhost:8866."""

import os

from playwright.sync_api import expect, sync_playwright


def send(page, prompt):
    answers = page.locator(".bubble:not(.user)")
    count = answers.count()
    page.fill("textarea", prompt)
    page.click("#send")
    expect(answers).to_have_count(count + 1)
    expect(page.locator("#send")).to_be_enabled()
    return answers.last.inner_text()


def check(browser):
    context = browser.new_context(viewport={"width": 1280, "height": 780})

    def new_page():
        page = context.new_page()
        page.goto("http://127.0.0.1:8866")
        expect(page.locator(".intro")).to_be_visible()
        return page

    first = new_page()
    assert "带伞" in send(first, "查广州明天天气，下雨就添加带伞待办")
    second = new_page()
    assert first.inner_text("#title") != second.inner_text("#title")
    assert "周报" in send(second, "创建待办 写周报")
    first.reload()
    expect(first.locator("#chat")).to_contain_text("带伞")
    assert "周报" not in send(first, "查看待办")
    first.locator("#tabs button").last.click()
    expect(first.locator(".state")).to_have_text("待处理")
    first.locator(".actions button", has_text="开始").click()
    expect(first.locator("textarea")).to_have_value("开始 1")
    assert "进行中" in send(first, "开始 1")
    assert "是否删除" in send(first, "删除 1")
    first.reload()
    first.get_by_text("保留待办", exact=True).click()
    expect(first.locator("#chat")).to_contain_text("已取消删除")
    send(first, "删除 1")
    first.get_by_text("确认删除", exact=True).click()
    expect(first.locator("#chat")).to_contain_text("已删除待办")
    assert "暂无" in send(first, "查看待办")
    assert "周报" in send(second, "查看待办")
    second.select_option("#profile", index=1)
    expect(second.locator(".intro")).to_be_visible()
    assert "暂无" in send(second, "查看待办")
    second.reload()
    expect(second.locator("#profile")).to_have_value("B · 本地用户")
    second.select_option("#profile", index=0)
    expect(second.locator("#chat")).to_contain_text("写周报")
    assert "retry" in send(second, "阅读幂等设计")
    assert "retry" in send(second, "继续阅读")
    second.set_viewport_size({"width": 390, "height": 844})
    second.click("#inspect")
    second.locator("#tabs button").nth(1).click()
    expect(second.locator("progress")).to_be_visible()
    assert second.evaluate("document.body.scrollWidth") <= 390
    context.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        check(browser)
        browser.close()
        print("Browser checks passed")
