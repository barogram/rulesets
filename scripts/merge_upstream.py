#!/usr/bin/env python3
"""Merge public sources and local extras while preserving failed rulesets."""
import argparse
import ipaddress
import os
import pathlib
import re
import sys
import tempfile
import time
import urllib.request

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / "scripts/upstream.yaml"
EXTRAS_DIR = ROOT / "mihomo/rules-extra"
UA = {"User-Agent": "barogram-rulesets-updater/1.1"}
DOMAIN_TYPES = {"DOMAIN", "DOMAIN-SUFFIX"}
KEEP_TYPES = DOMAIN_TYPES | {"IP-CIDR", "IP-CIDR6", "IP-ASN"}
DROP_TYPES = {"DOMAIN-KEYWORD", "DOMAIN-REGEX", "AND", "OR", "NOT"}
DOMAIN_PATTERN = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")


def fetch(url):
    """Retry transport errors. Mirror fallback has the same owner, repo and ref."""
    urls = [url]
    if url.startswith("https://raw.githubusercontent.com/"):
        owner, repo, branch, path = url.removeprefix("https://raw.githubusercontent.com/").split("/", 3)
        urls.append(f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}")
    last = None
    for attempt in range(3):
        for candidate in urls:
            try:
                with urllib.request.urlopen(urllib.request.Request(candidate, headers=UA), timeout=30) as response:
                    body = response.read(5_000_001)
                if len(body) > 5_000_000:
                    raise ValueError("source exceeds 5 MB")
                return body.decode("utf-8-sig")
            except (OSError, UnicodeError, ValueError) as error:
                last = error
        if attempt < 2:
            time.sleep(2 * (attempt + 1))
    raise last


def domain(value):
    value = value.lower().rstrip(".")
    if not DOMAIN_PATTERN.fullmatch(value):
        raise ValueError(f"invalid domain {value!r}")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return value
    raise ValueError("IP address used as a domain")


def lines(text):
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith(("#", "//")):
            yield line


def parse_geosite(text):
    rules = []
    for line in lines(text):
        if line.startswith("+."):
            rules.append("DOMAIN-SUFFIX," + domain(line[2:]))
        elif ":" in line:
            kind, _, value = line.partition(":")
            if kind == "full":
                rules.append("DOMAIN," + domain(value))
            elif kind not in {"keyword", "regexp"}:
                raise ValueError(f"unknown geosite entry {line!r}")
        else:
            rules.append("DOMAIN," + domain(line))
    return rules


def parse_classical(text):
    rules = []
    for line in lines(text):
        parts = [part.strip() for part in line.split(",")]
        kind = parts[0]
        if kind in DROP_TYPES:
            continue
        if kind not in KEEP_TYPES or len(parts) < 2:
            raise ValueError(f"invalid classical entry {line!r}")
        tail = parts[2:]
        if kind not in DOMAIN_TYPES and tail and tail[-1] == "no-resolve":
            tail.pop()
        if len(tail) > 1 or (tail and tail[0] in ("", "no-resolve")):
            raise ValueError(f"unexpected fields in {line!r}")
        if kind in DOMAIN_TYPES:
            value = domain(parts[1])
        elif kind in {"IP-CIDR", "IP-CIDR6"}:
            network = ipaddress.ip_network(parts[1], strict=False)
            if network.version != (4 if kind == "IP-CIDR" else 6):
                raise ValueError(f"IP family mismatch {line!r}")
            value = str(network)
        else:
            if not parts[1].isdigit() or not 1 <= int(parts[1]) <= 4294967295:
                raise ValueError(f"invalid ASN {line!r}")
            value = str(int(parts[1]))
        rule = kind + "," + value
        if kind not in DOMAIN_TYPES and "no-resolve" in parts[2:]:
            rule += ",no-resolve"
        rules.append(rule)
    return rules


PARSERS = {"geosite": parse_geosite, "classical": parse_classical}


def rule_domain(rule):
    parts = rule.split(",")
    return parts[1] if parts[0] in DOMAIN_TYPES else None


def excluded(rule, excludes):
    value = rule_domain(rule)
    return bool(value and rule.startswith("DOMAIN-SUFFIX,") and
                any(value == item or value.endswith("." + item) for item in excludes))


def dedupe(rules):
    suffixes = {rule_domain(rule) for rule in rules if rule.startswith("DOMAIN-SUFFIX,")}
    result = []
    for rule in rules:
        value = rule_domain(rule)
        if value:
            parts = value.split(".")
            if any(".".join(parts[index:]) in suffixes for index in range(1, len(parts))):
                continue
            if rule.startswith("DOMAIN,") and value in suffixes:
                continue
        result.append(rule)
    order = {"DOMAIN": 0, "DOMAIN-SUFFIX": 1, "IP-CIDR": 3, "IP-CIDR6": 4, "IP-ASN": 5}
    return sorted(set(result), key=lambda rule: (order.get(rule.split(",")[0], 9), rule))


