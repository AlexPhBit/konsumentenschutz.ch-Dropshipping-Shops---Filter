import csv
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone

SOURCE_URL = 'https://www.konsumentenschutz.ch/online-ratgeber/dropshipping-die-stolpersteine-beim-onlinehandel-mit-billigware-aus-china/'
# Aufruf: python convert.py [data.html|data.csv] [--erzwingen]
# NEU: --erzwingen uebernimmt die Liste auch dann, wenn sie stark geschrumpft ist (siehe MAX_SCHWUND)
ERZWINGEN = '--erzwingen' in sys.argv[1:]
ARGS = [a for a in sys.argv[1:] if a != '--erzwingen']
INPUT_FILE = ARGS[0] if ARGS else 'data.html'
OUTPUT_FILE = 'filter.txt'
MIN_DOMAINS = 300        # NEU: darunter gilt die Quelle als unvollstaendig
MAX_SCHWUND = 10         # NEU: um so viel Prozent darf die Liste hoechstens schrumpfen

# Die Endung muss aus Buchstaben bestehen, deshalb fallen IP-Adressen (18.130.4.87) immer weg.
# NEU: auch Endungen in Punycode zulassen (z. B. .xn--p1ai)
DOMAIN_RE = re.compile(r'^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})$')
# NEU: unsichtbare Zeichen, die sich in Domains einschleichen koennen (Soft Hyphen, Zero-Width, BOM)
INVISIBLE = re.compile('[\u00ad\u200b\u200c\u200d\u2060\ufeff]')
# NEU: Plattformen mit vielen Anbietern unter einer Adresse. Eintraege darauf (sites.google.com/view/shop) werden
# uebersprungen, denn per DNS liesse sich nur die ganze Plattform sperren. Bei Bedarf einfach ergaenzen.
PLATTFORMEN = (
    'google.com', 'goo.gl', 'youtube.com', 'apple.com', 'facebook.com', 'fb.com', 'instagram.com', 'whatsapp.com', 'wa.me',
    'tiktok.com', 'pinterest.com', 'pinterest.ch', 'pinterest.at', 'pinterest.de', 'x.com', 'twitter.com', 'linkedin.com',
    'snapchat.com', 'reddit.com', 't.me', 'linktr.ee', 'bit.ly', 'tinyurl.com', 'trustpilot.com', 'archive.org',
    'amazon.com', 'amazon.de', 'amazon.fr', 'amazon.it', 'ebay.com', 'ebay.ch', 'ebay.at', 'ebay.de', 'etsy.com',
    'ricardo.ch', 'tutti.ch', 'anibis.ch', 'willhaben.at', 'kleinanzeigen.de', 'konsumentenschutz.ch',
)


def fail(msg):           # NEU
    print(f'FEHLER: {msg} - filter.txt bleibt unveraendert', file=sys.stderr)
    sys.exit(1)


def clean(raw):
    d = INVISIBLE.sub('', raw).strip().strip('"').strip()   # NEU: erst unsichtbare Zeichen, dann Leerraum
    d = unicodedata.normalize('NFKC', d).lower()
    d = re.sub(r'^https?://', '', d)
    d = d.split('/')[0].split('?')[0].split(':')[0].rstrip('.')   # NEU: Punkt am Ende abschneiden
    if d.startswith('www.'):
        d = d[4:]
    # NEU: grosse Plattformen nie als Ganzes sperren (Liste siehe oben)
    if any(d == p or d.endswith('.' + p) for p in PLATTFORMEN):
        return None
    # NEU: Umlaute je Label als Punycode (xn--...); der alte Weg machte aus "ß" ein "ss", also eine andere Domain
    d = '.'.join(l if l.isascii() else 'xn--' + l.encode('punycode').decode('ascii') for l in d.split('.'))
    return d if DOMAIN_RE.match(d) else None


def read_previous(path):  # NEU
    """Liest die bisherige filter.txt: Regeln, Zeitstempel und kompletten Text."""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            text = f.read()
    except FileNotFoundError:
        return None, None, None
    lines = text.splitlines()
    rules = [l for l in lines if l.startswith('||')]
    stamp = next((l.split(': ', 1)[1] for l in lines if l.startswith('! Generated:')), None)
    return rules, stamp, text


