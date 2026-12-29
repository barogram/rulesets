"""Publish optional Mihomo policy bundles without changing standalone lists."""
from concurrent.futures import ThreadPoolExecutor
import re

from merge_upstream import ROOT, dedupe, fetch, lines, parse_classical, parse_geosite, read_rules, write_atomic

DEST = ROOT / 'mihomo/bundles'
BASE = 'https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/'
# Each row combines existing local lists with the equivalent text sources for small MRS sets.
BUNDLES = {
    'gemini': (('gemini', 'gemini_session'), ()),
    'daily': (('proxy-services', 'apple-push', 'shared_cdn'), ()),
    'japan': (('jp_extra',), ('reddit',)),
    'us_priority': (('us_priority', 'finance_us'), ('tiktok', 'linkedin', 'paypal')),
    'crypto': (('crypto',), ('bybit', 'okx')),
    'social': ((), ('telegram', 'twitter', 'discord')),
    'media': ((), ('netflix', 'primevideo')),
}
# Google is matched separately. Keep the literal IPv4 and IPv6 resolver routes.
GOOGLE = frozenset("""
dns.google googleapis.cn play.google.com play-fe.googleapis.com play.googleapis.com
android.apis.google.com clientservices.googleapis.com dl.google.com dl-ssl.google.com
redirector.c.play.google.com redirector.gvt1.com xn--ngstr-lra8j.com voice.google.com
gcr.io golang.org pkg.go.dev
""".split())


def local_rules(key):
    rows = read_rules(ROOT / 'mihomo/rules' / (key + '.list'))
    if not rows:
        raise ValueError('missing component ' + key)
    for row in rows:
        if row.startswith('DOMAIN-REGEX,') and key == 'gemini_session':
            re.compile(row.split(',', 1)[1])
        elif parse_classical(row) != [row]:
            raise ValueError('unexpected local rule in ' + key)
        if key == 'us_priority' and row.split(',')[1] in GOOGLE:
            continue
        yield row


def upstream(key):
    source = fetch(BASE + key + '.list')
    rules = parse_geosite(source)
    if not rules or len(rules) != sum(1 for _ in lines(source)):
        raise ValueError('empty or unsupported geosite source ' + key)
    return key, rules


def render(name, sources):
    local, remote = BUNDLES[name]
    rows = [r for key in local for r in local_rules(key)]
    for key in remote:
        if not sources[key]:
            raise ValueError('empty source ' + key)
        rows.extend(sources[key])
    combined = dedupe(rows)
    old = read_rules(DEST / (name + '.list'))
    if old and not 0.65 * len(old) <= len(combined) <= 2 * len(old) + 20:
        raise ValueError('unexpected rule count in ' + name)
    return '# scripts/build_bundles.py | ' + ' + '.join(local + remote) + '\n' + '\n'.join(combined) + '\n'


def legacy_daily():
    rows = [r for key in ('proxy-services', 'apple-push') for r in local_rules(key)]
    return '# Legacy URL | proxy-services + apple-push\n' + '\n'.join(rows) + '\n'


def main():
    keys = sorted({k for _, remote in BUNDLES.values() for k in remote})
    with ThreadPoolExecutor(4) as pool:
        sources = dict(pool.map(upstream, keys))
    pending = {name: render(name, sources) for name in BUNDLES}
    write_atomic(ROOT / 'mihomo/rules/daily.list', legacy_daily())
    for name, text in pending.items():
        path = DEST / (name + '.list')
        if not path.exists() or path.read_text() != text:
            write_atomic(path, text)
        print(name, len(text.splitlines()) - 1)


if __name__ == '__main__':
    main()
