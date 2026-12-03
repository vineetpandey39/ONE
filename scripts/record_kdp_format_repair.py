"""Reconcile only the verified existing-title repair; retain original evidence."""
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

run = Path(r'C:\Users\pc\Documents\LAO\kdp-book-factory\output\20261130-133328-claude-code-kdp-book')
repair = run / 'format-repair'
receipt = (repair / 'submission-result.txt').read_text(encoding='utf-8')
assert 'Live Updates in review' in receipt and 'B0HCYV17N3' in receipt
assert 'Your Kindle eBook has been submitted' in receipt
backup = Path(r'C:\Users\pc\Documents\LAO\kdp-book-factory\repair-backups\20261130-powershell-before-format-repair')
assert (backup / 'KDP_Book_Professional.docx').exists()
for name in ['KDP_Book_Professional.docx', 'KDP_Book_Professional.pdf', 'KDP_Book_Professional.epub']:
    shutil.copy2(repair / name, run / name)
shutil.copy2(repair / 'cover.jpg', run / 'visual_assets' / 'cover.jpg')
state_path = run / 'kdp_publish_state.json'
state = json.loads(state_path.read_text(encoding='utf-8'))
assert state['asin'] == 'B0HCYV17N3'
now = datetime.now(timezone.utc).isoformat()
revision = {
    'submitted_at': now, 'asin': state['asin'], 'status': 'Live Updates in review',
    'manuscript': str(run / 'KDP_Book_Professional.epub'),
    'receipt': str(repair / 'submission-result.txt'),
    'sha256': {name: hashlib.sha256((repair / name).read_bytes()).hexdigest()
               for name in ['KDP_Book_Professional.epub', 'KDP_Book_Professional.docx', 'cover.jpg']},
    'qc': {'docx_regression_tests_passed': 5, 'pdf_pages': 76,
           'kindle_toc_recognized': True, 'kindle_image_issues': 0,
           'kindle_spelling_flags': ['linux-overview.', 'pwsh', 'foreach (7)', 'dynamicparam'],
           'technical_examples': 'Syntax checked; not an end-to-end lab execution'}
}
state['format_repair'] = revision
state['kdp_status'] = revision['status']
state['updated_at'] = now
state_path.write_text(json.dumps(state, indent=2), encoding='utf-8')
result_path = run / 'lao_result.json'
result = json.loads(result_path.read_text(encoding='utf-8'))
metadata = json.loads((run / 'kdp_metadata.json').read_text(encoding='utf-8'))
result.update(title=metadata['title'], subtitle=metadata['subtitle'],
              kdp_upload_status='updates_in_review', epub_path=revision['manuscript'])
result['format_repair'] = revision
result_path.write_text(json.dumps(result, indent=2), encoding='utf-8')
(repair / 'repair-evidence.json').write_text(json.dumps(revision, indent=2), encoding='utf-8')
print(json.dumps(revision, indent=2))
