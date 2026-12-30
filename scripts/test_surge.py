import unittest
from build_surge import DEST, SOURCES, DOMAINS, convert, render, domain_set


class Surge(unittest.TestCase):
    def test_artifacts(self):
        for name in SOURCES:
            self.assertEqual(render(name),(DEST/(name+'.list')).read_text())
        self.assertIn('DOMAIN-WILDCARD,*-aiplatform.googleapis.com',render('gemini'))
        self.assertIn('DOMAIN-WILDCARD,r*---sn-ni5?????.googlevideo.com',render('direct'))
        self.assertIn('(PROTOCOL,UDP),(DEST-PORT,443)',render('reject'))

    def test_apns(self):
        rows = render('apple-push-ip').splitlines()[1:]
        self.assertEqual(len(rows), 9)
        self.assertEqual(sum('(IP-CIDR6,' in r for r in rows), 4)
        for r in rows:
            self.assertIn('(PROTOCOL,TCP)', r)
            self.assertIn('(DEST-PORT,5223),(DEST-PORT,443),(DEST-PORT,2197)', r)
            self.assertTrue(r.endswith(',no-resolve))'))
        domains = (DEST.parent.parent / 'mihomo/rules/apple-push.list').read_text().splitlines()
        self.assertNotIn('DOMAIN-SUFFIX,akadns.net', domains)
        self.assertNotIn('DOMAIN-KEYWORD,apple.com.edgekey.net', domains)

    def test_no_silent_drops(self):
        with self.assertRaises(ValueError):
            convert('DOMAIN-REGEX,.*')

    def test_domains(self):
        for name in DOMAINS:
            data = (DEST/(name+'.list')).read_text()
            upstream = '\n'.join('+'+r if r.startswith('.') else r for r in data.splitlines())
            self.assertEqual(domain_set(name, upstream), data)
        self.assertEqual(domain_set('linuxdo', '+.linux.do\nexample.org\n+.linux.do'), '.linux.do\nexample.org\n')
        for bad in ('+.cn', '+.com', 'DOMAIN,x.y', '*.x.y', 'https://linux.do', '1.1.1.1'):
            with self.assertRaises(ValueError):
                domain_set('linuxdo', '+.linux.do\n'+bad)
        with self.assertRaises(ValueError):
            domain_set('geolocation-not-cn', '+.google.com')
