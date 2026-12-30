import argparse
import asyncio
import json
import re
from pathlib import Path
from typing import Any

from playwright.async_api import BrowserContext, Page, async_playwright

from ai_responder import answer_screening_questions

RECOMMENDED_URL = "https://www.naukri.com/mnjuser/recommendedjobs?src=gnbOpportunities"
PROFILE_DIR = Path(__file__).parent / "browser_profile"

SKIP_KEYWORDS = [
    "support", "bpo", "voice", "sales", "business development", "tester",
    "testing", "qa", "trainee", "customer", "collections", "desktop",
    "service desk", "chat process", "non-voice", "telecaller", "recruiter",
    "airport", "electrical", "mechanical", "civil",
]
INCLUDE_KEYWORDS = [
    "ai", "ml", "machine learning", "llm", "software", "developer",
    "engineer", "devops", "sre", "python", "backend", "full stack",
    "fullstack", "frontend", "react", "node", "cloud", "data scientist",
]


def is_relevant_job(title: str) -> bool:
    t = title.lower()
    if any(re.search(rf"\b{re.escape(kw)}\b", t) for kw in SKIP_KEYWORDS):
        return False
    return any(re.search(rf"\b{re.escape(kw)}\b", t) for kw in INCLUDE_KEYWORDS)


def load_applied_ids() -> set[str]:
    if APPLIED_LOG.exists():
        try:
            return set(json.loads(APPLIED_LOG.read_text(encoding="utf-8")))
        except Exception:
            return set()
    return set()


def save_applied_ids(applied: set[str]) -> None:
    APPLIED_LOG.write_text(json.dumps(sorted(applied), indent=2), encoding="utf-8")


async def extract_and_answer_modal(page: Page, job_title: str, company: str) -> bool:
    drawer = page.locator(".chatbot_DrawerContentWrapper").first
    if await drawer.count() == 0 or not await drawer.is_visible():
        return False

    print(f"  -> Screening chatbot detected for: {job_title}")
    last_question = ""

    for step in range(10):
        if await drawer.count() == 0 or not await drawer.is_visible():
            print(f"  -> [{job_title}] Chatbot closed (submitted).")
            return True

        bot_msgs = drawer.locator(".botItem .botMsg")
        if await bot_msgs.count() == 0:
            break
        question_text = (await bot_msgs.last.inner_text()).strip()
        if not question_text or question_text == last_question:
            await asyncio.sleep(0.8)
            continue
        last_question = question_text

        radios = drawer.locator(".ssrc__radio-btn-container input.ssrc__radio, input[type='radio']")
        checkboxes = drawer.locator("input[type='checkbox']")
        text_area = drawer.locator("div.textArea[contenteditable='true']").first

        if await radios.count() > 0 and await radios.first.is_visible():
            options = []
            for i in range(await radios.count()):
                val = await radios.nth(i).get_attribute("value") or ""
                if val:
                    options.append(val.strip())

            answers = await asyncio.to_thread(
                answer_screening_questions,
                [{"id": "q", "question": question_text, "type": "radio", "options": options}],
                job_title,
                company,
            )
            ans = answers.get("q", "")
            print(f"  -> [{job_title} | Step {step+1}] Q: {question_text[:60]}... | A: {ans}")

            matched = False
            for i in range(await radios.count()):
                r = radios.nth(i)
                val = ((await r.get_attribute("value")) or "").strip()
                if ans.lower() == val.lower() or ans.lower() in val.lower() or val.lower() in ans.lower():
                    await r.evaluate("el => el.click()")
                    matched = True
                    break
            if not matched and await radios.count() > 0:
                await radios.first.evaluate("el => el.click()")

        elif await checkboxes.count() > 0:
            options = []
            for i in range(await checkboxes.count()):
                cb = checkboxes.nth(i)
                val = (await cb.get_attribute("value")) or await cb.evaluate("el => el.parentElement?.innerText || ''")
                if val:
                    options.append(val.strip())

            answers = await asyncio.to_thread(
                answer_screening_questions,
                [{"id": "q", "question": question_text, "type": "checkbox", "options": options}],
                job_title,
                company,
            )
            ans = answers.get("q", "")
            print(f"  -> [{job_title} | Step {step+1}] Q: {question_text[:60]}... | A: {ans}")

            matched = False
            for i in range(await checkboxes.count()):
                cb = checkboxes.nth(i)
                val = ((await cb.get_attribute("value")) or await cb.evaluate("el => el.parentElement?.innerText || ''")).strip()
                if val.lower() in ans.lower() or ans.lower() in val.lower():
                    await cb.evaluate("el => el.click()")
                    matched = True
            if not matched and await checkboxes.count() > 0:
                await checkboxes.first.evaluate("el => el.click()")

        elif await text_area.count() > 0 and await text_area.is_visible():
            answers = await asyncio.to_thread(
                answer_screening_questions,
                [{"id": "q", "question": question_text, "type": "text", "options": []}],
                job_title,
                company,
            )
            ans = answers.get("q", "") or "N/A"
            print(f"  -> [{job_title} | Step {step+1}] Q: {question_text[:60]}... | A: {ans}")
            await text_area.click()
            await text_area.fill(ans)
        else:
            break

        save_btn = drawer.locator(".sendMsg").first
        if await save_btn.count() > 0 and await save_btn.is_visible():
            await save_btn.click()
            await asyncio.sleep(1.2)
        else:
            break

    return True


