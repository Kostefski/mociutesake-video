"""Puslapio „Močiutė sakė“ komentarai po savo Facebook Reels. Paleidžia GitHub Actions (instagram.yml).

Eilė: komentarai.json. Įrašus deda tik tools/fb.py komentaras ... --taip (savininko OK kiekvienam tekstui).
  python komentarai.py check   – ar raktas turi komentarų teisę
  python komentarai.py due     – kiek komentarų jau laikas kelti
  python komentarai.py run     – paskelbti suėjusius
Aplinka: FB_ACCESS_TOKEN (GitHub Secret). Rakto niekada nespausdina.
"""
import json, os, sys, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

API = 'https://graph.facebook.com/v27.0'
PAGE = '1588151797707449'
QUEUE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'komentarai.json')
TOKEN = os.environ.get('FB_ACCESS_TOKEN', '').strip()
MAX_TRIES = 6  # kas 15 min. -> ~1,5 val.
STOP_CODES = (10, 190, 200, 368)  # teisės, negaliojantis raktas, Facebook laiko šlamštu: nekartoti


class MetaError(Exception):
    def __init__(self, text, code=None):
        super().__init__(text)
        self.code = code


class Neaisku(Exception):
    """Ryšys nutrūko siunčiant: komentaras gal jau yra, todėl nekartojam."""


def call(path, tok, data=None):
    req = urllib.request.Request(f'{API}/{path}', data=urllib.parse.urlencode(data).encode() if data else None,
                                 headers={'Authorization': 'Bearer ' + tok})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=60).read())
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', 'replace').replace(tok, '***')
        try:
            code = json.loads(body)['error'].get('code')
        except (ValueError, KeyError, AttributeError, TypeError):
            code = None
        if data and e.code >= 500 and code is None:
            raise Neaisku(f'HTTP {e.code}')
        raise MetaError(body[:400], code)
    except (OSError, ValueError) as e:
        if data:
            raise Neaisku(type(e).__name__)
        raise MetaError('ryšio klaida: ' + type(e).__name__)


def load():
    return json.load(open(QUEUE, encoding='utf-8')) if os.path.exists(QUEUE) else []


def save(q):
    with open(QUEUE, 'w', encoding='utf-8') as f:
        json.dump(q, f, ensure_ascii=False, indent=1)


def due(q):
    now = datetime.now(timezone.utc)
    return [p for p in q if p['busena'] == 'suplanuota' and datetime.fromisoformat(p['laikas_utc'].replace('Z', '+00:00')) <= now]


def page_token():
    if not TOKEN:
        raise MetaError('Nėra FB_ACCESS_TOKEN', 190)
    return call(PAGE + '?fields=access_token', TOKEN)['access_token']


def check():
    if not TOKEN:
        sys.exit('Nėra FB_ACCESS_TOKEN')
    turi = {p['permission'] for p in call('me/permissions', TOKEN)['data'] if p['status'] == 'granted'}
    page_token()
    if 'pages_manage_engagement' not in turi:
        sys.exit('Raktas dar senas: trūksta pages_manage_engagement')
    print('Raktas veikia, komentarų teisė yra')


def jau_yra(video, text, tok):
    """Ar puslapis jau parašė tokį komentarą (apsauga nuo dublikato)."""
    r = call(f'{video}/comments?fields=from,message&limit=100', tok)
    return any(c.get('message', '').strip() == text and c.get('from', {}).get('id', PAGE) == PAGE for c in r.get('data', []))


def publish(p, tok):
    st = call(p['video_id'] + '?fields=status', tok).get('status', {})
    if st.get('publishing_phase', {}).get('publish_status') != 'published':
        raise MetaError('video dar nepaskelbtas')
    if jau_yra(p['video_id'], p['tekstas'], tok):
        return 'jau buvo'
    return call(p['video_id'] + '/comments', tok, {'message': p['tekstas']})['id']


def run():
    q = load()
    todo = due(q)
    if not todo:
        return print('Komentarų kelti dar nereikia')
    tok = None
    blogai = False
    for p in todo:
        try:
            tok = tok or page_token()
            p['komentaro_id'] = publish(p, tok)
            p['busena'] = 'paskelbta'
            p.pop('klaida', None)
            print('PASKELBTA', p['id'], p['komentaro_id'])
        except Neaisku as e:
            p.update(busena='neaišku', klaida=str(e))
            blogai = True
            print('NEAIŠKU, patikrinti ranka:', p['id'], e)
        except MetaError as e:
            p['bandymai'] = p.get('bandymai', 0) + 1
            p['klaida'] = str(e)
            if e.code in STOP_CODES or p['bandymai'] >= MAX_TRIES:
                p['busena'] = 'klaida'
                blogai = True
                print('KLAIDA', p['id'], e)
            else:
                print(f"Nepavyko, bandysiu vėliau ({p['bandymai']}/{MAX_TRIES}):", p['id'], e)
        save(q)
        if p['busena'] == 'klaida':
            for kitas in todo:  # viena rimta klaida: likusių nesiunčiam ir kas 15 min. nebandom
                if kitas['busena'] == 'suplanuota':
                    kitas.update(busena='klaida', klaida='sustabdyta dėl ankstesnės klaidos')
            save(q)
            break
    if blogai:
        sys.exit(1)


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'due'
    if cmd == 'due':
        print(len(due(load())))
    elif cmd in ('check', 'run'):
        {'check': check, 'run': run}[cmd]()
    else:
        sys.exit(__doc__)
