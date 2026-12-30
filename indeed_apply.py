import argparse
import asyncio
import json
import re
from pathlib import Path
from urllib.parse import quote_plus

from playwright.async_api import Page, async_playwright

from ai_responder import answer_screening_questions

PROFILE_DIR = Path(__file__).parent / "indeed_browser_profile"
APPLIED_LOG = Path(__file__).parent / "indeed_applied_jobs.json"

SKIP_KEYWORDS = [
    "support", "bpo", "voice", "sales", "business development", "tester",
    "testing", "qa", "trainee", "customer", "collections", "desktop",
    "service desk", "recruiter", "telecaller", "airport",
]


def is_relevant_job(title: str) -> bool:
    t = title.lower()
    return not any(re.search(rf"\b{re.escape(kw)}\b", t) for kw in SKIP_KEYWORDS)


def load_applied_ids() -> set[str]:
    if APPLIED_LOG.exists():
        try:
            return set(json.loads(APPLIED_LOG.read_text(encoding="utf-8")))
        except Exception:
            return set()
    return set()


def save_applied_ids(applied: set[str]) -> None:
    APPLIED_LOG.write_text(json.dumps(sorted(applied), indent=2), encoding="utf-8")


async def handle_indeed_apply_flow(page: Page, job_title: str, company: str) -> bool:
    """
    Walks through Indeed's multi-step Easy Apply flow:
    - Answers screening questions (radio, checkbox, select, text/textarea) using gpt-4o-mini
    - Clicks Continue / Review your application / Submit your application
    """
    for step in range(12):
        await asyncio.sleep(1.5)

        # Check if submitted
        if await page.locator("text=/application has been submitted|you've applied/i").count() > 0:
            return True

        # 1. Submit button
        submit_btn = page.locator("button:has-text('Submit your application')").first
        if await submit_btn.count() > 0 and await submit_btn.is_visible():
            await submit_btn.click()
            await asyncio.sleep(2)
            return True

        # 2. Answer any visible screening questions on this step
        questions_payload = []
        field_actions = []

        # Text / number inputs & textareas
        inputs = page.locator("input[type='text']:visible, input[type='number']:visible, textarea:visible")
        for i in range(await inputs.count()):
            inp = inputs.nth(i)
            val_now = (await inp.input_value()).strip()
            if val_now:
                continue
            qid = f"text_{i}"
            inp_id = await inp.get_attribute("id")
            label = ""
            if inp_id:
                lbl = page.locator(f"label[for='{inp_id}']").first
                if await lbl.count() > 0:
                    label = (await lbl.inner_text()).strip()
            if not label:
                label = (await inp.get_attribute("aria-label")) or (await inp.get_attribute("placeholder")) or f"Question {i+1}"
            questions_payload.append({"id": qid, "question": label, "type": "text", "options": []})
            field_actions.append((qid, "text", inp))

        # Select dropdowns
        selects = page.locator("select:visible")
        for i in range(await selects.count()):
            sel = selects.nth(i)
            qid = f"select_{i}"
            opts = [o.strip() for o in await sel.locator("option").all_inner_texts() if o.strip() and "select" not in o.lower()]
            if not opts:
                continue
            sel_id = await sel.get_attribute("id")
            label = ""
            if sel_id:
                lbl = page.locator(f"label[for='{sel_id}']").first
                if await lbl.count() > 0:
                    label = (await lbl.inner_text()).strip()
            questions_payload.append({"id": qid, "question": label or f"Dropdown {i+1}", "type": "select", "options": opts})
            field_actions.append((qid, "select", sel))

        # Radio groups (by name)
        radios = page.locator("fieldset:has(input[type='radio'])")
        for i in range(await radios.count()):
            fs = radios.nth(i)
            if not await fs.is_visible():
                continue
            qid = f"radio_{i}"
            legend = fs.locator("legend").first
            q_text = (await legend.inner_text()).strip() if await legend.count() > 0 else f"Radio {i+1}"
            r_inputs = fs.locator("input[type='radio']")
            opts = []
            for j in range(await r_inputs.count()):
                r = r_inputs.nth(j)
                val = (await r.get_attribute("value")) or await r.evaluate("el => el.parentElement?.innerText || ''")
                if val:
                    opts.append(val.strip())
            if opts:
                questions_payload.append({"id": qid, "question": q_text, "type": "radio", "options": opts})
                field_actions.append((qid, "radio", r_inputs))

        # Checkbox groups
        cboxes = page.locator("fieldset:has(input[type='checkbox'])")
        for i in range(await cboxes.count()):
            fs = cboxes.nth(i)
            if not await fs.is_visible():
                continue
            qid = f"cb_{i}"
            legend = fs.locator("legend").first
            q_text = (await legend.inner_text()).strip() if await legend.count() > 0 else f"Checkbox {i+1}"
            c_inputs = fs.locator("input[type='checkbox']")
            opts = []
            for j in range(await c_inputs.count()):
                c = c_inputs.nth(j)
                val = (await c.get_attribute("value")) or await c.evaluate("el => el.parentElement?.innerText || ''")
                if val:
                    opts.append(val.strip())
            if opts:
                questions_payload.append({"id": qid, "question": q_text, "type": "checkbox", "options": opts})
                field_actions.append((qid, "checkbox", c_inputs))

        if questions_payload:
            answers = await asyncio.to_thread(answer_screening_questions, questions_payload, job_title, company)
            print(f"  -> [{job_title} | Step {step+1}] AI answers: {answers}")
            for qid, ftype, loc in field_actions:
                ans = answers.get(qid, "")
                if not ans:
                    continue
                if ftype == "text":
                    await loc.fill(ans)
                elif ftype == "select":
                    try:
                        await loc.select_option(label=ans)
                    except Exception:
                        await loc.select_option(index=1)
                elif ftype == "radio":
                    for j in range(await loc.count()):
                        r = loc.nth(j)
                        val = ((await r.get_attribute("value")) or await r.evaluate("el => el.parentElement?.innerText || ''")).strip()
                        if ans.lower() in val.lower() or val.lower() in ans.lower():
                            await r.evaluate("el => el.click()")
                            break
                elif ftype == "checkbox":
                    for j in range(await loc.count()):
                        c = loc.nth(j)
                        val = ((await c.get_attribute("value")) or await c.evaluate("el => el.parentElement?.innerText || ''")).strip()
                        if val.lower() in ans.lower() or ans.lower() in val.lower():
                            await c.evaluate("el => el.click()")

        # 3. Click Continue / Review
        cont_btn = page.locator("button:has-text('Continue'), button:has-text('Review your application')").first
        if await cont_btn.count() > 0 and await cont_btn.is_visible():
            await cont_btn.click()
        else:
            break

    return False