async def apply_worker(
    sem: asyncio.Semaphore,
    context: BrowserContext,
    job: dict[str, str],
    applied_ids: set[str],
    lock: asyncio.Lock,
    counter: dict[str, int],
    max_apps: int,
) -> None:
    async with sem:
        if counter["applied"] >= max_apps:
            return

        job_id = job["id"]
        job_title = job["title"]
        company = job["company"]
        url = job["url"]

        job_page = await context.new_page()
        try:
            await job_page.goto(url, wait_until="domcontentloaded", timeout=25000)
            await asyncio.sleep(1.5)

            apply_btn = job_page.locator("button#apply-button, button:has-text('Apply')").first
            if await apply_btn.count() == 0 or not await apply_btn.is_visible():
                print(f"  [SKIP] {job_title} (no Apply button)")
                return

            btn_text = (await apply_btn.inner_text()).strip().lower()
            if "company site" in btn_text or "external" in btn_text:
                print(f"  [SKIP] {job_title} (Apply on company site)")
                return
            if "applied" in btn_text or await job_page.locator("text=/already applied/i").count() > 0:
                print(f"  [SKIP] {job_title} (already applied)")
                return

            await apply_btn.click()
            await asyncio.sleep(1.8)

            if await job_page.locator("text=/you've already applied|already applied/i").count() > 0:
                print(f"  [SKIP] {job_title} (already applied)")
                return

            had_modal = await extract_and_answer_modal(job_page, job_title, company)
            if had_modal:
                await asyncio.sleep(4.5)

            try:
                await job_page.wait_for_selector(
                    "text=/Applied to \"|successfully applied|you have applied|already applied|application sent/i",
                    timeout=8000,
                )
            except Exception:
                pass

            if await job_page.locator("text=/you've already applied|already applied/i").count() > 0:
                print(f"  [SKIP] {job_title} (already applied)")
                return

            confirmed = (
                "saveapply" in job_page.url.lower()
                or await job_page.locator("text=/Applied to \"|successfully applied|you have applied|application sent/i").count() > 0
                or await job_page.locator("button:has-text('Applied')").count() > 0
            )
            if not confirmed:
                print(f"  [INCOMPLETE] {job_title} (chatbot/form did not confirm submission)")
                return

            async with lock:
                if counter["applied"] < max_apps:
                    counter["applied"] += 1
                    print(f"  [APPLIED #{counter['applied']}] {job_title} @ {company}")
        except Exception as exc:
            print(f"  [ERR] {job_title}: {exc}")
        finally:
            if not job_page.is_closed():
                await job_page.close()


