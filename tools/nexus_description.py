#!/usr/bin/env python3
"""Send nexusmods/full-description.bbcode.txt to the Nexus Mods page.

usage: nexus_description.py <mod number> <version> [--dry-run]
"""
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.nexusmods.com/v3"
PLACEHOLDER = "{{GAME_VERSION}}"


def render(template, version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+[a-z]?", version):
        sys.exit(f"version must look like 1.2.3 or 1.2.3b, got {version!r}")
    if template.count(PLACEHOLDER) != 1 or template.count("{{") != 1:
        sys.exit(f"the description must contain exactly one {PLACEHOLDER} and no other '{{{{'")
    return template.replace(PLACEHOLDER, version.rstrip("abcdefghijklmnopqrstuvwxyz"))


def normalise(text):
    """What Nexus keeps between PATCH and GET: the visible text and the link targets."""
    text = html.unescape(text)
    links = sorted(re.findall(r"\[url=([^\]]*)\]", text, re.I))
    tags = r"b|i|u|s|color|size|font|center|left|right|list|\*|url|img|line|quote|code|spoiler|heading|youtube"
    text = re.sub(rf"<br\s*/?>|\[/?(?:{tags})(?:=[^\]]*)?\]", "", text, flags=re.I)
    return re.sub(r"\s+", "", text), links


def to_bbcode(live):
    """Turn the line breaks of a GET response back into newlines."""
    return re.sub(r"\n?<br\s*/?>", "\n", live)


def api_key(value):
    key = value.strip()
    # http.client quotes a bad header value in its error, so reject it before it gets there.
    if not re.fullmatch(r"[!-~]+", key):
        sys.exit("NEXUSMODS_API_KEY is not set or is malformed")
    return key


def request(method, url, body=None, key=None):
    headers = {"User-Agent": "nexus-description/1.0", "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    if key:
        headers["apikey"] = key
    try:
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.read().decode()
    except urllib.error.HTTPError as error:
        sys.exit(f"{method} {url} failed: HTTP {error.code}\n{error.read().decode(errors='replace')}")
    except (OSError, ValueError) as error:
        sys.exit(f"{method} {url} failed: {error}")


def get_mod(number):
    body = request("GET", f"{API}/games/crimsondesert/mods/{number}")
    try:
        data = json.loads(body)["data"]
        return data["id"], data["description"]
    except (ValueError, KeyError, TypeError):
        sys.exit(f"unexpected response for mod {number}:\n{body}")


def self_test():
    assert render("A {{GAME_VERSION}} B", "1.2.3") == "A 1.2.3 B"
    assert render("{{GAME_VERSION}}", "1.2.3b") == "1.2.3"
    for template, version in [("{{GAME_VERSION}}", "1.2"), ("{{GAME_VERSION}}", "1.2.3\n"),
                              ("none", "1.2.3"), ("{{GAME_VERSION}} {{X}}", "1.2.3"),
                              ("{{GAME_VERSION}}{{GAME_VERSION}}", "1.2.3")]:
        try:
            render(template, version)
        except SystemExit:
            continue
        raise AssertionError((template, version))
    sent = ("[size=3][color=red]a  & 'b' 1.2.3[/color][/size]\n\n[line]\n"
            "[list]\n[*][url=https://x.test/a?b=1&c=2]link[/url]\n[/list]")
    live = ("[color=red]a\xa0 &amp; &#39;b&#39; 1.2.3\n<br />\n<br />[line]\n<br />[list]\n<br />"
            "[*][url=https://x.test/a?b=1&amp;c=2]link[/color][/url][/*]\n<br />[/list]")
    assert normalise(sent) == normalise(live)
    for old, new in [("1.2.3", "1.2.4"), ("x.test/a", "x.test/z"), ("[line]", "[note]"),
                     ("[url=https://x.test/a?b=1&amp;c=2]", "")]:
        assert normalise(sent) != normalise(live.replace(old, new)), (old, new)
    assert to_bbcode("a\n<br />\n<br />b<br />c") == "a\n\nb\nc"
    assert api_key(" abc+/=-\n") == "abc+/=-"
    for bad in ["", " \n", "secret\nkey", "secret key", "secret\x00key"]:
        try:
            api_key(bad)
        except SystemExit as error:
            assert "secret" not in str(error)
            continue
        raise AssertionError("bad key accepted")
    print("self-test passed")


def main(args):
    if args == ["--self-test"]:
        return self_test()
    dry_run = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    if len(args) != 2 or not re.fullmatch(r"[0-9]+", args[0]):
        sys.exit(__doc__)
    number, version = args
    template = (ROOT / "nexusmods" / "full-description.bbcode.txt").read_text(encoding="utf-8")
    text = render(template, version)

    uid, live = get_mod(number)
    (ROOT / "nexus-description-backup.txt").write_text(to_bbcode(live), encoding="utf-8")
    if dry_run:
        print(text)
        return

    key = api_key(os.environ.get("NEXUSMODS_API_KEY", ""))
    request("PATCH", f"{API}/mods/{uid}", {"description": text}, key)
    stored = get_mod(number)[1]
    if normalise(stored) != normalise(text):
        sys.exit(f"the page does not match what was sent; live description is now:\n{stored}")
    print(f"description of mod {number} updated")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
