"""Translate the lists that use Mihomo-only rule syntax."""
import re
from merge_upstream import ROOT, lines, write_atomic

DEST = ROOT / 'surge/bundles'
SOURCES = {'apple-push-ip':'rules', 'direct':'rules', 'reject':'rules', 'gemini':'bundles'}


def convert(line):
    apns = re.fullmatch(
        r'AND,\(\(NETWORK,tcp\),\(OR,\(\(DST-PORT,5223\),\(DST-PORT,443\),\(DST-PORT,2197\)\)\),'
        r'\((IP-CIDR6?),([0-9a-f.:/]+),no-resolve\)\)', line)
    if apns:
        from ipaddress import ip_network
        if ip_network(apns[2]).version != (6 if apns[1] == 'IP-CIDR6' else 4):
            raise ValueError('APNs address family')
        return [line.replace('NETWORK,tcp', 'PROTOCOL,TCP').replace('DST-PORT', 'DEST-PORT')]
    if line.startswith(('DOMAIN,','DOMAIN-SUFFIX,','IP-CIDR,','IP-CIDR6,')):
        return [line]
    if re.fullmatch(r'AND,\(\(NETWORK,udp\),\(DST-PORT,443\),\(DOMAIN-SUFFIX,[a-z0-9.-]+\)\)',line):
        return [line.replace('NETWORK,udp','PROTOCOL,UDP').replace('DST-PORT','DEST-PORT')]
    if line == r'DOMAIN-REGEX,^[a-z0-9-]+-aiplatform\.googleapis\.com$':
        return ['DOMAIN-WILDCARD,*-aiplatform.googleapis.com']
    for host in ('xn--ngstr-lra8j.com','googlevideo.com'):
        if line == r'DOMAIN-REGEX,^r+[0-9]+(---|\.)sn-(2x3|ni5|j5o)[a-z0-9]{5}\.'+host.replace('.',r'\.')+'$':
            return [f'DOMAIN-WILDCARD,r*{sep}sn-{region}?????.{host}'
                    for sep in ('.','---') for region in ('2x3','ni5','j5o')]
    raise ValueError('unmapped Surge rule: '+line)


def render(name):
    source = ROOT / 'mihomo' / SOURCES[name] / (name+'.list')
    rows = [row for line in lines(source.read_text()) for row in convert(line)]
    if not rows or len(rows)!=len(set(rows)):
        raise ValueError('empty or duplicate Surge rules: '+name)
    return '# Generated from '+str(source.relative_to(ROOT))+'\n'+'\n'.join(rows)+'\n'


if __name__ == '__main__':
    for name in SOURCES:
        write_atomic(DEST/(name+'.list'),render(name))
