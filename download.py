"""
Bb Submissions Downloader
- 遍历 Needs Grading 队列里所有学生（可能跨多个作业）
- 自动检测作业名变化，每个作业建一个 ~/Desktop/{作业名}/ 文件夹
- 命名: {学生名}.{ext}，多文件: {学生名}_1.{ext}, {学生名}_2.{ext}
- 多次提交（Attempt X of Y, X != Y）: 跳过 + 记录到 skipped.txt
- 中断后可重跑：日志是追加，文件夹按作业分自动归类
"""
import re
import time
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

USER_DATA = Path(__file__).parent / "browser_data"
DESKTOP = Path.home() / "Desktop"
LOG_DIR = Path(__file__).parent
START_URL = "https://elearning.utdallas.edu/"  # 改成你学校 eLearning 的 URL

# 测试用：只跑前 N 个；正式跑设为 None
MAX_STUDENTS = None


def safe_name(s: str) -> str:
    s = re.sub(r'[/\\:*?"<>|]', "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def find_grading_frame(ctx, retries: int = 20, delay_ms: int = 500):
    """按内容找 Bb grading frame：哪个 frame 里有 'Grade Next Item' 链接就是它"""
    for attempt in range(retries):
        for pg in ctx.pages:
            for f in pg.frames:
                try:
                    if f.locator("a[title='Grade Next Item'], a[title='Grade Previous Item']").count() > 0:
                        return f, pg
                except Exception:
                    continue
        if attempt < retries - 1:
            ctx.pages[0].wait_for_timeout(delay_ms)
    return None, None


def parse_student(frame):
    """从 H3 抠出 (学生名, 当前 attempt, 总 attempt 数)"""
    h3s = frame.locator("h3").all()
    raw = None
    for h in h3s:
        try:
            t = h.text_content(timeout=2000)
            if t and "Attempt" in t and "of" in t:
                raw = t
                break
        except PWTimeout:
            continue
    if raw is None:
        raise RuntimeError("找不到含 (Attempt X of Y) 的 H3")

    text = re.sub(r"\s+", " ", raw).strip()
    # 用非贪婪匹配 (Attempt X of Y) 之前的任意字符（兼容学生名字和小组名 "Team 7"）
    m = re.search(r"(.+?)\s*\(Attempt\s+(\d+)\s+of\s+(\d+)\)", text)
    if not m:
        raise RuntimeError(f"H3 文本格式不识别: {text[:200]}")

    name = m.group(1).strip()
    words = name.split()
    if len(words) >= 2 and len(words) % 2 == 0:
        half = len(words) // 2
        if words[:half] == words[half:]:
            words = words[:half]
    return " ".join(words), int(m.group(2)), int(m.group(3))


def parse_assignment_name(frame):
    """从 H1 'Grade Assignment: XXX' 里抠作业名"""
    try:
        h1s = frame.locator("h1").all()
        for h in h1s:
            try:
                t = h.text_content(timeout=2000)
                if t and "Grade Assignment" in t:
                    m = re.search(r"Grade Assignment\s*:\s*(.+)", t)
                    if m:
                        return safe_name(m.group(1).strip())
            except Exception:
                continue
    except Exception:
        pass
    return None


def parse_pager(frame):
    try:
        text = frame.locator(".students-pager").first.text_content(timeout=5000)
    except PWTimeout:
        return None, None
    m = re.search(r"Viewing\s+(\d+)\s+of\s+(\d+)", text or "")
    if not m:
        return None, None
    return int(m.group(1)), int(m.group(2))


def filename_from_href(href: str) -> str:
    qs = parse_qs(urlparse(href).query)
    return qs.get("fileName", ["unknown.bin"])[0]


def download_attachments(ctx, frame, student_name: str, output_dir: Path):
    hrefs = frame.evaluate(
        "() => Array.from(document.querySelectorAll('a.dwnldBtn')).map(a => a.href)"
    )
    hrefs = [h for h in hrefs if h]
    if not hrefs:
        return [], "no_attachments"

    saved = []
    base = safe_name(student_name)
    multi = len(hrefs) > 1
    for i, url in enumerate(hrefs, 1):
        original = filename_from_href(url)
        ext = Path(original).suffix or ".bin"
        suffix = f"_{i}" if multi else ""
        target = output_dir / f"{base}{suffix}{ext}"
        try:
            resp = ctx.request.get(url, timeout=60000)
            if not resp.ok:
                print(f"    [WARN] HTTP {resp.status} 下载失败: {original}")
                continue
            target.write_bytes(resp.body())
            saved.append(target.name)
        except Exception as e:
            print(f"    [WARN] 下载异常: {original} -> {e}")
    return saved, "ok" if saved else "all_failed"


def dismiss_any_modal(ctx):
    """关闭可能弹出的 Bb 模态框（未保存评分提示等）"""
    for pg in ctx.pages:
        for f in pg.frames:
            for btn_text in ["Continue", "OK", "Ok", "Yes", "Cancel"]:
                try:
                    btns = f.locator(f"button:visible:has-text('{btn_text}'), input[type=button][value='{btn_text}']:visible")
                    if btns.count() > 0:
                        btns.first.click(timeout=1000)
                        return True
                except Exception:
                    pass
    return False


def wait_for_next_student(ctx, old_name: str, timeout_s: int = 60):
    """点 Next 后等学生切换"""
    deadline = time.time() + timeout_s
    last_dismiss = 0
    while time.time() < deadline:
        ctx.pages[0].wait_for_timeout(500)
        frame, _ = find_grading_frame(ctx, retries=1)
        if frame:
            try:
                new_name, _, _ = parse_student(frame)
                if new_name and new_name != old_name:
                    return frame, new_name
            except Exception:
                pass
        if time.time() - last_dismiss > 3:
            dismiss_any_modal(ctx)
            last_dismiss = time.time()
    raise PWTimeout(f"等待下一个学生超时（仍然显示 {old_name}）")


def main():
    skipped_log = LOG_DIR / "skipped.txt"
    success_log = LOG_DIR / "downloaded.txt"
    # 追加而非覆盖，方便续跑
    if not skipped_log.exists():
        skipped_log.write_text("# 需要手动处理的学生\n", encoding="utf-8")
    if not success_log.exists():
        success_log.write_text("# 已成功下载\n", encoding="utf-8")

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA),
            headless=False,
            accept_downloads=True,
            viewport={"width": 1400, "height": 900},
        )
        # 自动接受 JS 对话框
        for pg in ctx.pages:
            pg.on("dialog", lambda d: d.accept())
        ctx.on("page", lambda pg: pg.on("dialog", lambda d: d.accept()))

        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        if not page.url or page.url == "about:blank":
            try:
                page.goto(START_URL, timeout=15000)
            except Exception:
                pass

        print("\n" + "=" * 70)
        print("步骤：")
        print("  1. 浏览器里登录 + 导航到要开始处理的学生 grading 页面")
        print("  2. 回终端按回车，脚本从当前学生开始往后跑")
        print("  3. 跨作业时会自动新建 ~/Desktop/{作业名}/ 文件夹")
        print("=" * 70)
        if MAX_STUDENTS:
            print(f"  ⚠ 测试模式：只跑前 {MAX_STUDENTS} 个学生")
        print()
        input("准备好按回车: ")

        processed = 0
        current_assignment = None
        current_dir = None
        seen_in_assignment = set()

        while True:
            frame, host_page = find_grading_frame(ctx)
            if not frame:
                print("[ERR] 找不到 grading frame")
                for i, pg in enumerate(ctx.pages):
                    for j, fr in enumerate(pg.frames):
                        print(f"      Page[{i}].Frame[{j}]: {fr.url[:120]}")
                break

            try:
                name, attempt_idx, attempt_total = parse_student(frame)
                cur, total = parse_pager(frame)
                assignment = parse_assignment_name(frame) or "Unknown Assignment"
            except Exception as e:
                print(f"[ERR] 解析当前学生失败: {e}")
                break

            # 检测作业切换
            if assignment != current_assignment:
                current_assignment = assignment
                current_dir = DESKTOP / assignment
                current_dir.mkdir(exist_ok=True)
                seen_in_assignment.clear()
                print(f"\n>>> 作业: {assignment}")
                print(f">>> 文件夹: {current_dir}")

            if name in seen_in_assignment:
                print(f"[WARN] {name} 在本作业里已处理过，可能循环了，停止")
                break
            seen_in_assignment.add(name)

            tag = f"[{cur}/{total}]" if cur else "[?/?]"
            print(f"\n{tag} {name}  (Attempt {attempt_idx} of {attempt_total})")

            if attempt_idx != attempt_total:
                print(f"  [SKIP] 当前不是最后一次提交，跳过手动处理")
                with skipped_log.open("a", encoding="utf-8") as f:
                    f.write(f"{assignment}\t{name}\tAttempt {attempt_idx}/{attempt_total}\n")
            else:
                files, status = download_attachments(ctx, frame, name, current_dir)
                if status == "ok":
                    for fn in files:
                        print(f"  ↓ {fn}")
                    with success_log.open("a", encoding="utf-8") as f:
                        f.write(f"{assignment}\t{name}\t{', '.join(files)}\n")
                elif status == "no_attachments":
                    print(f"  [SKIP] 没找到附件")
                    with skipped_log.open("a", encoding="utf-8") as f:
                        f.write(f"{assignment}\t{name}\t未找到附件\n")
                else:
                    print(f"  [SKIP] 全部下载失败")
                    with skipped_log.open("a", encoding="utf-8") as f:
                        f.write(f"{assignment}\t{name}\t下载失败\n")

            processed += 1
            if MAX_STUDENTS and processed >= MAX_STUDENTS:
                print(f"\n=== 测试模式结束（处理了 {processed} 个）===")
                break
            if cur and total and cur >= total:
                print(f"\n=== 队列 {total} 个项目全部处理完毕 ===")
                break

            # 点 Next
            try:
                next_btn = frame.locator("a[title='Grade Next Item']").first
                next_btn.click(timeout=5000)
            except Exception as e:
                print(f"[ERR] 点 Next 失败: {e}")
                break

            try:
                _, new_name = wait_for_next_student(ctx, old_name=name)
            except PWTimeout:
                # 给一个手动救场的机会
                print(f"[!] 自动等待超时。请在浏览器里手动点一下右箭头切到下一个学生")
                resp = input("    切好后按回车继续 / 输入 q 退出: ").strip().lower()
                if resp == "q":
                    break
                # 继续下一轮循环（会重新解析当前学生）

        print(f"\n下载记录: {success_log}")
        print(f"跳过记录: {skipped_log}")
        print(f"文件按作业存在 ~/Desktop/{{作业名}}/ 文件夹")
        input("\n按回车关闭浏览器...")
        ctx.close()


if __name__ == "__main__":
    main()
