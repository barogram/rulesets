import contextlib
import io
import pathlib
import re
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

    def test_classical_rejects_ambiguous_trailing_options(self):
        for line in ('DOMAIN,example.com,one,two', 'DOMAIN,example.com,no-resolve',
                     'DOMAIN,example.com,', 'IP-ASN,32590,no-resolve,no-resolve',
                     'IP-CIDR,192.0.2.0/24,no-resolve,policy', 'IP-CIDR6,::/0,,no-resolve'):
            with self.subTest(line=line), self.assertRaises(ValueError):
                merge.parse_classical(line)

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


class ScopeTests(unittest.TestCase):
    def test_suffix_exception_is_exact_and_cannot_override_local_exclusions(self):
        spec = {'sources':[{'name':'demo', 'format':'geosite', 'url':'test'}],
                'allow_suffixes':['ai.vendor.org']}
        sample = lambda _: '+.vendor.org\n+.ai.vendor.org\n+.api.ai.vendor.org\n+.other.vendor.org\nservice.example.org'
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(merge.merge('demo', spec, ['vendor.org'], sample)[0],
                             ['DOMAIN,service.example.org', 'DOMAIN-SUFFIX,ai.vendor.org'])
            spec['exclude'] = ['vendor.org']
            self.assertEqual(merge.merge('demo', spec, ['vendor.org'], sample)[0], ['DOMAIN,service.example.org'])

    def test_shared_root_and_unrelated_exceptions_are_rejected(self):
        for value in ['vendor.org','notvendor.org','other.org']:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'suffix exception'):
                merge.merge('demo', {'allow_suffixes':[value]}, ['vendor.org'])


class RepositoryTests(unittest.TestCase):
    def test_registry_matches_published_files(self):
        specs = yaml.safe_load(merge.CONFIG.read_text())['rulesets']
        self.assertEqual(set(specs), {p.stem for p in (merge.ROOT / 'mihomo/rules').glob('*.list')})
        for name, spec in specs.items():
            self.assertIn(spec['mode'], ('manual', 'merge'))
            self.assertEqual(spec['output'], 'mihomo/rules/' + name + '.list')

    def test_manual_grammar_and_duplicates(self):
        specs = yaml.safe_load(merge.CONFIG.read_text())['rulesets']
        for name, spec in specs.items():
            if spec['mode'] != 'manual':
                continue
            rules = merge.read_rules(merge.ROOT / spec['output'])
            self.assertEqual(len(rules), len(set(rules)), name)
            for rule in rules:
                with self.subTest(name=name, rule=rule):
                    if name == 'apple-push-ip':
                        from build_surge import convert
                        self.assertIn('(PROTOCOL,TCP)', convert(rule)[0])
                    elif name == 'reject':
                        host = re.fullmatch(r'AND,\(\(NETWORK,udp\),\(DST-PORT,443\),\(DOMAIN-SUFFIX,([^,)]+)\)\)', rule)
                        self.assertIsNotNone(host)
                        merge.domain(host[1])
                    elif name == 'direct' and rule in {'DOMAIN-SUFFIX,lan','DOMAIN-SUFFIX,local','DOMAIN-SUFFIX,localdomain'}:
                        # Reserved single-label local zones are not public hostnames.
                        continue
                    elif rule.startswith('DOMAIN-REGEX,'):
                        self.assertIn(name, ('direct','gemini_session'))
                        re.compile(rule.split(',',1)[1])
                    else:
                        self.assertEqual(merge.parse_classical(rule), [rule])

    def test_service_boundaries(self):
        def rows(name):
            return set(merge.read_rules(merge.ROOT / ('mihomo/rules/'+name+'.list')))
        github = rows('github')
        dev = rows('dev_tools')
        gemini = rows('gemini')
        session = rows('gemini_session')
        for host in ('github.com','githubusercontent.com','ghcr.io','rawgit.com','rawgithub.com'):
            self.assertIn('DOMAIN-SUFFIX,'+host, github)
        self.assertFalse(github & (dev | rows('ai_assistant')))
        self.assertFalse(any('copilot' in rule or 'npm' in rule for rule in github))
        for host in ('npm.community','npmjs.org','npmjs.com','xethub.hf.co','cdn-lfs.huggingface.co'):
            self.assertIn('DOMAIN-SUFFIX,'+host, dev)
        self.assertTrue(any(r.startswith('DOMAIN,docker-images-prod.') and r.endswith('.r2.cloudflarestorage.com') for r in dev))
        self.assertIn('DOMAIN-SUFFIX,cloudflarestorage.com',rows('shared_cdn'))
        for host in ('google.com','googleapis.com','googleusercontent.com'):
            self.assertNotIn('DOMAIN-SUFFIX,'+host, gemini | session | rows('google_drive'))
        for host in ('labs.google','aistudio.google.com','gemini.google.com','antigravity.google.com','notebooklm.google.com'):
            self.assertIn('DOMAIN-SUFFIX,'+host, gemini)
        for host in ('accounts.google.com','oauth2.googleapis.com','storage.googleapis.com'):
            self.assertIn('DOMAIN,'+host,session)
            self.assertNotIn('DOMAIN,'+host,gemini)
        pattern, = [r.split(',',1)[1] for r in session if r.startswith('DOMAIN-REGEX,')]
        self.assertTrue(re.search(pattern,'us-central1-aiplatform.googleapis.com'))
        self.assertFalse(re.search(pattern,'us-central1-aiplatform.googleapis.com.example.org'))
        self.assertIn('DOMAIN-SUFFIX,drive.google.com',rows('google_drive'))
        self.assertIn('DOMAIN-SUFFIX,steamcommunity.com',rows('games'))
        self.assertIn('DOMAIN-SUFFIX,binance.com',rows('crypto'))
        self.assertIn('DOMAIN-SUFFIX,elevenlabsusercontent.com',rows('us_priority'))
        self.assertNotIn('DOMAIN-SUFFIX,elevenlabsusercontent.com',rows('ai_assistant'))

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

    def test_published_files_cover_allowed_local_extras(self):
        config = yaml.safe_load(merge.CONFIG.read_text())
        for path in merge.EXTRAS_DIR.glob('*.list'):
            with self.subTest(extra=path.name):
                spec = config['rulesets'][path.stem]
                self.assertEqual(spec['mode'], 'merge')
                allowed = merge.rule_filter(spec, config['global_exclude'])
                rows = merge.read_rules(merge.ROOT / spec['output'])
                extras = [r for r in merge.parse_classical(path.read_text()) if allowed(r)]
                self.assertEqual(rows, merge.dedupe(rows + extras))
                self.assertTrue(all(allowed(r) for r in rows))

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