async def run(query: str = "AI Engineer", location: str = "India", max_apps: int = 15) -> None:
    applied_ids = load_applied_ids()
    applied_count = 0
    search_url = f"https://in.indeed.com/jobs?q={quote_plus(query)}&l={quote_plus(location)}"

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=False,
            viewport={"width": 1280, "height": 850},
        )
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(search_url, wait_until="domcontentloaded")
        await asyncio.sleep(3)

        if "auth" in page.url.lower() or "login" in page.url.lower():
            input("\n[ACTION REQUIRED] Please log in to Indeed in the browser, then press Enter here...")
            await page.goto(search_url, wait_until="domcontentloaded")
            await asyncio.sleep(3)

        cards = page.locator("li:has(a[data-jk])")
        total = await cards.count()
        if total == 0:
            input("\n[ACTION REQUIRED] Indeed may be showing a CAPTCHA / verification. Complete it in the browser, then press Enter here...")
            await asyncio.sleep(2)
            cards = page.locator("li:has(a[data-jk])")
            total = await cards.count()
        print(f"Found {total} Indeed job cards for '{query}' in '{location}'.")

        for idx in range(total):
            if applied_count >= max_apps:
                break

            card = cards.nth(idx)
            link = card.locator("a[data-jk], h2.jobTitle a").first
            if await link.count() == 0 or not await link.is_visible():
                continue
            job_id = (await link.get_attribute("data-jk")) or f"indeed_{idx}"
            if job_id in applied_ids:
                continue

            job_title = (await link.inner_text()).strip()
            if not is_relevant_job(job_title):
                print(f"  [SKIP-TITLE] {job_title}")
                continue

            await link.click()
            await asyncio.sleep(2.0)

            # Check Apply button in main page (can be <button> or <a>)
            apply_btn = page.locator(
                "#indeedApplyButton, a:has-text('Apply with Indeed'), button:has-text('Apply with Indeed'), button:has-text('Apply now')"
            ).first
            if await apply_btn.count() == 0 or not await apply_btn.is_visible():
                print(f"  [SKIP] {job_title} (external / company site or already applied)")
                continue

            print(f"\nApplying to: {job_title} (jk={job_id})")
            async with context.expect_page() as new_page_info:
                await apply_btn.click()
            apply_page = await new_page_info.value
            await apply_page.wait_for_load_state("domcontentloaded")

            try:
                ok = await handle_indeed_apply_flow(apply_page, job_title, "")
                if ok:
                    applied_ids.add(job_id)
                    save_applied_ids(applied_ids)
                    applied_count += 1
                    print(f"  [APPLIED #{applied_count}] {job_title}")
            finally:
                if not apply_page.is_closed():
                    await apply_page.close()

        print(f"\nDone. Applied to {applied_count} Indeed jobs.")
        await context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Indeed Easy Apply Automation with gpt-4o-mini")
    parser.add_argument("--query", default="AI Engineer", help="Job search query")
    parser.add_argument("--location", default="India", help="Job location")
    parser.add_argument("--max", type=int, default=15, help="Max jobs to apply to")
    args = parser.parse_args()
    asyncio.run(run(query=args.query, location=args.location, max_apps=args.max))
