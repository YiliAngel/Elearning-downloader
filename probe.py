"""
探测脚本：开浏览器 → 你手动登录 + 导航到 A04 第一个学生 → 回车 → 打印 DOM 关键信息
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
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(START_URL)

        print("\n" + "=" * 70)
        print("第 1 步：在浏览器里完成 SSO 登录")
        print("第 2 步：进入 A04 的 grading 页面，打开第一个学生的 submission")
        print("第 3 步：确认你看到了学生的名字、提交的文件、以及右侧 → 箭头")
        print("第 4 步：回到这个终端，按回车")
        print("=" * 70 + "\n")
        input("准备好后按回车继续...")

        active = page  # 用当前 page；如果 Bb 在新 tab 打开 grading，下面会兜底
        for pp in ctx.pages:
            if "grade" in pp.url.lower() or "attempt" in pp.url.lower() or "submission" in pp.url.lower():
                active = pp
                break

        print(f"\n[INFO] 探测的 URL: {active.url}\n")

        # 把整个 main frame + 所有 iframe 的关键信息 dump 出来
        report = active.evaluate("""
        () => {
          const out = { mainTitle: document.title, url: location.href, frames: [] };

          function summarizeDoc(doc, label) {
            const info = { label, snippets: [] };
            // 抓所有可能含名字的元素
            const nameCandidates = doc.querySelectorAll('h1, h2, h3, [class*="name" i], [class*="student" i], [class*="learner" i], [data-testid*="name" i]');
            info.nameCandidates = Array.from(nameCandidates).slice(0, 20).map(el => ({
              tag: el.tagName,
              cls: el.className?.toString?.().slice(0, 100),
              testid: el.getAttribute('data-testid'),
              text: (el.textContent || '').trim().slice(0, 120),
            }));
            // 抓所有看起来是文件下载的 link
            const fileLinks = doc.querySelectorAll('a[href*="download"], a[href*="bbcswebdav"], a[href*="attachment"], a[download], [class*="attachment" i] a, [class*="file" i] a');
            info.fileLinks = Array.from(fileLinks).slice(0, 30).map(el => ({
              tag: el.tagName,
              href: el.href?.slice(0, 200),
              text: (el.textContent || '').trim().slice(0, 120),
              cls: el.className?.toString?.().slice(0, 100),
            }));
            // 抓 next/prev 箭头按钮
            const navBtns = doc.querySelectorAll('button, [role="button"], a');
            info.navCandidates = Array.from(navBtns).filter(el => {
              const t = (el.textContent || '').trim().toLowerCase();
              const aria = (el.getAttribute('aria-label') || '').toLowerCase();
              const title = (el.getAttribute('title') || '').toLowerCase();
              return /next|prev|forward|back|→|←/.test(t + aria + title) || /chevron|arrow/i.test(el.className?.toString?.() || '');
            }).slice(0, 20).map(el => ({
              tag: el.tagName,
              cls: el.className?.toString?.().slice(0, 100),
              aria: el.getAttribute('aria-label'),
              title: el.getAttribute('title'),
              testid: el.getAttribute('data-testid'),
              text: (el.textContent || '').trim().slice(0, 80),
            }));
            return info;
          }

          out.frames.push(summarizeDoc(document, 'main'));
          document.querySelectorAll('iframe').forEach((f, i) => {
            try {
              if (f.contentDocument) out.frames.push(summarizeDoc(f.contentDocument, `iframe[${i}] src=${f.src?.slice(0,120)}`));
              else out.frames.push({ label: `iframe[${i}] (cross-origin) src=${f.src?.slice(0,120)}`, crossOrigin: true });
            } catch (e) {
              out.frames.push({ label: `iframe[${i}] (error: ${e.message}) src=${f.src?.slice(0,120)}` });
            }
          });
          return out;
        }
        """)

        import json
        out_path = Path(__file__).parent / "probe_report.json"
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False))
        print(f"[OK] 探测结果已写入: {out_path}")
        print("\n请把 probe_report.json 的内容发给我。\n")

        # 也截一张图，方便我看 UI
        screenshot_path = Path(__file__).parent / "probe_screenshot.png"
        active.screenshot(path=str(screenshot_path), full_page=True)
        print(f"[OK] 截图已保存: {screenshot_path}（也发给我）\n")

        input("看完后按回车关闭浏览器（或直接 Ctrl+C 也行，登录状态都会保存）...")
        ctx.close()


if __name__ == "__main__":
    main()