async def run(max_apps: int = 25, workers: int = 3, dry_run: bool = False) -> None:
    applied_ids: set[str] = set()
    lock = asyncio.Lock()
    counter = {"applied": 0}
    sem = asyncio.Semaphore(workers)

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=False,
            viewport={"width": 1280, "height": 850},
        )
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(RECOMMENDED_URL, wait_until="domcontentloaded")
        await asyncio.sleep(2.5)

        if "login" in page.url.lower():
            input("\n[ACTION REQUIRED] Please log in to Naukri in the browser, then press Enter here...")
            if "recommendedjobs" not in page.url.lower():
                await page.goto(RECOMMENDED_URL, wait_until="domcontentloaded")
                await asyncio.sleep(2.5)

        tabs = ["Applies", "Handpicked for you", "Profile", "Preferences", "You might like"]
        jobs_to_apply: list[dict[str, str]] = []
        seen_ids: set[str] = set()

        for tab_name in tabs:
            tab_loc = page.locator(f"text=/^{re.escape(tab_name)}\\s*\\(/i").first
            if await tab_loc.count() > 0 and await tab_loc.is_visible():
                print(f"\n=== Scanning tab: {tab_name} ===")
                await tab_loc.click()
                await asyncio.sleep(2)
            else:
                print(f"\n=== Tab not found: {tab_name} ===")
                continue

            await page.wait_for_selector("article.jobTuple, .srp-jobtuple-wrapper, [data-job-id]", timeout=20000)
            for _ in range(3):
                await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await asyncio.sleep(1.0)
            cards = page.locator("article.jobTuple, .srp-jobtuple-wrapper, [data-job-id]")
            total = await cards.count()

            for idx in range(total):
                card = cards.nth(idx)
                job_id = (await card.get_attribute("data-job-id")) or f"{tab_name}_{idx}"
                if job_id in seen_ids:
                    continue
                seen_ids.add(job_id)

                title_el = card.locator("a.title, .title a, a[class*='title']").first
                if await title_el.count() == 0:
                    continue
                job_title = (await title_el.inner_text()).strip()
                href = (await title_el.get_attribute("href")) or ""
                if not href:
                    continue
                if href.startswith("/"):
                    href = f"https://www.naukri.com{href}"

                comp_el = card.locator("a.subTitle, .comp-name").first
                company = (await comp_el.inner_text()).strip() if await comp_el.count() > 0 else ""

                if not is_relevant_job(job_title):
                    print(f"  [SKIP-TITLE] {job_title}")
                    continue

                jobs_to_apply.append({"id": job_id, "title": job_title, "company": company, "url": href})

        print(f"\nQueued {len(jobs_to_apply)} relevant jobs. Running with {workers} parallel workers...")
        if dry_run:
            for j in jobs_to_apply[:max_apps]:
                print(f"  [DRY-RUN] {j['title']} @ {j['company']}")
        else:
            tasks = [
                apply_worker(sem, context, job, applied_ids, lock, counter, max_apps)
                for job in jobs_to_apply[: max_apps * 2]
            ]
            await asyncio.gather(*tasks)

        print(f"\nDone. Applied to {counter['applied']} jobs.")
        await context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Naukri Recommended Jobs Auto-Apply (3x Parallel)")
    parser.add_argument("--max", type=int, default=25, help="Max jobs to apply to in this run")
    parser.add_argument("--workers", type=int, default=3, help="Number of parallel browser tabs")
    parser.add_argument("--dry-run", action="store_true", help="List relevant jobs without applying")
    args = parser.parse_args()
    asyncio.run(run(max_apps=args.max, workers=args.workers, dry_run=args.dry_run))