def read_rules(path):
    return list(lines(path.read_text())) if path.exists() else []


def rule_filter(spec, global_exclude):
    excludes = spec.get("exclude", [])
    # Use a per-list exception only for explicitly reviewed children, never a shared root.
    allowed_suffixes = {domain(s) for s in spec.get("allow_suffixes", [])}
    if any(not any(s.endswith("." + root) for root in global_exclude)
           or s in global_exclude or s in excludes for s in allowed_suffixes):
        raise ValueError("suffix exception must be a child of an excluded root")
    excluded_rules = set(spec.get("exclude_rules", []))
    excluded_types = set(spec.get("exclude_types", []))

    def allowed(rule):
        return (rule not in excluded_rules and
                not excluded(rule, excludes) and
                (not excluded(rule, global_exclude) or rule_domain(rule) in allowed_suffixes) and
                rule.split(",")[0] not in excluded_types)

    return allowed


def merge(name, spec, global_exclude, fetcher=None):
    fetcher = fetch if fetcher is None else fetcher
    allowed = rule_filter(spec, global_exclude)
    merged, notes = [], []
    if not spec.get("sources"):
        raise ValueError("merge ruleset has no sources")
    for source in spec["sources"]:
        parsed = PARSERS[source["format"]](fetcher(source["url"]))
        if not parsed:
            raise ValueError(f"{source['name']}: empty source")
        include = source.get("include_suffixes")
        if include:
            parsed = [rule for rule in parsed if rule_domain(rule) and
                      any(rule_domain(rule) == suffix or rule_domain(rule).endswith("." + suffix)
                          for suffix in include)]
            if not parsed:
                raise ValueError(f"{source['name']}: include filter matched no rules")
        kept = [rule for rule in parsed if allowed(rule)]
        merged.extend(kept)
        notes.append(f"{source['name']} ({len(kept)})")
        if len(kept) != len(parsed):
            print(f"{name}: {source['name']} filtered {len(parsed) - len(kept)} upstream rules")
    extra_path = EXTRAS_DIR / f"{name}.list"
    extras = parse_classical(extra_path.read_text()) if extra_path.exists() else []
    kept_extras = [rule for rule in extras if allowed(rule)]
    result = dedupe(merged + kept_extras)
    if not result:
        raise ValueError("no rules remain after filtering")
    if len(extras) != len(kept_extras):
        print(f"{name}: filtered {len(extras) - len(kept_extras)} local rules")
    return result, notes, len(kept_extras)


def render(name, spec, rules, notes):
    header = [f"# {name}（目标策略组：{spec['target']}）",
              "# 自动生成：scripts/merge_upstream.py 合并上游 + mihomo/rules-extra/"
              f"{name}.list，勿直接编辑", "# 上游：" + "；".join(notes), ""]
    return "\n".join(header + rules) + "\n"


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix="." + path.name, dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(temporary, path)
    finally:
        pathlib.Path(temporary).unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--only", nargs="+")
    args = parser.parse_args(argv)
    config = yaml.safe_load(CONFIG.read_text())
    specs = config["rulesets"]
    if args.only and set(args.only) - specs.keys():
        parser.error("unknown rulesets: " + ", ".join(sorted(set(args.only) - specs.keys())))
    changed, failed = [], []
    for name, spec in specs.items():
        if args.only and name not in args.only:
            continue
        if spec.get("mode") != "merge":
            print(f"{name}: manual, skipped")
            continue
        path = ROOT / spec["output"]
        previous = path.read_text() if path.exists() else ""
        old_rules = read_rules(path)
        try:
            rules, notes, extra_count = merge(name, spec, config.get("global_exclude", []))
            if old_rules and not (0.5 * len(old_rules) <= len(rules) <= max(3 * len(old_rules) + 50, 200)):
                raise ValueError(f"count swing {len(old_rules)} -> {len(rules)}")
            candidate = render(name, spec, rules, notes)
        except (OSError, ValueError, KeyError, UnicodeError) as error:
            print(f"{name}: FAILED ({error}), keeping previous file")
            failed.append(name)
            continue
        if previous == candidate:
            print(f"{name}: unchanged ({len(rules)} rules)")
            continue
        print(f"{name}: {len(old_rules)} -> {len(rules)} rules [{'; '.join(notes)}; extras {extra_count}]")
        changed.append(name)
        if not args.dry_run:
            write_atomic(path, candidate)
    print(f"\nchanged: {changed or 'none'}; failed: {failed or 'none'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
