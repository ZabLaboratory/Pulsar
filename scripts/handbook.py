"""Check repository guides and prepare the copy shipped with each runtime."""

import argparse
import json
import posixpath
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/ZabLaboratory/Pulsar"
LINK = re.compile(r'''(?P<prefix>\]\(|(?:href|src)=["'])(?P<url>[^)\s"']+)''')
FENCE = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.MULTILINE | re.DOTALL)
# Only these reviewed pages ship. Never copy a generated or vendored README.
GUIDES = {"trinity/README.md"} | {
    f"trinity/{section}/README.md" for section in (
        "cell", "concordia", "concordia/frames", "continuum", "mixer",
        "scanlines", "studio", "theseus", "twin",
    )
}


def read(path):
    return (ROOT / path).read_text(encoding="utf-8-sig")


def destination(page, url):
    link = urlsplit(url)
    if link.scheme or link.netloc:
        return None
    path = unquote(link.path)
    target = posixpath.normpath(posixpath.join(posixpath.dirname(page), path)) if path else page
    return target, unquote(link.fragment)


def anchors(text):
    for title in re.findall(r"^#+ +(.+)$", text, re.MULTILINE):
        yield re.sub(r"[^\w -]", "", title.strip().lower()).replace(" ", "-")


def check_release():
    # Published hashes stay on the last verified release until the next
    # tag has produced real archives. Allow at most one patch in flight.
    build = read("VERSION").strip()
    version = read("docs/RELEASE_VERSION").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid published version")
    series, patch = version.rsplit(".", 1)
    if build not in (version, f"{series}.{int(patch) + 1}"):
        raise ValueError("Archive inventory out of sync with VERSION")
    locked = json.loads(read("package-lock.json"))["packages"]
    assets = {f"pulsar-windows-x64{variant}-v{version}.zip" for variant in ("", "-full")}
    assets.add("prism-pulsar-runtime-manifest.json")
    for package in ("pulsar-client", "pulsar-bundle", "pulsar-bundle-full"):
        manifest = json.loads(read(f"packages/{package}/package.json"))
        for entry in (manifest, locked[f"packages/{package}"]):
            if entry["version"] != build:
                raise ValueError(f"{package} differs from VERSION")
            if package != "pulsar-client" and entry["dependencies"]["@clodocapeo/pulsar-client"] != build:
                raise ValueError(f"{package} must pin the matching client")
        assets.add(f"clodocapeo-{package}-{version}.tgz")

    hashes = {}
    for line in read("docs/SHA256SUMS").splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  ([a-z0-9.-]+)", line)
        if not match or match[2] in hashes:
            raise ValueError("Malformed or duplicate SHA256SUMS entry")
        hashes[match[2]] = match[1]
    if assets != hashes.keys():
        raise ValueError(f"Unexpected release inventory: {assets.symmetric_difference(hashes)}")
    guide = read("docs/DISTRIBUTION.md")
    for name in assets:
        if f"{REPO}/releases/download/v{version}/{name}" not in guide:
            raise ValueError(f"Missing download URL for {name}")
    for page in ("README.md", "docs/PRISM-EMBEDDING.md"):
        if hashes[f"pulsar-windows-x64-full-v{version}.zip"] not in read(page):
            raise ValueError(f"{page} digest differs from SHA256SUMS")


def check():
    # Use Git spelling even on case-insensitive hosts. Exclude builds and vendor trees.
    entries = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
    ).decode("utf-8").split("\0")
    files = {path for path in entries if path and (ROOT / path).exists()}
    known = files | {p.as_posix() for path in files for p in Path(path).parents}
    pages = {p: FENCE.sub("", read(p)) for p in files if p.lower().endswith(".md")}
    if not GUIDES.issubset(pages):
        raise ValueError(f"Missing packaged guides: {GUIDES.difference(pages)}")
    headings = {page: set(anchors(text)) for page, text in pages.items()}
    errors = []
    count = 0
    for page, text in sorted(pages.items()):
        for match in LINK.finditer(text):
            result = destination(page, match["url"])
            if result is None:
                continue
            target, fragment = result
            count += 1
            if target not in known or (fragment and target in pages and fragment not in headings[target]):
                errors.append(f"{page} -> {match['url']}")
    if errors:
        raise ValueError("Unresolved handbook references:\n" + "\n".join(errors))
    check_release()
    print(f"Checked {len(pages)} Markdown files, {count} local references and six release entries.")


def stage(output):
    """Keep local navigation offline. Source files live outside the runtime."""
    if output.resolve() == ROOT:
        raise ValueError("Choose a separate staging directory")

    def rewrite(match):
        result = destination(page, match["url"])
        if result is None or result[0] in GUIDES:
            return match[0]
        path, fragment = result
        if path.startswith(("/", "../")) or not (ROOT / path).exists():
            raise ValueError(f"Missing source reference in {page}: {path}")
        kind = "tree" if (ROOT / path).is_dir() else "blob"
        url = f"{REPO}/{kind}/main/{path}"
        return match["prefix"] + url + ("#" + fragment if fragment else "")

    for page in sorted(GUIDES):
        target = output / page
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(LINK.sub(rewrite, read(page)), encoding="utf-8", newline="\n")
    print(f"Staged {len(GUIDES)} Trinity guides.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    commands.add_parser("stage").add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "check":
        check()
    else:
        stage(args.output)
