"""Rank matching official Shorts tracks by observed Shorts usage, never views."""
import re

POLICY = {
    'version':'highest-shorts-usage-v1',
    'selection':'highest observed Shorts usage among matching available official recordings',
    'refresh':'Read live counts each run; never reuse a cached ranking',
    'missing_counts':'BLOCKED; do not silently choose a lower-volume recording',
    'record':['title','artist','usage_label','usage_count','observed_at','evidence'],
}


def usage_count(label):
    value=str(label).replace('\u00a0',' ').replace('\u202f',' ').lower()
    if 'short' not in value:raise ValueError('Explicit Shorts usage label required')
    match=re.search(r'([\d,.]+)\s*(crore|lakh|million|thousand|[kmb])?\s+shorts?',value)
    if not match:raise ValueError('Unrecognized Shorts usage count')
    number=float(match[1].replace(',',''))
    factor={'crore':10_000_000,'lakh':100_000,'million':1_000_000,
            'thousand':1000,'k':1000,'m':1_000_000,'b':1_000_000_000,None:1}[match[2]]
    return round(number*factor)


def choose(rows):
    eligible=[row for row in rows if row.get('official') is True
              and row.get('matches_song') is True and row.get('available') is True]
    if not eligible:raise ValueError('No matching available official recordings')
    if any(not row.get('observed_at') or not row.get('evidence') for row in eligible):
        raise ValueError('Live count evidence required for every candidate')
    ranked=sorted(({**row,'usage_count':usage_count(row['usage_label'])} for row in eligible),
                  key=lambda row:row['usage_count'],reverse=True)
    return {'selected':ranked[0],'ranked':ranked,'policy':POLICY}
