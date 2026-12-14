"""Read-only IMPRIMATUR follow-up for acknowledged paperback submissions."""
import json
import re
import time
from pathlib import Path


def parse_card(text, title, ebook_asin):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not any(line == title or line.startswith(title + ': ') for line in lines):
        raise ValueError('Paperback title mismatch')
    if f'ASIN: {ebook_asin}' not in lines:
        raise ValueError('Source eBook ASIN mismatch')
    start = lines.index('Paperback')
    end = lines.index('Hardcover', start) if 'Hardcover' in lines[start:] else len(lines)
    section = lines[start + 1:end]
    status = section[0]
    if status not in ('Live', 'In review', 'Publishing', 'Draft', 'Blocked', 'Unpublished'):
        raise ValueError('Unknown paperback status')
    asin = next((line[6:] for line in section if re.fullmatch(r'ASIN: [A-Z0-9]{10}', line)), '')
    if status == 'Live' and (not asin or asin == ebook_asin):
        raise ValueError('Live paperback requires its own ASIN')
    return status, asin


def observe(job, payload, get_job):
    from openjarvis.tools.kdp_browser_publisher import open_session, close_session, _refuse_if_challenged
    if job['agent_id'] != 'imprimatur':
        raise PermissionError('Paperback observation belongs to IMPRIMATUR')
    source = get_job(payload['source_job_id'])
    task, result = json.loads(source['task']), json.loads(source['result'])
    if source['agent_id'] != 'imprimatur' or result.get('phase') != 'paperback_submitted':
        raise ValueError('Expected acknowledged paperback submission')
    if task['run_dir'] != payload['run_dir']:
        raise ValueError('Run directory mismatch')
    folder = Path(task['run_dir'])
    meta = json.loads((folder / 'kdp_metadata.json').read_text(encoding='utf-8-sig'))
    submission = result['submission']
    saved = folder / 'paperback' / f"kdp-submission-{submission['draft_id']}.json"
    if json.loads(saved.read_text()) != {k:v for k,v in submission.items() if k != 'receipt'}:
        raise ValueError('Submission receipt mismatch')
    context = open_session()
    page = context.new_page()
    try:
        page.goto('https://kdp.amazon.com/en_US/bookshelf', wait_until='domcontentloaded')
        _refuse_if_challenged(page)
        page.locator('#refreshedbookshelftable-search-input').fill(task['ebook_asin'])
        page.locator('#refreshedbookshelftable-search-button-submit').click()
        page.get_by_text(meta['title'], exact=False).first.wait_for(timeout=15000)
        # Scope to one title card; never borrow the Kindle row's Live status.
        card = page.locator('[id^="zme-indie-bookshelf-dual-itemset-itemset-metadata-title-"]').filter(has_text=meta['title'])
        if card.count() != 1:
            raise ValueError('Expected exactly one matching title card')
        text = card.evaluate('''t => { let n=t; for(let i=0;i<16 && n.parentElement;i++) {
          if((n.innerText.match(/by /g)||[]).length===1 && n.innerText.includes('Kindle eBook')) break;
          n=n.parentElement; } return n.innerText; }''')
        status, asin = parse_card(text, meta['title'], task['ebook_asin'])
        evidence = folder / 'paperback' / 'kdp-status-evidence.txt'
        evidence.write_text(text, encoding='utf-8')
        receipt = dict(format='paperback', title=meta['title'], ebook_asin=task['ebook_asin'],
                       asin=asin, isbn=submission['isbn'], draft_id=submission['draft_id'],
                       provider_status=status, source_job_id=source['id'], job_id=job['id'],
                       observed_at=time.time(), source_url=page.url, evidence=str(evidence))
        path = folder / 'paperback' / 'kdp-live-status.json'
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        temp.replace(path)
        if status != 'Live':
            receipt.update(_await_provider=True, next_check_epoch=time.time()+1800)
        return receipt
    finally:
        page.close()
        close_session(context)


def schedule(db, enqueue, now):
    for row in db.execute("SELECT id,task,result FROM jobs WHERE agent_id='imprimatur' AND status='completed'").fetchall():
        result = json.loads(row['result'] or '{}')
        if result.get('phase') != 'paperback_submitted':
            continue
        task = json.loads(row['task'])
        enqueue('imprimatur', json.dumps(dict(phase='observe_paperback', run_dir=task['run_dir'],
                source_job_id=row['id'])), mode='execute', dedupe_key=f"paperback-observer:{row['id']}")
    for row in db.execute("SELECT id,task,result FROM jobs WHERE agent_id='imprimatur' AND status='awaiting_provider'").fetchall():
        if json.loads(row['task']).get('phase') != 'observe_paperback':
            continue
        if json.loads(row['result']).get('next_check_epoch', now+1800) <= now:
            db.execute("UPDATE jobs SET status='queued',resume_count=coalesce(resume_count,0)+1 "
                       "WHERE id=? AND status='awaiting_provider'", (row['id'],))
    db.commit()
