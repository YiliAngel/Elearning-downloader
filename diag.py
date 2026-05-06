"""
诊断脚本：连上已开的 browser_data，打印所有 tab 和 frame 的 URL
"""
from pathlib import Path
from playwright.sync_api import sync_playwright

USER_DATA = Path(__file__).parent / "browser_data"
START_URL = "https://elearning.utdallas.edu/"  # 改成你学校 eLearning 的 URL


def main():
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA),
            headless=False,
            accept_downloads=True,
            viewport={"width": 1400, "height": 900},
        )
        if not ctx.pages:
            ctx.new_page().goto(START_URL)

        print("\n请在浏览器里导航到 A04 第一个学生的 grading 页面")
        input("准备好后回车: ")

        print("\n=== 所有 tab/window ===")
        for i, pg in enumerate(ctx.pages):
            print(f"\n[Page {i}] URL: {pg.url}")
            print(f"         Title: {pg.title()}")
            for j, fr in enumerate(pg.frames):
                marker = "  (main)" if fr == pg.main_frame else ""
                print(f"  Frame[{j}]{marker}: {fr.url}")

        print("\n=== 检查每个 frame 里有没有 'Grade Next Item' 链接 ===")
        for i, pg in enumerate(ctx.pages):
            for j, fr in enumerate(pg.frames):
                try:
                    has_next = fr.locator("a[title='Grade Next Item']").count()
                    has_h3_attempt = fr.locator("h3").filter(has_text="Attempt").count()
                    if has_next or has_h3_attempt:
                        print(f"  Page[{i}].Frame[{j}]: next_btn={has_next}, attempt_h3={has_h3_attempt}")
                        print(f"    URL: {fr.url}")
                except Exception as e:
                    pass

        input("\n看完按回车关闭...")
        ctx.close()


if __name__ == "__main__":
    main()
