#!/usr/bin/env python3
"""Merge upstream rule sources + local extras into mihomo/rules/*.list.

Config: scripts/upstream.yaml. Extras: mihomo/rules-extra/<name>.list
(rules upstream does not cover; preserved verbatim through merges).
Safety: a failed source or a wild count swing aborts that ruleset and
keeps the previous file. Files are only rewritten when rules change.
Usage: merge_upstream.py [--dry-run] [--only name ...]
"""
import argparse, pathlib, sys, urllib.request

try:
    import yaml
except ImportError:
    sys.exit("PyYAML required: pip install pyyaml")

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / "scripts/upstream.yaml"
EXTRAS_DIR = ROOT / "mihomo/rules-extra"
UA = {"User-Agent": "barogram-rulesets-updater/1.0"}
DOMAIN_TYPES = {"DOMAIN", "DOMAIN-SUFFIX"}
KEEP_TYPES = DOMAIN_TYPES | {"IP-CIDR", "IP-CIDR6", "IP-ASN", "DOMAIN-REGEX", "AND"}


def fetch(url):
    """Fetch with retry; raw.githubusercontent.com falls back to jsDelivr mirror."""
    import time
    urls = [url]
    if url.startswith("https://raw.githubusercontent.com/"):
        rest = url[len("https://raw.githubusercontent.com/"):]
        owner, repo, branch, path = rest.split("/", 3)
        urls.append(f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}")
    last = None
    for attempt in range(3):
        for u in urls:
            try:
                req = urllib.request.Request(u, headers=UA)
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.read().decode("utf-8", "replace")
            except Exception as e:
                last = e
        time.sleep(2 * (attempt + 1))
    raise last


def parse_geosite(text):
    rules = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("+."):
            rules.append(f"DOMAIN-SUFFIX,{line[2:].lower()}")
        elif ":" in line:  # keyword:/regexp:/full: handled below, others skipped
            kind, _, val = line.partition(":")
            if kind == "full":
                rules.append(f"DOMAIN,{val.lower()}")
            # keyword/regexp intentionally dropped: too broad for vendor groups
        else:
            rules.append(f"DOMAIN,{line.lower()}")
    return rules


def parse_classical(text):
    rules = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(",")
        if parts[0] not in KEEP_TYPES:
            continue  # drops DOMAIN-KEYWORD etc.
        if parts[0] in DOMAIN_TYPES:
            if len(parts) < 2 or "." not in parts[1]:
                continue
            rules.append(f"{parts[0]},{parts[1].lower()}")
        elif parts[0] == "AND":
            rules.append(line.rsplit(",", 1)[0] if parts[-1] not in ("no-resolve",) else line)
        else:  # IP rules, keep no-resolve
            body = ",".join(parts[:2])
            if "no-resolve" in parts:
                body += ",no-resolve"
            rules.append(body)
    return rules


PARSERS = {"geosite": parse_geosite, "classical": parse_classical}


def rule_domain(rule):
    p = rule.split(",")
    return p[1].lower() if p[0] in DOMAIN_TYPES and len(p) > 1 else None


def excluded(rule, excludes):
    dom = rule_domain(rule)
    if not dom:
        return False
    # only broad suffix rules are excluded; precise DOMAIN under them is allowed
    if not rule.startswith("DOMAIN-SUFFIX,"):
        return False
    return any(dom == e or dom.endswith("." + e) for e in excludes)


def dedupe(rules):
    """Drop exact dupes and domain rules subsumed by a broader DOMAIN-SUFFIX."""
    suffixes = {rule_domain(r) for r in rules if r.startswith("DOMAIN-SUFFIX,")}
    out = []
    for r in rules:
        dom = rule_domain(r)
        if dom:
            parts = dom.split(".")
            parents = {".".join(parts[k:]) for k in range(1, len(parts))}
            if parents & suffixes:
                continue
            if r.startswith("DOMAIN,") and dom in suffixes:
                continue
        out.append(r)
    order = {"DOMAIN": 0, "DOMAIN-SUFFIX": 1, "DOMAIN-REGEX": 2,
              "IP-CIDR": 3, "IP-CIDR6": 4, "IP-ASN": 5, "AND": 6}
    return sorted(set(out), key=lambda r: (order.get(r.split(",")[0], 9), r))


def read_rules(path):
    if not path.exists():
        return []
    return [l.strip() for l in path.read_text().splitlines()
            if l.strip() and not l.strip().startswith("#")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", nargs="*", default=None)
    args = ap.parse_args()

    cfg = yaml.safe_load(CONFIG.read_text())
    global_exclude = [e.lower() for e in cfg.get("global_exclude", [])]
    changed, failed = [], []

    for name, spec in cfg["rulesets"].items():
        if args.only and name not in args.only:
            continue
        if spec.get("mode") != "merge":
            print(f"{name}: manual, skipped")
            continue
        out_path = ROOT / spec["output"]
        old_rules = read_rules(out_path)
        excludes = global_exclude + [e.lower() for e in spec.get("exclude", [])]
        merged, source_notes = [], []
        try:
            for src in spec["sources"]:
                parsed = PARSERS[src["format"]](fetch(src["url"]))
                inc = src.get("include_suffixes")
                if inc:
                    parsed = [r for r in parsed
                              if (rule_domain(r) or "").split(".")[-2:] and
                              any((rule_domain(r) or "") == s or
                                  (rule_domain(r) or "").endswith("." + s) for s in inc)]
                kept = [r for r in parsed if not excluded(r, excludes)]
                merged += kept
                source_notes.append(f"{src['name']} ({len(kept)})")
        except Exception as e:
            print(f"{name}: SOURCE FAILED ({e}), keeping previous file")
            failed.append(name)
            continue
        extras = read_rules(EXTRAS_DIR / f"{name}.list")
        new_rules = dedupe(merged + extras)
        if old_rules and not (0.5 * len(old_rules) <= len(new_rules) <= max(3 * len(old_rules) + 50, 200)):
            print(f"{name}: count swing {len(old_rules)} -> {len(new_rules)}, keeping previous file")
            failed.append(name)
            continue
        if new_rules == dedupe(old_rules) and "自动生成" in out_path.read_text():
            print(f"{name}: unchanged ({len(new_rules)} rules)")
            continue
        print(f"{name}: {len(old_rules)} -> {len(new_rules)} rules "
              f"[{' + '.join(source_notes)} + extras ({len(extras)})]")
        changed.append(name)
        if not args.dry_run:
            header = [f"# {name}（目标策略组：{spec['target']}）",
                      "# 自动生成：scripts/merge_upstream.py 合并上游 + mihomo/rules-extra/"
                      f"{name}.list，勿直接编辑",
                      "# 上游：" + "；".join(source_notes), ""]
            out_path.write_text("\n".join(header + new_rules) + "\n")

    print(f"\nchanged: {changed or 'none'}; failed: {failed or 'none'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