def read_csv(path):
    raws = []
    with open(path, 'r', encoding='utf-8-sig', newline='') as f:
        sample = f.read(4096)
        f.seek(0)
        reader = csv.reader(f, csv.Sniffer().sniff(sample, delimiters=',;'))
        header = next(reader, [])
        col = header.index('Website') if 'Website' in header else 0
        for row in reader:
            if len(row) > col and row[col].strip():
                raws.append(row[col])
    return raws


def read_html(path):
    from bs4 import BeautifulSoup
    with open(path, 'r', encoding='utf-8') as f:
        soup = BeautifulSoup(f.read(), 'html.parser')
    raws = []
    # Nur Tabellen mit der Spalte "Website" beruecksichtigen, nichts sonst von der Seite
    for table in soup.find_all('table'):
        headers = [c.get_text(' ', strip=True).lower() for c in table.find_all('th')]
        if 'website' not in headers:
            continue
        col = headers.index('website')
        for tr in table.find_all('tr'):
            cells = tr.find_all('td')
            if len(cells) > col:
                text = cells[col].get_text(' ', strip=True)
                if text:
                    raws.append(text)
    return raws


if not os.path.isfile(INPUT_FILE):   # NEU
    fail(f"'{INPUT_FILE}' nicht gefunden")

try:
    raws = read_csv(INPUT_FILE) if INPUT_FILE.lower().endswith('.csv') else read_html(INPUT_FILE)
except (UnicodeDecodeError, csv.Error) as err:   # NEU: klare Meldung statt Absturz
    fail(f"'{INPUT_FILE}' ist nicht lesbar ({err})")

if not raws:
    print("Keine Tabelle mit der Spalte 'Website' gefunden - Abbruch. "
          "Vermutlich wird die Liste per JavaScript nachgeladen. "
          "Alternative: CSV manuell als data.csv ins Repo legen und 'python3 convert.py data.csv' ausfuehren.",
          file=sys.stderr)
    sys.exit(1)

domains = set()
skipped = []
for raw in raws:
    d = clean(raw)
    if d:
        domains.add(d)
    else:
        skipped.append(raw)

# NEU: lieber nichts aendern als eine kaputte Liste veroeffentlichen
if len(domains) < MIN_DOMAINS:
    fail(f'nur {len(domains)} gueltige Domains gefunden (Minimum {MIN_DOMAINS})')

# NEU: viel kleiner als bisher? Dann war die Seite vermutlich unvollstaendig
old_rules, old_stamp, old_text = read_previous(OUTPUT_FILE)
if old_rules and not ERZWINGEN and len(domains) * 100 < len(old_rules) * (100 - MAX_SCHWUND):
    fail(f'nur {len(domains)} Domains, bisher waren es {len(old_rules)} (mehr als {MAX_SCHWUND} % weniger, uebernehmen mit --erzwingen)')

# NEU: Der Zeitstempel bleibt, wenn sich die Regeln nicht geaendert haben
rules = [f'||{domain}^' for domain in sorted(domains)]
stamp = old_stamp if (old_rules == rules and old_stamp) else datetime.now(timezone.utc).isoformat()
header = [
    '! Title: Inoffizielle Kopie - Liste problematischer Dropshipping-Shops (Konsumentenschutz)',
    f'! Source: {SOURCE_URL}',
    '! Disclaimer: Inoffizielle, automatisch erzeugte Kopie. Keine Verbindung zur Stiftung fuer Konsumentenschutz. Keine Gewaehr fuer Richtigkeit und Vollstaendigkeit.',
    f'! Generated: {stamp}',
]
content = ''.join(line + '\n' for line in header + rules)

# NEU: Nur schreiben, wenn sich wirklich etwas geaendert hat
if content == old_text:
    print(f'Keine Aenderungen ({len(domains)} Domains aus {len(raws)} Zeilen) - filter.txt wird nicht neu geschrieben')
else:
    with open(OUTPUT_FILE, 'w', encoding='utf-8', newline='\n') as outfile:
        outfile.write(content)
    print(f'{len(domains)} Domains aus {len(raws)} Zeilen geschrieben')
if skipped:
    print(f'{len(skipped)} ungueltige Eintraege uebersprungen: {skipped}')
