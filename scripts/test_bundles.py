import unittest
from unittest.mock import patch

import build_bundles as build
from merge_upstream import dedupe, parse_classical, read_rules


class BundleTests(unittest.TestCase):
    def test_committed_bundles(self):
        self.assertEqual({p.stem for p in build.DEST.glob('*.list')}, set(build.BUNDLES))
        for name, (local, remote) in build.BUNDLES.items():
            rows = read_rules(build.DEST / (name + '.list'))
            self.assertTrue(rows)
            self.assertEqual(rows, dedupe(rows), name)
            for rule in rows:
                if rule.startswith('DOMAIN-REGEX,'):
                    self.assertEqual(name, 'gemini')
                    self.assertIn(rule, list(build.local_rules('gemini_session')))
                else:
                    self.assertEqual(parse_classical(rule), [rule])
            inherited = [r for key in local for r in build.local_rules(key)]
            self.assertEqual(dedupe(rows + inherited), rows)
            if not remote:
                self.assertEqual(rows, dedupe(inherited))

    def test_apple_boundaries(self):
        rules = build.ROOT / 'mihomo/rules'
        self.assertEqual((rules / 'daily.list').read_text(), build.legacy_daily())
        for key, hosts in {
            'apple-direct': 'gsa.apple.com gsas.apple.com gsa-gpk.apple.com idmsa.apple.com',
            'apple-push': 'push.apple.com push-apple.com.akadns.net courier-push-apple.com.akadns.net courier2-push-apple.com.akadns.net courier-sandbox-push-apple.com.akadns.net',
            'apple-intelligence': 'apple-relay.apple.com apple-relay.fastly-edge.com apple-relay.cloudflare.com cp4.cloudflare.com',
        }.items():
            entries = list(build.local_rules(key))
            self.assertTrue(set(hosts.split()) <= {r.split(',')[1] for r in entries})
            for path in [*rules.glob('*.list'), *build.DEST.glob('*.list')]:
                if path.stem == key or (key == 'apple-push' and path.stem == 'daily'):
                    continue
                for row in read_rules(path):
                    kind, host, *_ = row.split(',')
                    # Exact relay names must precede the generic Cloudflare suffix in clients.
                    if (key, path.stem, row) == ('apple-intelligence', 'cloudflare', 'DOMAIN-SUFFIX,cloudflare.com'):
                        continue
                    for entry in entries:
                        target = entry.split(',')[1]
                        if kind in ('DOMAIN', 'DOMAIN-SUFFIX'):
                            self.assertFalse(host == target or (kind == 'DOMAIN-SUFFIX' and
                                             target.endswith('.' + host)), (path, row, target))

    def test_targets(self):
        expected = {
            'gemini': ['labs.google', 'accounts.google.com', 'aida.googleapis.com'],
            'us_priority': ['paypal.com', 'tiktok.com', 'chase.com', 'linkedin.com'],
            'crypto': ['binance.com', 'bybit-exchange.github.io', 'okx.com.cdn.cloudflare.net'],
            'social': ['telegram.org', 'x.com', 'discord.com', 'discord-attachments-uploads-prd.storage.googleapis.com'],
            'media': ['netflix.com', 'primevideo.com'],
            'daily': ['push.apple.com', 'cloudflarestorage.com'],
            'japan': ['mercari.jp', 'reddit.com', 'redditstatus.com'],
        }
        for key, required in expected.items():
            rows = read_rules(build.DEST / (key + '.list'))
            domains = {r.split(',')[1] for r in rows}
            self.assertTrue(set(required) <= domains, key)
            if key == 'us_priority':
                self.assertFalse(domains & build.GOOGLE)
            if key == 'gemini':
                self.assertTrue(any(r.startswith('DOMAIN-REGEX,') for r in rows))

    def test_no_publication_on_missing_or_unsupported_data(self):
        for text in ('', 'valid.example\nregexp:.*', '<html>'):
            with patch.object(build, 'fetch', return_value=text), patch.object(build, 'write_atomic') as write:
                with self.assertRaises(ValueError):
                    build.main()
                write.assert_not_called()

    def test_count_guard(self):
        with self.assertRaises(ValueError):
            build.render('social', {k:['DOMAIN,a.example'] for k in ('discord', 'telegram', 'twitter')})
