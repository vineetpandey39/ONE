"""Account-bound Google Play Books pilot checkpoints and preflight."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import os
import re
from urllib.parse import urlsplit
from zipfile import ZipFile

from openjarvis.tools.kdp_print_checkpoint import digest

CDP = "http://127.0.0.1:9332"
WORKFLOW = "google_play_books"
PHASE = "pilot_preflight"
IST = timezone(timedelta(hours=5, minutes=30))
PROFILE = Path.home() / ".lao" / "browser-sessions" / "google-play-books"


class LoginRequired(Exception):
    pass


def browser_allowed(agent):
    capabilities = (agent or {}).get("capabilities") or {}
    return ("play.google.com" in capabilities.get("allowed_hosts", ())
            and WORKFLOW in capabilities.get("tools", ()))


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def require_account(url, account):
    parsed = urlsplit(url)
    if parsed.hostname == "accounts.google.com":
        raise LoginRequired("Sign into the dedicated Google Play Books profile")
    if (parsed.scheme, parsed.netloc, parsed.path.rstrip("/")) != (
        "https", "play.google.com", f"/books/publish/a/{account}"
    ):
        raise PermissionError("Expected the exact Google Partner Center account")


def ensure_session(owner_lookup):
    import socket
    import subprocess
    import time

    owner = owner_lookup(CDP)
    if owner:
        return require_profile(owner)
    chrome = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    with socket.socket() as sock:
        if not sock.connect_ex(("127.0.0.1", 9332)) or not chrome.is_file() or not (PROFILE / "Local State").is_file():
            raise PermissionError("Google Books session not safe to reopen")
    subprocess.Popen([str(chrome), "--remote-debugging-port=9332", f"--user-data-dir={PROFILE}",
                      "--no-first-run", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(10):
        time.sleep(1)
        owner = owner_lookup(CDP)
        if owner:
            break
    require_profile(owner)


def require_profile(owner):
    if not owner or Path(owner).resolve() != PROFILE.resolve():
        raise PermissionError("Port 9332 Chrome ownership could not be bound to the Google Play Books profile")


def select_status(groups, asin):
    rows = [row for group in groups for row in group if row.get("asins") == [asin]
            and row.get("cardBound") is True and asin in row.get("text", "")]
    if len(rows) != 1:
        return None
    return {"Enroll in KDP Select": False, "Manage KDP Select": True}.get(rows[0].get("control"))


def require_nonexclusive(groups, asin):
    status = select_status(groups, asin)
    if status is not False:
        raise PermissionError("KDP Select is active" if status else "Exact KDP Select status is unknown")


def require_approval(action, task):
    fields = ("account", "ebook_asin", "title", "run_dir")
    if (not action or action.status != "approved" or action.action_type != "google_play_ebook_release"
            or (task.get("release_id") and action.id != task["release_id"])
            or datetime.fromisoformat(action.expires_at) <= datetime.now(timezone.utc)
            or any(action.payload.get(key) != task[key] for key in fields)
            or action.payload.get("distribution_rights_confirmed") is not True
            or not re.fullmatch(r"[A-Z]{3}", str(action.payload.get("currency") or ""))
            or not re.fullmatch(r"WORLD|[A-Z]{2}(?:,[A-Z]{2})*", str(action.payload.get("territories") or ""))
            or not re.fullmatch(r"(?:0|[1-9][0-9]*)\.[0-9]{2}", str(action.payload.get("price") or ""))
            or action.payload["price"] == "0.00"):
        raise PermissionError("Exact Google ebook release, rights, price and territories require owner approval")
    if task.get("release_id"):
        package = read(Path(task["run_dir"]) / "distribution" / "release.json")
        if not package.get("sha256") or package["sha256"] != action.payload.get("sha256"):
            raise PermissionError("Release hashes do not match approved files")


def preflight_files(task):
    from openjarvis.tools.kdp_manuscript_qc import assert_clean_manuscript

    root = Path(task["run_dir"]).resolve()
    state = read(root / "kdp_publish_state.json")
    if (state.get("asin"), state.get("title")) != (task["ebook_asin"], task["title"]):
        raise ValueError("The saved KDP listing belongs to another title")
    evidence = Path(task["select_evidence"])
    if (datetime.fromtimestamp(evidence.stat().st_mtime, IST).date().isoformat() != task["business_date"]
            or digest(evidence) != task["select_sha256"]):
        raise ValueError("Expected unchanged, current-day KDP Select evidence")
    groups = read(evidence)
    require_nonexclusive(groups, task["ebook_asin"])
    if not any(re.search(r"(?m)^Live\s*$", row["text"]) for group in groups for row in group
               if row.get("asins") == [task["ebook_asin"]] and row.get("cardBound") is True):
        raise ValueError("Exact KDP ebook has no verified Live listing")
    if task.get("release_id"):
        folder = root / "distribution"
        repair = read(folder / "release.json")
        files = [folder / "KDP_Book_Professional.epub", folder / "cover.jpg"]
        if repair.get("title") != task["title"]:
            raise ValueError("Wrong release title")
    else:
        repair = read(root / "format-repair" / "repair-evidence.json")
        files = [root / "KDP_Book_Professional.epub", root / "format-repair" / "cover.jpg"]
    if repair.get("asin") != task["ebook_asin"]:
        raise ValueError("Repair evidence belongs to another ebook")
    for path in files:
        if digest(path) != repair["sha256"].get(path.name):
            raise ValueError(f"Approved production artifact changed: {path.name}")
    with ZipFile(files[0]) as epub:
        if (epub.testzip() or epub.read("mimetype") != b"application/epub+zip"
                or not epub.read("META-INF/container.xml").strip()
                or not any(name.endswith(".opf") for name in epub.namelist())):
            raise ValueError("Invalid EPUB package")
    assert_clean_manuscript(files[0])
    return [{"path": str(path), "sha256": digest(path)} for path in files]


def catalogue_status(text, title):
    if "Loading\u2026" in text or "Loading..." in text:
        return "unreconciled"
    if re.search(r"Showing 0 of 0 matching books", text) and "No books match these filters" in text:
        return "empty"
    if any(line.strip().casefold() == title.casefold() for line in text.splitlines()):
        return "existing_title_requires_identifier"
    return "unreconciled"


def complete_catalogue(text, rows, title):
    """Only a fully enumerated, unfiltered catalogue can prove absence."""
    status = catalogue_status(text, title)
    if status != "unreconciled" or "Loading" in text:
        return status
    count = re.search(r"Showing (\d+) of (\d+) matching books", text)
    if not count or not rows or int(count[1]) != int(count[2]) or len(rows) != int(count[2]):
        return "unreconciled"
    normalize = lambda x: " ".join(x.casefold().split())
    if any(not row.strip() or normalize(title) in normalize(row) for row in rows):
        return "existing_title_requires_identifier"
    return "title_absent"


def catalogue_check(page, title):
    table = page.get_by_role("table", name="Book catalog", exact=True)
    table.wait_for(timeout=15000)
    if any(box.input_value().strip() for box in page.get_by_role("searchbox").all()):
        return "unreconciled"
    rows = [r.inner_text() for r in table.get_by_role("row").all() if r.get_by_role("cell").count()]
    return complete_catalogue(page.locator("body").inner_text(), rows, title)


def payment_profile_present(rows):
    """Google renders header and body in separate tables; inspect data cells."""
    return any(len(row) >= 5 and all(str(cell).strip() for cell in row[:5]) for row in rows)


def worldwide_territory_linked(rows):
    return any(len(row) == 3 and row[0].strip() == "WORLD" and row[1].strip() for row in rows)


def preflight_status(catalogue, payment_profile_row, account_ready, approved):
    if not account_ready:
        reason = ("Google Payment Center has no payment profile" if payment_profile_row is False
                  else "Google payment, bank, tax and territory readiness is unverified")
        return "awaiting_account_setup", reason
    if catalogue not in ("empty", "title_absent"):
        return "awaiting_catalogue_reconciliation", "Reconcile the existing Google identifier"
    if not approved:
        return "awaiting_approval", "Exact Google ebook approval is missing"
    return "ready_for_draft", "Google draft can be prepared under the exact release approval"


def store_url(google_id, url):
    parsed = urlsplit(url)
    from urllib.parse import parse_qs
    return bool(google_id and parsed.scheme == "https" and parsed.netloc == "play.google.com"
                and parsed.path == "/store/books/details"
                and parse_qs(parsed.query).get("id") == [google_id])


def publication_status(provider_status, google_id, url, exact_title_verified):
    if provider_status == "Live on Google Play" and exact_title_verified and store_url(google_id, url):
        return "live"
    if provider_status in {"Published", "In review", "Submitted", "Live on Google Play"}:
        return "review"
    return "unknown"


def probe(task, lease_dir):
    from playwright.sync_api import sync_playwright
    from openjarvis.one_agents.youtube_production import resource_lease
    from openjarvis.tools.kdp_browser_publisher import _cdp_profile_owner

    account = task["account"]
    home = f"https://play.google.com/books/publish/a/{account}"
    with resource_lease(lease_dir, f"google-play-books-{account}"):
        ensure_session(_cdp_profile_owner)
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(CDP, timeout=5000)
            if len(browser.contexts) != 1:
                raise PermissionError("The dedicated CDP session does not have exactly one context")
            page = browser.contexts[0].new_page()
            try:
                page.goto(home + "#list", wait_until="domcontentloaded", timeout=45000)
                require_account(page.url, account)
                page.get_by_text("Add book", exact=True).wait_for(timeout=10000)
                page.get_by_role("progressbar").wait_for(state="hidden", timeout=15000)
                page.get_by_role("table", name="Book catalog", exact=True).wait_for(timeout=10000)
                require_account(page.url, account)
                catalogue_text = page.locator("body").inner_text()
                catalog = catalogue_check(page, task["title"])
                review_pending = "account goes through a preliminary policy review" in catalogue_text
                page.get_by_text("Payment center", exact=True).click(timeout=8000)
                page.get_by_role("heading", name=re.compile(r"^Payment Profiles$", re.IGNORECASE)).wait_for(timeout=30000)
                require_account(page.url, account)
                page.get_by_role("progressbar").wait_for(state="hidden", timeout=15000)
                payment_rows = [row.get_by_role("cell").all_text_contents()
                                for row in page.get_by_role("row").all()]
                has_profile = payment_profile_present(payment_rows)
                worldwide_linked = worldwide_territory_linked(payment_rows)
                return {"account": account, "catalogue": catalog, "payment_profile_row": has_profile,
                        "worldwide_territory_linked": worldwide_linked,
                        "account_ready": False if review_pending or not (has_profile and worldwide_linked) else None}
            finally:
                page.close()


def checkpoint_path(data_dir, job_id):
    if not re.fullmatch(r"(?:imprimatur|googlebooks)-[a-f0-9]{12}", job_id):
        raise ValueError("Expected a Google publishing job ID")
    return Path(data_dir) / "google-play-books" / (job_id + ".json")


def write_checkpoint(path, result):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def draft_url(url, account):
    require_account(url, account)
    fragment = urlsplit(url).fragment
    if not re.fullmatch(r"book/[^/?#]+(?:/[^?#]*)?(?:\?.*)?", fragment) or fragment.startswith("book/create"):
        raise ValueError("Google has not returned a persistent book identifier")
    return url


def primary_genre(metadata):
    """Match the category label, never trust legacy generated BISAC codes."""
    category = metadata['categories_bisac'][0].split(' - ', 1)[-1].strip()
    if category == 'Computers / Enterprise Applications' and any(
        entry.split(' - ', 1)[-1].strip() == 'Computers / Security'
        for entry in metadata['categories_bisac'][1:]
    ):
        return 'Computers / Security / General'
    aliases = {'Computers / Artificial Intelligence': 'Computers / Artificial Intelligence / General',
               'Computers / System Administration / Windows':
               'Computers / System Administration / Windows Administration'}
    return aliases.get(category, category)


def require_same_draft(saved, candidate, account):
    draft_url(saved, account)
    draft_url(candidate, account)
    def identifier(url):
        return urlsplit(url).fragment.split('/', 2)[1].split(';', 1)[0]
    if identifier(saved) != identifier(candidate):
        raise ValueError('Resume navigation points to a different Google draft')
    return candidate


def uploaded_file_pattern(url, filename):
    identifier = urlsplit(url).fragment.split('/', 2)[1].split(';', 1)[0]
    renamed = identifier + Path(filename).suffix
    names = [filename, renamed]
    if Path(filename).suffix.lower() in {'.jpg', '.jpeg', '.png', '.tiff'}:
        names.append(identifier + '_frontcover' + Path(filename).suffix)
    return re.compile(r'^(?:' + '|'.join(map(re.escape, names)) + r')$')


def verify_live_listing(page, row, result):
    if result["provider_status"] != "Live on Google Play":
        return
    from urllib.parse import urljoin

    from urllib.parse import parse_qs

    # GGKEY identifies the partner draft, not its public storefront edition.
    content = require_same_draft(result["draft_url"], result["content_url"], result["account"])
    page.goto(content, wait_until="domcontentloaded", timeout=15000)
    require_same_draft(result["draft_url"], page.url, result["account"])
    page.get_by_role("link", name=re.compile("Google Play", re.I)).first.wait_for(timeout=10000)
    links = {urljoin(page.url, link.get_attribute("href") or "") for link in page.get_by_role("link").all()}
    matching = {url for url in links if public_store_id(url)}
    if len(matching) != 1:
        return
    target = matching.pop()
    identifier = parse_qs(urlsplit(target).query)["id"][0]
    public = page.context.new_page()
    try:
        response = public.goto(target, wait_until="domcontentloaded", timeout=15000)
        if not response or not response.ok or not store_url(identifier, public.url):
            return
        title = re.compile(r"^" + re.escape(result["title"]) + r"(?:$|: )")
        if public.get_by_role("heading", name=title, level=1).count() != 1:
            return
        result.update(status="live", account_ready=True, storefront_url=public.url,
                      storefront_id=identifier, storefront_source_url=content,
                      storefront_title_verified=True,
                      reason="Exact Google Partner Center listing and storefront title verified live")
    finally:
        public.close()


def public_store_id(url):
    from urllib.parse import parse_qs
    values = parse_qs(urlsplit(url).query).get("id", [])
    return (values[0] if len(values) == 1 and re.fullmatch(r"[A-Za-z0-9_-]+", values[0])
            and store_url(values[0], url) else None)


def observe_submission(receipt, data_dir, *, authorized):
    """Read an existing submission across days; never invoke upload or publish."""
    from playwright.sync_api import sync_playwright
    from openjarvis.one_agents.youtube_production import resource_lease
    from openjarvis.tools.kdp_browser_publisher import _cdp_profile_owner
    if not authorized:
        raise PermissionError("Google owner lacks its browser capability")
    lifecycle = {'transferred_to', 'handoff_completed', 'next_check_epoch', 'source_job_id', 'checkpoint'}
    result = {k: v for k, v in receipt.items() if not k.startswith('_') and k not in lifecycle}
    result.update(status="awaiting_publication_verification", exact_title_verified=False,
                  storefront_title_verified=False, observed_at=datetime.now(timezone.utc).isoformat(),
                  reason="Existing Google submission is not verified live")
    account = result['account']
    draft_url(result['draft_url'], account)
    identifier = urlsplit(result['draft_url']).fragment.split('/', 2)[1].split(';', 1)[0]
    with resource_lease(Path(data_dir) / 'resource-leases', f'google-play-books-{account}'):
        ensure_session(_cdp_profile_owner)
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(CDP, timeout=5000)
            if len(browser.contexts) != 1:
                raise PermissionError('Expected one dedicated Google context')
            page = browser.contexts[0].new_page()
            try:
                page.goto(f'https://play.google.com/books/publish/a/{account}#list', wait_until='domcontentloaded')
                require_account(page.url, account)
                table = page.get_by_role('table', name='Book catalog', exact=True)
                table.wait_for(timeout=15000)
                page.get_by_role('progressbar').wait_for(state='hidden', timeout=15000)
                require_account(page.url, account)
                row = table.get_by_role('row').filter(has_text=identifier)
                if row.count() != 1 or result['title'] not in row.inner_text():
                    raise ValueError('Exact submitted title is not in the Google catalogue')
                result.update(google_identifier=identifier, exact_title_verified=True)
                result['provider_status'] = row.get_by_role('cell').all_text_contents()[5].strip()
                for label in ('Pending account review', 'Live on Google Play'):
                    if row.get_by_role('link', name=label, exact=True).count() == 1:
                        result['provider_status'] = label
                if result['provider_status'] == 'Pending account review':
                    result.update(status='awaiting_account_review', account_ready=False,
                                  reason='Book submitted; Google preliminary publisher-account review is pending')
                verify_live_listing(page, row, result)
                return result
            except LoginRequired:
                result.update(status='awaiting_login', reason='Google session requires owner login; submission preserved')
                return result
            finally:
                page.close()


def prepare_google_draft(task, result, path, approval, lease_dir):
    from playwright.sync_api import sync_playwright
    from openjarvis.one_agents.youtube_production import resource_lease
    from openjarvis.tools.kdp_browser_publisher import _cdp_profile_owner

    require_approval(approval, task)
    metadata_path = Path(task['run_dir']) / 'kdp_metadata.json'
    metadata = read(metadata_path)
    state = read(Path(task['run_dir']) / 'kdp_publish_state.json')
    if metadata.get('title') != task['title'] or digest(metadata_path) != state['checksums']['metadata']:
        raise ValueError('Google metadata must match the existing approved KDP packet')
    if result.get('content_url'):
        require_same_draft(result['draft_url'], result['content_url'], task['account'])
    with resource_lease(lease_dir, f"google-play-books-{task['account']}"):
        require_profile(_cdp_profile_owner(CDP))
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(CDP, timeout=5000)
            if len(browser.contexts) != 1:
                raise PermissionError("Expected one dedicated Google context")
            prefix = (result.get('draft_url') or '').split('/info/', 1)[0]
            active = next((p for p in reversed(browser.contexts[0].pages) if prefix and p.url.startswith(prefix + '/')), None)
            if active:
                uploading = 'Upload content and cover' in active.locator('body').inner_text()
                if uploading and not active.get_by_role('button', name='Upload a file', exact=True).is_visible():
                    pending = result.get('pending_upload')
                    receipt = active.get_by_role('link', name=uploaded_file_pattern(result['draft_url'], Path(pending['path']).name), include_hidden=True) if pending else None
                    if receipt is not None and receipt.count():
                        active.get_by_role('button', name='Close', exact=True).click()
                        active.get_by_role('button', name='Upload a file', exact=True).wait_for(timeout=10000)
                        result.pop('pending_upload', None)
                    else:
                        result.update(status='awaiting_content_processing', reason='Google upload is still processing; existing tab retained, no duplicate upload')
                        result['form_snapshot'] = active.locator('body').aria_snapshot()
                        return
            # A failed metadata edit can leave a blocking unsaved-changes dialog.
            if active and not result.get('content_url') and not result.get('pending_upload'):
                active = None
            page = active or browser.contexts[0].new_page()
            try:
                home = f"https://play.google.com/books/publish/a/{task['account']}"
                if result.get('submission_intent'):
                    page.goto(home + '#list', wait_until='domcontentloaded')
                    page.get_by_role('table', name='Book catalog', exact=True).wait_for(timeout=15000)
                    page.get_by_role('progressbar').wait_for(state='hidden', timeout=15000)
                    require_account(page.url, task['account'])
                    provider_id = urlsplit(result['draft_url']).fragment.split('/', 2)[1].split(';', 1)[0]
                    row = page.get_by_role('table', name='Book catalog', exact=True).get_by_role('row').filter(has_text=provider_id)
                    if row.count() != 1 or task['title'] not in row.inner_text():
                        raise ValueError('Exact Google catalogue title and identifier could not be reconciled')
                    cells = row.get_by_role('cell').all_text_contents()
                    result['provider_status'] = cells[5].strip()
                    for label in ('Pending account review', 'Live on Google Play'):
                        if row.get_by_role('link', name=label, exact=True).count() == 1:
                            result['provider_status'] = label
                    result['google_identifier'] = provider_id
                    result['exact_title_verified'] = True
                    result['form_snapshot'] = page.locator('body').aria_snapshot()
                    result['provider_form_text'] = page.locator('body').inner_text()[:12000]
                    result.update(status='awaiting_publication_verification', reason='Publish requested; reconcile exact Google catalogue receipt without resubmitting')
                    if result['provider_status'] == 'Pending account review':
                        result.update(status='awaiting_account_review', account_ready=False,
                                      reason='Book submitted; Google preliminary publisher-account review is pending')
                    verify_live_listing(page, row, result)
                    return
                if result.get("draft_url"):
                    page.goto(draft_url(result.get('content_url') or result["draft_url"], task["account"]), wait_until="domcontentloaded")
                else:
                    page.goto(home + "#list", wait_until="domcontentloaded")
                    page.get_by_text("Add book", exact=True).wait_for(timeout=15000)
                    page.get_by_role("progressbar").wait_for(state="hidden", timeout=15000)
                    require_account(page.url, task["account"])
                    if catalogue_check(page, task["title"]) not in ("empty", "title_absent"):
                        raise ValueError("Catalogue changed before creation")
                    if result.get("creation_intent"):
                        raise ValueError("A previous creation attempt requires draft ID reconciliation")
                    page.get_by_role("link", name="Add book", exact=True).click()
                    page.get_by_role("combobox", name="Select a sell option", exact=True).click()
                    page.get_by_role("option", name="Sell ebook on Google Play", exact=True).click()
                    page.get_by_role("combobox", name="Select a book ID", exact=True).click()
                    page.get_by_role("option", name="Get a Google book ID (GGKEY)", exact=True).click()
                    result["creation_intent"] = datetime.now(timezone.utc).isoformat()
                    write_checkpoint(path, result)
                    page.get_by_role("button", name="Save & Continue", exact=True).click()
                    page.wait_for_url(lambda url: "#book/" in str(url) and "#book/create" not in str(url), timeout=20000)
                    result["draft_url"] = draft_url(page.url, task["account"])
                    write_checkpoint(path, result)
                require_account(page.url, task["account"])
                from urllib.parse import urljoin
                if not result.get('content_url'):
                    title = page.get_by_role('textbox', name='Title', exact=True)
                    title.wait_for(timeout=15000)
                    if title.input_value() not in ('', task['title']):
                        raise ValueError('Checkpoint Google draft belongs to another title')
                    title.fill(metadata['title'])
                    if metadata.get('subtitle'):
                        subtitle = page.get_by_role('textbox', name='Subtitle', exact=True)
                        if not subtitle.count():
                            page.get_by_role('button', name='Add a subtitle', exact=True).click()
                        subtitle.fill(metadata['subtitle'])
                    page.get_by_role('textbox', name='Description', exact=True).fill(metadata['description'])
                    page.get_by_role('radio', name='No', exact=True).click()
                    genre_url = page.get_by_role('tab', name='Genres', exact=True).get_attribute('href')
                    page.get_by_role('button', name='Save & Continue', exact=True).click()
                    if not genre_url:
                        raise ValueError('Provider genre navigation is missing')
                    from urllib.parse import urljoin
                    page.wait_for_url(urljoin(page.url, genre_url), timeout=15000)
                    genre = page.get_by_placeholder('Enter a genre name or code').first
                    genre.wait_for(timeout=15000)
                    contributor_url = page.get_by_role('tab', name='Contributors', exact=True).get_attribute('href')
                    from playwright.sync_api import expect
                    expected_genre = primary_genre(metadata)
                    if genre.input_value() != expected_genre:
                        genre.click()
                        search = expected_genre.split(' / ', 1)[-1] if expected_genre.endswith(' / General') else expected_genre.rsplit(' / ', 1)[-1]
                        genre.fill('')
                        genre.press_sequentially(search, delay=45)
                        # Playwright delimits role-name regexes with '/', also used in BISAC paths.
                        genre_pattern = re.escape(expected_genre).replace('/', r'\/')
                        option = page.get_by_role('option', name=re.compile(r'^\([A-Z0-9]+\) ' + genre_pattern + r'$'))
                        option.wait_for(timeout=25000)
                        option.click()
                        page.get_by_role('button', name='Save', exact=True).click()
                        expect(page.get_by_role('button', name='Save', exact=True)).to_be_disabled(timeout=15000)
                        page.wait_for_timeout(1500)
                        page.reload(wait_until='domcontentloaded')
                        expect(page.get_by_placeholder('Enter a genre name or code').first).to_have_value(expected_genre, timeout=15000)
                    page.goto(urljoin(page.url, contributor_url), wait_until='domcontentloaded')
                    author = page.get_by_role('textbox', name='Name', exact=True)
                    author.wait_for(timeout=15000)
                    if author.input_value() not in ('', metadata['author']):
                        raise ValueError('Existing Google contributor differs from approved author')
                    if not author.input_value():
                        author.fill(metadata['author'])
                        page.get_by_role('button', name='Save', exact=True).click()
                        expect(page.get_by_role('button', name='Save', exact=True)).to_be_disabled(timeout=15000)
                        page.wait_for_timeout(1500)
                        page.reload(wait_until='domcontentloaded')
                        expect(page.get_by_role('textbox', name='Name', exact=True)).to_have_value(metadata['author'], timeout=15000)
                    content_url = page.get_by_role('link', name='Content', exact=True).get_attribute('href')
                    page.goto(urljoin(page.url, content_url), wait_until='domcontentloaded')
                    result['content_url'] = draft_url(page.url, task['account'])
                    write_checkpoint(path, result)
                else:
                    page.goto(draft_url(result['content_url'], task['account']), wait_until='domcontentloaded')
                page.get_by_role('link', name=re.compile('^Content')).wait_for(timeout=15000)
                page.get_by_role('progressbar').wait_for(state='hidden', timeout=15000)
                for artifact in result['artifacts']:
                    filename = Path(artifact['path']).name
                    file_link = page.get_by_role('link', name=uploaded_file_pattern(result['draft_url'], filename), include_hidden=True).first
                    if file_link.count():
                        if result.get('pending_upload', {}).get('sha256') == artifact['sha256']:
                            result.pop('pending_upload', None)
                        continue
                    if result.get('pending_upload'):
                        result.update(status='awaiting_content_reconciliation', reason='Prior upload has no confirmed provider receipt; hold instead of uploading a duplicate')
                        return
                    if digest(Path(artifact['path'])) != artifact['sha256']:
                        raise ValueError('Upload artifact changed since preflight')
                    page.get_by_role('button', name='Upload a file', exact=True).click()
                    with page.expect_file_chooser() as chooser:
                        page.get_by_role('button', name='Browse', exact=True).click()
                    result['pending_upload'] = artifact
                    result.update(status='awaiting_content_processing', reason='Google is processing the existing book upload')
                    write_checkpoint(path, result)
                    chooser.value.set_files(artifact['path'])
                    file_link.wait_for(state='attached', timeout=180000)
                    if not page.get_by_role('button', name='Upload a file', exact=True).is_visible():
                        page.get_by_role('button', name='Close', exact=True).click()
                    page.get_by_role('button', name='Upload a file', exact=True).wait_for(timeout=10000)
                    result.pop('pending_upload', None)
                    write_checkpoint(path, result)
                pricing_url = page.get_by_role('link', name=re.compile(r'^Pricing(?: \(.*\))?$')).get_attribute('href')
                page.goto(require_same_draft(result['draft_url'], urljoin(page.url, pricing_url), task['account']), wait_until='domcontentloaded')
                page.get_by_role('link', name=re.compile('^Pricing')).wait_for(timeout=15000)
                page.get_by_role('progressbar').wait_for(state='hidden', timeout=15000)
                page.get_by_role('combobox', name='Currency', exact=True).click()
                page.get_by_role('option', name=approval.payload['currency'], exact=True).click()
                page.get_by_role('textbox', name='Amount', exact=True).fill(approval.payload['price'])
                from playwright.sync_api import expect
                expect(page.get_by_role('combobox', name='Territories', exact=True)).to_contain_text(approval.payload['territories'])
                save = page.get_by_role('button', name='Save', exact=True)
                if save.is_enabled():
                    save.click()
                    expect(save).to_be_disabled(timeout=15000)
                    page.wait_for_timeout(1500)
                page.reload(wait_until='domcontentloaded')
                expect(page.get_by_role('textbox', name='Amount', exact=True)).to_have_value(approval.payload['price'], timeout=15000)
                expect(page.get_by_role('combobox', name='Currency', exact=True)).to_contain_text(approval.payload['currency'])
                review_url = page.get_by_role('link', name=re.compile(r'^Review(?: \(.*\))?$')).get_attribute('href')
                page.goto(require_same_draft(result['draft_url'], urljoin(page.url, review_url), task['account']), wait_until='domcontentloaded')
                page.get_by_role('link', name=re.compile('^Review')).wait_for(timeout=15000)
                page.get_by_role('progressbar').wait_for(state='hidden', timeout=15000)
                require_approval(approval, task)
                for label in ('title ' + task['title'], 'author ' + metadata['author'],
                              'genres ' + primary_genre(metadata),
                              'content ' + urlsplit(result['draft_url']).fragment.split('/', 2)[1].split(';', 1)[0] + '.epub'):
                    page.get_by_role('link', name=label, exact=True).wait_for(timeout=10000)
                if approval.payload['currency'] != 'USD' or approval.payload['territories'] != 'WORLD':
                    raise ValueError('Final review adapter currently requires USD and WORLD approval')
                page.get_by_role('link', name=re.compile(r'^USD \$' + re.escape(approval.payload['price']) + r' Worldwide \([0-9]+ countries\)$')).wait_for(timeout=10000)
                if not result.get('submission_intent'):
                    result['submission_intent'] = datetime.now(timezone.utc).isoformat()
                    write_checkpoint(path, result)
                    page.get_by_role('button', name='Publish', exact=True).click()
                    page.get_by_role('button', name='Publish', exact=True).wait_for(state='hidden', timeout=20000)
                result['form_snapshot'] = page.locator('body').aria_snapshot()
                result.update(status="awaiting_publication_verification", reason="Google Publish requested; provider publication receipt must be verified")
                result['provider_form_text'] = page.locator('body').inner_text()[:12000]
                page.screenshot(path=str(path.with_suffix(".png")), full_page=True)
            except Exception:
                result["last_provider_url"] = page.url
                if urlsplit(page.url).hostname == "play.google.com":
                    page.screenshot(path=str(path.with_suffix(".png")), full_page=True)
                    result["provider_form_text"] = page.locator("body").inner_text()[:12000]
                    result['form_snapshot'] = page.locator('body').aria_snapshot()
                raise
            finally:
                # Keep this title-bound tab open so an unfinished upload is not cancelled.
                result['active_page_url'] = page.url


def require_resume_checkpoint(checkpoint, job_id, task, business_date):
    if task["business_date"] != business_date:
        raise ValueError("Google Play Books pilot belongs to a different IST business day")
    identity = ("account", "ebook_asin", "title", "run_dir", "business_date", "phase")
    if checkpoint.get("job_id") != job_id or any(
        checkpoint.get(field) != task[field] for field in identity
    ):
        raise ValueError("The checkpoint does not belong to the requested Google Play Books pilot")


def run(job, task, data_dir, *, browser_authorized):
    from openjarvis.tools.approval_store import ApprovalStore
    from playwright.sync_api import Error as BrowserError

    if not re.fullmatch(r"[0-9]{19}", str(task.get("account", ""))):
        raise PermissionError("Task names another Google Partner Center account")
    if task["business_date"] != datetime.now(IST).date().isoformat():
        raise ValueError("Google Play Books pilot belongs to a different IST business day")
    result = {key: task[key] for key in ("run_dir", "title", "ebook_asin", "business_date", "account")}
    result.update(job_id=job["id"], phase=PHASE, observed_at=datetime.now(timezone.utc).isoformat())
    path = checkpoint_path(data_dir, job["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and read(path).get("job_id") != job["id"]:
        raise ValueError("A different Google job already owns the title checkpoint")
    if path.exists():
        previous = read(path)
        require_resume_checkpoint(previous, job["id"], task, task["business_date"])
        result.update({key: previous[key] for key in ("draft_url", "creation_intent", "content_url", "pending_upload", "submission_intent") if key in previous})
    try:
        result["artifacts"] = preflight_files(task)
        if browser_authorized:
            hold = Path(data_dir) / 'google-play-books' / ('hold-' + task['account'] + '.json')
            if hold.exists() and not result.get('submission_intent'):
                raise PermissionError('Publisher account deactivated; verify reinstatement before releasing account hold')
            result.update(probe(task, Path(data_dir) / "resource-leases"))
        with closing(ApprovalStore()) as approvals:
            release_approval = None
            for approval in approvals.list_approved():
                try:
                    require_approval(approval, task)
                except PermissionError:
                    continue
                result["approval_id"] = approval.id
                release_approval = approval
                break
        if "approval_id" not in result:
            result["approval_blocker"] = "Exact Google ebook release, rights, price and territories require owner approval"
        if browser_authorized:
            result["status"], result["reason"] = preflight_status(
                result["catalogue"], result["payment_profile_row"], result["account_ready"], "approval_id" in result
            )
            if (release_approval and result.get("payment_profile_row") and result.get("worldwide_territory_linked")
                    and (result.get("draft_url") or (result.get("account_ready") is not False
                         and result.get("catalogue") in ("empty", "title_absent")))):
                prepare_google_draft(task, result, path, release_approval, Path(data_dir) / "resource-leases")
        else:
            result.update(status="awaiting_capability_approval",
                          reason="IMPRIMATUR is not authorized for play.google.com")
    except LoginRequired as exc:
        result.update(status="awaiting_login", reason=str(exc))
    except (PermissionError, ValueError) as exc:
        result.update(status="blocked_preflight", reason=str(exc))
    except BrowserError as exc:
        uploading = bool(result.get('pending_upload'))
        result.update(status="awaiting_content_processing" if uploading else "awaiting_browser_recovery",
                      reason="Google upload has not completed; keep its tab open" if uploading else "Google browser preflight failed; resume the same job after recovery",
                      browser_error_type=type(exc).__name__, browser_error=str(exc)[:2000])
    write_checkpoint(path, result)
    return {**result, "checkpoint": str(path),
            "_await_login": result["status"] == "awaiting_login",
            "_blocked": result["status"] not in {"awaiting_login", "live"}}


def reserve_resume(job_id):
    """Reinspect the existing pilot after an operator resolves a prerequisite."""
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard

    job = runtime.get_job(job_id)
    if not job or job["agent_id"] != "googlebooks" or job["status"] not in {"blocked", "awaiting_login"}:
        raise ValueError("Expected the existing blocked or login-held IMPRIMATUR pilot")
    task = json.loads(job["task"])
    if task.get("workflow") != WORKFLOW or task.get("phase") != PHASE:
        raise ValueError("The job does not belong to the Google Play Books pilot")
    with external_repair_guard(runtime._connect, job), closing(runtime._connect()) as db, db:
        require_resume_checkpoint(
            read(checkpoint_path(runtime._db_path().parent, job_id)),
            job_id,
            task,
            datetime.now(IST).date().isoformat(),
        )
        changed = db.execute(
            "UPDATE jobs SET status='reserved', error='', updated_at=?, resume_count=COALESCE(resume_count,0)+1 "
            "WHERE id=? AND status=? AND resume_count=?",
            (runtime._now(), job_id, job["status"], job["resume_count"]),
        )
        if changed.rowcount != 1:
            raise RuntimeError("The pilot changed during reservation")
    return runtime.get_job(job_id)
