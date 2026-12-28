"""Sonia CTR from Google's supported daily Reach Basic reports."""
import csv
import gzip
import io
import json
from datetime import date, timedelta
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

BASE = 'https://youtubereporting.googleapis.com/v1/'
REPORT_TYPE = 'channel_reach_basic_a1'


def error_status(exc):
    code = getattr(exc, 'code', None)
    reason = None
    if hasattr(exc, 'read'):
        try:
            error = json.loads(exc.read()).get('error', {})
            reason = next((x.get('reason') for x in error.get('details', []) if x.get('reason')), None)
        except (ValueError, OSError):
            pass
    return {'status': 'api_disabled' if reason == 'SERVICE_DISABLED' else
            'authorization_required' if code in (401, 403) else 'retryable_error',
            'http_status': code, 'reason': reason, 'error_type': type(exc).__name__}


def listing(youtube, headers, path, key):
    rows, token = [], None
    while True:
        url = BASE + path + ('?' + urlencode({'pageToken': token}) if token else '')
        data = youtube._json(url, headers=headers, timeout=25)
        rows.extend(data.get(key, []))
        token = data.get('nextPageToken')
        if not token:
            return rows


def ensure_job(youtube, access):
    headers = {'Authorization': 'Bearer ' + access}
    jobs = listing(youtube, headers, 'jobs', 'jobs')
    matches = [j for j in jobs if j.get('reportTypeId') == REPORT_TYPE and not j.get('expireTime')]
    if matches:
        return sorted(matches, key=lambda j: j.get('createTime', ''))[0]
    return youtube._json(BASE+'jobs', headers=headers, data={
        'reportTypeId': REPORT_TYPE, 'name': 'Sonia research pilot reach checkpoints'}, timeout=25)


def aggregate(rows, channel, video, start, end, covered_dates):
    expected = set()
    day = date.fromisoformat(start)
    while day <= date.fromisoformat(end):
        expected.add(day.isoformat()); day += timedelta(days=1)
    impressions, weighted = 0, 0.0
    for row in rows:
        if row['channel_id'] != channel or row['video_id'] != video or date.fromisoformat(row['date']).isoformat() not in expected:
            continue
        count = int(row['video_thumbnail_impressions'])
        rate = float(row['video_thumbnail_impressions_ctr'])
        impressions += count
        weighted += count * rate
    return {'status': 'available' if expected <= covered_dates and impressions else 'data_pending',
            'source': 'youtube_reporting_api', 'report_type': REPORT_TYPE,
            'covered_dates': sorted(expected & covered_dates), 'missing_dates': sorted(expected-covered_dates),
            'metrics': {'video_thumbnail_impressions': impressions,
                        'video_thumbnail_impressions_ctr': weighted/impressions if impressions else None},
            'aggregation': 'impression-weighted CTR; provider units preserved'}


def collect_reach(youtube, access, directory, job, video, start, end):
    headers = {'Authorization': 'Bearer '+access}
    reports = listing(youtube, headers, 'jobs/'+job['id']+'/reports', 'reports')
    # Later reprocessed report replaces an earlier report for the same day.
    daily = {}
    for report in sorted(reports, key=lambda r: r.get('createTime', '')):
        day = report['startTime'][:10]
        if start <= day <= end:
            daily[day] = report
    cache = directory / 'sonia-reach-cache'
    cache.mkdir(exist_ok=True)
    rows, covered = [], set()
    for day, report in daily.items():
        import hashlib
        key = hashlib.sha256(report['id'].encode()).hexdigest()
        path = cache / (key+'.csv')
        if not path.exists():
            url = report['downloadUrl']; parsed = urlparse(url)
            if parsed.scheme != 'https' or not (parsed.hostname or '').endswith('.googleapis.com'):
                raise ValueError('Unexpected reporting download host')
            with urlopen(Request(url, headers=headers), timeout=40) as response:
                raw = response.read()
            if raw.startswith(b'\x1f\x8b'):
                raw = gzip.decompress(raw)
            text = raw.decode('utf-8-sig')
            reader = csv.DictReader(io.StringIO(text))
            required = {'date','channel_id','video_id','video_thumbnail_impressions','video_thumbnail_impressions_ctr'}
            if not required <= set(reader.fieldnames or []):
                raise ValueError('Reach CSV schema mismatch')
            temp = path.with_suffix('.tmp'); temp.write_text(text, encoding='utf-8'); temp.replace(path)
        rows.extend(csv.DictReader(io.StringIO(path.read_text(encoding='utf-8'))))
        covered.add(day)
    return aggregate(rows, youtube.EXPECTED_CHANNEL_ID, video, start, end, covered)
