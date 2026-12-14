"""Reuse a successful print render only while every input/output hash matches."""
import hashlib
import json
from pathlib import Path


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def print_source(run_dir, scribe_job_id, ebook_asin):
    """Select a reviewed print-only revision bound to the submitted ebook."""
    base = Path(run_dir).resolve()
    revision = base / 'print-revision'
    receipt = revision / 'revision.json'
    if not receipt.exists():
        return str(base)

    from openjarvis.tools.kdp_browser_publisher import load_submitted_packet, validate_packet

    state = json.loads((base / 'kdp_publish_state.json').read_text(encoding='utf-8'))
    if (state.get('scribe_job_id') != scribe_job_id or state.get('asin') != ebook_asin
            or state.get('kdp_status') != 'Live'):
        raise ValueError('Print revision requires the matching Live ebook checkpoint')
    original = load_submitted_packet(
        base, approval_id=state['approval_id'], scribe_job_id=scribe_job_id,
    )
    revised = validate_packet(revision)
    expected = {
        'ebook_asin': ebook_asin,
        'scribe_job_id': scribe_job_id,
        'submitted_checksums': original.checksums,
        'print_checksums': revised.checksums,
        'book_sha256': digest(base / 'book.md'),
    }
    if (json.loads(receipt.read_text(encoding='utf-8')) != expected
            or revised.checksums['metadata'] != original.checksums['metadata']
            or Path(revised.manuscript_path) != revision / 'KDP_Book_Professional.docx'
            or Path(revised.cover_path) != revision / 'visual_assets' / 'cover.jpg'
            or digest(revision / 'book.md') != expected['book_sha256']):
        raise ValueError('Print revision does not match the reviewed checkpoint')
    return str(revision)


def resume_packet_job(job_id):
    """Rearm only failed local print preparation, never a browser submission."""
    from openjarvis.one_agents import runtime
    job = runtime.get_job(job_id)
    if not job or job['agent_id'] != 'imprimatur' or job['status'] != 'failed':
        raise ValueError('Only failed IMPRIMATUR packet preparation can resume')
    payload = json.loads(job['task'])
    if payload.get('phase') != 'print_packet':
        raise ValueError('Browser submission cannot be retried through packet recovery')
    runtime._publishing_event(job, agent='IMPRIMATUR', event_type='print_packet_resume',
        stage='format_expansion', summary='Retrying same print checkpoint after repair',
        details={'previous_error': job.get('error'), 'run_dir': payload['run_dir']}, status='queued')
    with runtime._connect() as db:
        db.execute("UPDATE jobs SET status='queued',error='',updated_at=?,resume_count=COALESCE(resume_count,0)+1 WHERE id=? AND status='failed'",
                   (runtime._now(), job_id))
    return runtime.get_job(job_id)


def build_verified(run_dir):
    from openjarvis.tools.kdp_print_packet import build, PrintPacket
    base = Path(run_dir).resolve()
    receipt = base / 'paperback' / 'print_checkpoint.json'
    inputs = {str(p): digest(p) for p in [base / 'KDP_Book_Professional.docx', base / 'visual_assets' / 'cover.jpg']}
    if receipt.exists():
        try:
            saved = json.loads(receipt.read_text(encoding='utf-8'))
            packet = PrintPacket(**saved['packet'])
            outputs = {str(Path(p)): digest(p) for p in [packet.interior_pdf, packet.cover_pdf]}
            if saved['inputs'] == inputs and saved['outputs'] == outputs:
                return packet
        except (OSError, ValueError, KeyError, TypeError):
            pass
    packet = build(base)
    if inputs != {p: digest(p) for p in inputs}:
        raise RuntimeError('Print inputs changed during render; refusing checkpoint')
    from dataclasses import asdict
    saved = {'inputs': inputs, 'outputs': {p: digest(p) for p in [packet.interior_pdf, packet.cover_pdf]},
             'packet': asdict(packet)}
    temporary = receipt.with_suffix('.tmp')
    temporary.write_text(json.dumps(saved, indent=2), encoding='utf-8')
    temporary.replace(receipt)
    return packet
