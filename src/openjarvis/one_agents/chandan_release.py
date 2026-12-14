"""Publication requires a separate editorial decision bound to the final master."""

def editorial_ready(technical, editorial, master_sha256):
    return (technical.get('status') == 'technical_passed'
            and technical.get('master_sha256') == master_sha256
            and editorial.get('status') == 'passed'
            and editorial.get('master_sha256') == master_sha256
            and bool(editorial.get('reviewer')))


def calendar_review(path):
    """Adapt a hash-bound legacy review to the calendar's mission receipt schema.

    Keep the original editorial review unchanged and retain its digest. A review
    belonging to another mission or master must never be relabelled.
    """
    from . import origin_to_ovation as p
    source = path / 'runtime/editorial-qc.json'
    editorial = p.read(source)
    master = path / 'production/master-v1'
    if (editorial.get('mission_id') not in (None, path.name)
            or not editorial_ready(p.read(master / 'technical-qc.json'), editorial,
                                   p.digest(master / 'master.mp4'))):
        raise ValueError('Calendar requires this mission and reviewed exact master')
    target = path / 'runtime/calendar-qc.json'
    p.write(target, {**editorial, 'mission_id': path.name,
                     'source_receipt': str(source), 'source_sha256': p.digest(source)})
    return target
