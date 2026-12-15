"""Paleidžia GitHub Actions. Paskelbia į Instagram tuos eilės (queue.json) įrašus, kurių laikas jau atėjo.

Aplinka: IG_ACCESS_TOKEN (GitHub Secret), IG_ACCOUNT_ID.
  python publish.py check   – ar raktas veikia
  python publish.py run     – paskelbti suėjusius įrašus
Rakto niekada nespausdina.
"""
import json, os, sys, time, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone

API = 'https://graph.facebook.com/v27.0'
TOKEN = os.environ.get('IG_ACCESS_TOKEN', '').strip()
IG = os.environ.get('IG_ACCOUNT_ID', '17841428740492265')
QUEUE = 'queue.json'


class MetaError(Exception):
    pass


class RetryError(MetaError):
    """Klaida prieš media_publish: dar niekas nepaskelbta, galima bandyti dar kartą."""


MAX_TRIES = 4  # kas 15 min. -> ~45 min. bandymų


def call(url, data=None, headers=None):
    h = {'Authorization': 'Bearer ' + TOKEN, **(headers or {})}
    if isinstance(data, dict):
        data = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        return json.loads(urllib.request.urlopen(req, timeout=300).read())
    except urllib.error.HTTPError as e:
        raise MetaError(e.read().decode('utf-8', 'replace').replace(TOKEN, '***')[:400])


def check():
    if not TOKEN:
        sys.exit('Nėra IG_ACCESS_TOKEN (GitHub → Settings → Secrets → Actions)')
    j = call(f'{API}/me/assigned_instagram_accounts?fields=id,username')
    a = [x for x in j.get('data', []) if x['id'] == IG]
    if not a:
        sys.exit('Raktas nemato Instagram paskyros ' + IG)
    print('Raktas veikia:', a[0]['username'])


def publish(video, caption, ai):
    size = os.path.getsize(video)
    body = {'media_type': 'REELS', 'upload_type': 'resumable', 'caption': caption, 'share_to_feed': 'true'}
    if ai:
        body['is_ai_generated'] = 'true'
    c = call(f'{API}/{IG}/media', body)
    cid = c['id']
    uri = c.get('uri') or f'https://rupload.facebook.com/ig-api-upload/v27.0/{cid}'
    with open(video, 'rb') as f:
        req = urllib.request.Request(uri, data=f.read(), headers={'Authorization': 'OAuth ' + TOKEN, 'offset': '0', 'file_size': str(size)})
        try:
            urllib.request.urlopen(req, timeout=600).read()
        except urllib.error.HTTPError as e:
            raise RetryError('įkėlimas: ' + e.read().decode('utf-8', 'replace').replace(TOKEN, '***')[:300])
    for _ in range(60):
        s = call(f'{API}/{cid}?fields=status_code,status')
        if s.get('status_code') == 'FINISHED':
            break
        if s.get('status_code') in ('ERROR', 'EXPIRED'):
            raise RetryError('apdorojimas: ' + json.dumps(s)[:300])
        time.sleep(10)
    else:
        raise RetryError('Instagram per ilgai apdoroja, konteineris ' + cid)
    pid = call(f'{API}/{IG}/media_publish', {'creation_id': cid})['id']
    try:
        return call(f'{API}/{pid}?fields=permalink').get('permalink', pid)
    except MetaError:
        return 'paskelbta, id ' + pid  # jau paskelbta: nekartoti


def run():
    check()
    q = json.load(open(QUEUE, encoding='utf-8'))
    now = datetime.now(timezone.utc)
    failed = False
    for p in q:
        if p.get('instagram') != 'suplanuota':
            continue
        at = datetime.fromisoformat(p['laikas_utc'].replace('Z', '+00:00'))
        if at > now:
            continue
        print('Keliu', p['id'], p['video'])
        try:
            p['instagram_nuoroda'] = publish(p['video'], open(p['aprasymas'], encoding='utf-8').read().strip(), p.get('ai', True))
            p['instagram'] = 'paskelbta'
            p['instagram_paskelbta_utc'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
            print('PASKELBTA', p['instagram_nuoroda'])
        except MetaError as e:
            p['bandymai'] = p.get('bandymai', 0) + 1
            p['instagram_klaida'] = str(e)
            if isinstance(e, RetryError) and p['bandymai'] < MAX_TRIES:
                print('Nepavyko, bandysiu kitą kartą (%d/%d):' % (p['bandymai'], MAX_TRIES), p['id'], e)
            else:
                p['instagram'] = 'klaida'
                failed = True
                print('KLAIDA', p['id'], e)
        json.dump(q, open(QUEUE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if failed:
        sys.exit(1)  # raudonas Actions paleidimas – matosi GitHub'e


if __name__ == '__main__':
    {'check': check, 'run': run}[sys.argv[1] if len(sys.argv) > 1 else 'run']()
