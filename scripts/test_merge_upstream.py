import contextlib
import io
import pathlib
import tempfile
import unittest
from unittest.mock import patch

import yaml
import merge_upstream as merge


class ParsingTests(unittest.TestCase):
    def test_geosite_normalizes_domains(self):
        self.assertEqual(merge.parse_geosite('# source\n+.Example.COM\nfull:API.Example.org\nexample.net'),
                         ['DOMAIN-SUFFIX,example.com', 'DOMAIN,api.example.org', 'DOMAIN,example.net'])

    def test_geosite_drops_broad_matches(self):
        self.assertEqual(merge.parse_geosite('keyword:google\nregexp:.*google.*'), [])

    def test_geosite_rejects_error_pages_and_partial_garbage(self):
        for text in ('<html>upstream unavailable</html>', 'example.com\n<!DOCTYPE html>', 'Not Found', 'example..com', '127.0.0.1', 'payload:'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                merge.parse_geosite(text)

    def test_classical_strips_targets_and_keeps_no_resolve(self):
        self.assertEqual(merge.parse_classical('DOMAIN,API.Example.com,AI\nIP-CIDR,192.0.2.1/24,AI,no-resolve\nIP-ASN,32590,no-resolve'),
                         ['DOMAIN,api.example.com', 'IP-CIDR,192.0.2.0/24,no-resolve', 'IP-ASN,32590,no-resolve'])

    def test_classical_rejects_bad_domains_networks_and_asns(self):
        for text in ('<html>error</html>', 'DOMAIN,example.com\nerror', 'IP-CIDR,::1/128', 'IP-CIDR6,192.0.2.0/24', 'IP-ASN,0', 'IP-ASN,4294967296', 'DOMAIN,bad host.org'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                merge.parse_classical(text)

    def test_broad_classical_matches_are_dropped(self):
        self.assertEqual(merge.parse_classical('DOMAIN-KEYWORD,google\nDOMAIN-REGEX,.*google.*\nAND,((NETWORK,UDP),(DST-PORT,443))'), [])

    def test_dedupe_is_idempotent_and_respects_domain_boundaries(self):
        rules = ['DOMAIN,a.example.org', 'DOMAIN-SUFFIX,example.org', 'DOMAIN-SUFFIX,sub.example.org',
                 'DOMAIN,example.org', 'DOMAIN,notexample.org', 'DOMAIN-SUFFIX,example.org']
        expected = ['DOMAIN,notexample.org', 'DOMAIN-SUFFIX,example.org']
        self.assertEqual(merge.dedupe(rules), expected)
        self.assertEqual(merge.dedupe(expected), expected)


class PreservationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temporary.name)
        self.extra = self.root / 'extra'
        self.extra.mkdir()
        self.patches = [patch.object(merge, 'ROOT', self.root), patch.object(merge, 'EXTRAS_DIR', self.extra),
                        patch.object(merge, 'CONFIG', self.root / 'upstream.yaml')]
        for item in self.patches:
            item.start()
        self.addCleanup(self.temporary.cleanup)
        for item in self.patches:
            self.addCleanup(item.stop)
        self.output = self.root / 'rules.list'
        self.output.write_text('# original\nDOMAIN,old.example.org\n')
        self.original = self.output.read_bytes()
        self.spec = {'output': 'rules.list', 'target': 'AI', 'mode': 'merge',
                     'sources': [{'name': 'one', 'url': 'https://example.org/one', 'format': 'geosite'}]}
        self.config = {'rulesets': {'test': self.spec}, 'global_exclude': ['shared.org']}
        self.save_config()

    def save_config(self):
        merge.CONFIG.write_text(yaml.safe_dump(self.config))

    def run_main(self, body, args=None):
        with patch.object(merge, 'fetch', return_value=body), contextlib.redirect_stdout(io.StringIO()):
            return merge.main(args or [])

    def test_empty_source_preserves_old_file(self):
        self.assertEqual(self.run_main('# comment only'), 1)
        self.assertEqual(self.output.read_bytes(), self.original)

    def test_failed_source_preserves_old_file(self):
        with patch.object(merge, 'fetch', side_effect=OSError('offline')), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(merge.main([]), 1)
        self.assertEqual(self.output.read_bytes(), self.original)

    def test_one_empty_source_cannot_hide_behind_a_valid_source(self):
        self.spec['sources'].append({'name': 'two', 'url': 'https://example.org/two', 'format': 'geosite'})
        self.save_config()
        with patch.object(merge, 'fetch', side_effect=['new.example.org', '']), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(merge.main([]), 1)
        self.assertEqual(self.output.read_bytes(), self.original)

    def test_invalid_source_preserves_old_file(self):
        self.assertEqual(self.run_main('new.example.org\n<html>Oops</html>'), 1)
        self.assertEqual(self.output.read_bytes(), self.original)

    def test_empty_include_filter_is_failure(self):
        self.spec['sources'][0]['include_suffixes'] = ['vendor.org']
        self.save_config()
        self.assertEqual(self.run_main('other.example.org'), 1)
        self.assertEqual(self.output.read_bytes(), self.original)

    def test_count_guard_preserves_old_file(self):
        self.output.write_text('\n'.join(f'DOMAIN,item{i}.example.org' for i in range(10)) + '\n')
        before = self.output.read_bytes()
        self.assertEqual(self.run_main('only.example.org'), 1)
        self.assertEqual(self.output.read_bytes(), before)

    def test_filters_apply_to_extras_and_sources(self):
        self.spec['exclude_types'] = ['IP-ASN']
        self.spec['exclude_rules'] = ['DOMAIN,blocked.example.org']
        (self.extra / 'test.list').write_text('DOMAIN-SUFFIX,shared.org\nDOMAIN,blocked.example.org\nIP-ASN,20473\nDOMAIN,vendor.shared.org\n')
        with contextlib.redirect_stdout(io.StringIO()):
            rules, _, _ = merge.merge('test', self.spec, ['shared.org'], lambda url: '+.shared.org\nvalid.example.org')
        self.assertEqual(rules, ['DOMAIN,valid.example.org', 'DOMAIN,vendor.shared.org'])

    def test_initial_file_creation_and_second_run_are_identical(self):
        self.output.unlink()
        self.assertEqual(self.run_main('new.example.org'), 0)
        first = self.output.read_bytes()
        self.assertEqual(self.run_main('new.example.org'), 0)
        self.assertEqual(self.output.read_bytes(), first)

    def test_dry_run_writes_nothing(self):
        self.assertEqual(self.run_main('new.example.org', ['--dry-run']), 0)
        self.assertEqual(self.output.read_bytes(), self.original)

    def test_manual_output_is_never_rewritten(self):
        self.spec['mode'] = 'manual'
        self.save_config()
        self.assertEqual(self.run_main('<html>'), 0)
        self.assertEqual(self.output.read_bytes(), self.original)

    def test_unknown_only_name_fails(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            merge.main(['--only', 'typo'])
        self.assertEqual(error.exception.code, 2)

    def test_atomic_replace_failure_keeps_original_and_removes_temporary(self):
        with patch.object(merge.os, 'replace', side_effect=OSError('replace failed')), self.assertRaises(OSError):
            merge.write_atomic(self.output, 'new')
        self.assertEqual(self.output.read_bytes(), self.original)
        self.assertEqual(list(self.root.glob('.rules.list*')), [])


class RepositoryTests(unittest.TestCase):
    def test_all_committed_mihomo_rules_are_valid(self):
        config = yaml.safe_load(merge.CONFIG.read_text())
        for name, spec in config['rulesets'].items():
            path = merge.ROOT / spec['output']
            with self.subTest(path=path.name):
                self.assertTrue(merge.read_rules(path))
                if spec['mode'] == 'merge':
                    self.assertTrue(merge.parse_classical(path.read_text()))
        for path in merge.EXTRAS_DIR.glob('*.list'):
            with self.subTest(extra=path.name):
                self.assertTrue(merge.parse_classical(path.read_text()))

    def test_development_and_ai_ownership(self):
        dev = set(merge.read_rules(merge.ROOT / 'mihomo/rules/dev_tools.list'))
        for suffix in ('github.com', 'githubusercontent.com', 'ghcr.io', 'githubcopilot.com'):
            self.assertNotIn('DOMAIN-SUFFIX,' + suffix, dev)
        self.assertNotIn('DOMAIN,pkg-containers.githubusercontent.com', dev)
        for suffix in ('npmjs.org', 'npmjs.com', 'gitlab.com', 'docker.com', 'docker.io'):
            self.assertIn('DOMAIN-SUFFIX,' + suffix, dev)
        ai = set(merge.read_rules(merge.ROOT / 'mihomo/rules/ai_assistant.list'))
        self.assertIn('DOMAIN-SUFFIX,githubcopilot.com', ai)
        self.assertIn('DOMAIN,copilot-proxy.githubusercontent.com', ai)
        self.assertIn('DOMAIN,designer.microsoft.com', ai)
        self.assertNotIn('DOMAIN-SUFFIX,sora.com', ai)
        self.assertNotIn('DOMAIN-SUFFIX,anthropic-cdn.com', ai)

    def test_vendor_groups_do_not_claim_shared_networks(self):
        cloudflare = merge.read_rules(merge.ROOT / 'mihomo/rules/cloudflare.list')
        self.assertTrue(all(rule.startswith(('DOMAIN,', 'DOMAIN-SUFFIX,')) for rule in cloudflare))
        openai = merge.read_rules(merge.ROOT / 'mihomo/rules/openai.list')
        self.assertFalse(any(rule.startswith('IP-ASN,') for rule in openai))
        for suffix in ('algolia.net', 'launchdarkly.com', 'segment.io', 'identrust.com', 'host.livekit.cloud', 'turn.livekit.cloud'):
            self.assertNotIn('DOMAIN-SUFFIX,' + suffix, openai)
        self.assertIn('DOMAIN-SUFFIX,chatgpt.livekit.cloud', openai)
        self.assertIn('DOMAIN,anthropic.auth0.com', merge.read_rules(merge.ROOT / 'mihomo/rules/claude.list'))

    def test_workflow_write_permission_is_limited_to_scheduled_merge(self):
        workflow = yaml.load((merge.ROOT / '.github/workflows/update-rulesets.yml').read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(workflow['permissions'], {'contents': 'read'})
        self.assertEqual(workflow['jobs']['merge']['permissions'], {'contents': 'write'})
        self.assertIn("github.event_name == 'schedule'", workflow['jobs']['merge']['if'])
        self.assertIn('pull_request', workflow['on'])
        self.assertNotIn('pull_request_target', workflow['on'])


if __name__ == '__main__':
    unittest.main()
