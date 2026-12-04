from playwright.sync_api import sync_playwright
from src.collection import config as C


def main():
    C.STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False)
        ctx = browser.new_context(
            locale=C.LOCALE,
            timezone_id=C.TIMEZONE_ID,
            viewport={"width": 1280, "height": 900},
        )
        page = ctx.new_page()
        page.goto("https://www.facebook.com/")
        input(
            "Đăng nhập TÀI KHOẢN PHỤ trong cửa sổ trình duyệt, "
            "xong thì quay lại đây nhấn Enter..."
        )
        ctx.storage_state(path=str(C.STATE_FILE))
        browser.close()
    print(f"Đã lưu phiên: {C.STATE_FILE}")


if __name__ == "__main__":
    main()
