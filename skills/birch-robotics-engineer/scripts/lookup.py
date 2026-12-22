"""Locate source passages. A match never verifies compatibility or permits an action."""

import argparse
import hashlib
import http.client
import json
import os
import re
import shutil
import stat
import subprocess
import threading
import unicodedata
from pathlib import Path
from urllib.parse import quote

FILE_LIMIT = 128 << 20
TEXT_LIMIT = 24 << 20
PAGE_LIMIT = 3
SAMPLE = 12
# A number alone may be a section heading, dimension or interface standard.
VERSION_LABEL = re.compile(
    r"(?:#+ )?(?:(?:software|firmware|hardware|sdk|controller|robot|document|system)[ -]?)?"
    r"(?:version|edition|revision|release|rev\.?|firmware|sw|fw|sdk)\s*[:=]?\s*",
    re.IGNORECASE,
)


def labelled_version(text, hit):
    before = text[: hit.start()]
    if VERSION_LABEL.fullmatch(before):
        return True
    return bool(re.fullmatch(r"(?:#+ )?", before) and re.match(r"v\d", hit.group(), re.IGNORECASE))


def term(value):
    value = " ".join(unicodedata.normalize("NFKC", value).split())
    if not 1 <= len(value) <= 160:
        raise ValueError("expected_short_nonempty_term")
    return value


def token(value, *, version=False):
    """Allow joined vendor tags like robot3.1 or fw_v3.1. Do not match 13.1 or 3.1-rc."""
    value = term(value)
    if version:
        value = re.sub(r"^[vV](?=\d)", "", value)
        prefix = r"(?:robot|fw|sdk|firmware)?v?"
        suffix = r"(?![^\W_]|\.\w|[-_+](?!(?:robot|fw|sdk|firmware)[_v\d]))"
    else:
        prefix, suffix = "", r"(?![^\W_]|[-._]\w)"
    return re.compile(r"(?<![^\W_])(?<!\d\.)" + prefix + re.escape(value) + suffix, re.IGNORECASE)


def read_source(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected_regular_file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags | getattr(os, "O_BINARY", 0)), "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > FILE_LIMIT:
            raise ValueError("expected_bounded_regular_file")
        raw = f.read(FILE_LIMIT + 1)
        if len(raw) != info.st_size or os.fstat(f.fileno()).st_mtime_ns != info.st_mtime_ns:
            raise ValueError("source_changed")
        return raw


def pdf_text(raw):
    tool = shutil.which("pdftotext")
    if not tool:
        raise ValueError("pdftotext_unavailable")
    # Bound both pipes without leaving a copy of the manual or extracted text.
    with subprocess.Popen(
        [tool, "-layout", "-enc", "UTF-8", "-", "-"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:

        def feed():
            try:
                with proc.stdin:
                    proc.stdin.write(raw)
            except BrokenPipeError:
                pass

        writer = threading.Thread(target=feed, daemon=True)
        timer = threading.Timer(45, proc.kill)
        timer.start()
        writer.start()
        try:
            output = proc.stdout.read(TEXT_LIMIT + 1)
            if len(output) > TEXT_LIMIT:
                proc.kill()
                raise ValueError("text_limit")
            if proc.wait() != 0:
                raise ValueError("pdf_extraction_failed")
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
            writer.join()
        return output.decode("utf-8-sig")


def local(path, query, *, model=None, version=None, sha256=None, excerpt=False):
    searches = {"query": re.compile(re.escape(term(query)), re.IGNORECASE)}
    if model is not None:
        searches["model"] = token(model)
    if version is not None:
        searches["version"] = token(version, version=True)
    raw = read_source(path)
    digest = hashlib.sha256(raw).hexdigest()
    if sha256 is not None and sha256.lower() != digest:
        raise ValueError("source_changed")
    pdf = path.suffix.lower() == ".pdf"
    if pdf:
        pages = pdf_text(raw).removesuffix("\f").split("\f")
    elif path.suffix.lower() in {".md", ".txt", ".rst"} and b"\0" not in raw:
        if len(raw) > TEXT_LIMIT:
            raise ValueError("text_limit")
        pages = [raw.decode("utf-8-sig")]
    else:
        raise ValueError("expected_pdf_or_utf8_text")

    matches = {name: {"count": 0, "locations": []} for name in searches}
    if version is not None:
        matches["version"]["labelled_lines"] = 0
    markers = ("model", "version")
    for number, page in enumerate(pages, 1):
        page_hits = set()
        for line, text in enumerate(page.splitlines(), 1):
            text = " ".join(unicodedata.normalize("NFKC", text).split())
            for key, pattern in searches.items():
                found = pattern.search(text)
                if not found:
                    continue
                page_hits.add(key)
                group = matches[key]
                group["count"] += 1
                labelled = key == "version" and labelled_version(text, found)
                if labelled:
                    group["labelled_lines"] += 1
                first_label = labelled and group["labelled_lines"] == 1
                if group["count"] <= SAMPLE or first_label:
                    loc = {"line": line}
                    if key == "version":
                        loc["labelled"] = labelled
                    if group["count"] > SAMPLE:
                        group["locations"].pop()
                    if pdf:
                        loc["pdf_page"] = number
                    if excerpt:
                        start = max(0, found.start() - 55)
                        loc["untrusted_excerpt"] = text[start : start + 220]
                    group["locations"].append(loc)
        if pdf:
            for key in markers:
                if key in matches:
                    if number == 1:
                        matches[key]["on_first_page"] = key in page_hits
                        matches[key]["on_query_page"] = False
                    if key in page_hits and "query" in page_hits:
                        matches[key]["on_query_page"] = True
    for group in matches.values():
        group["truncated"] = group["count"] > SAMPLE
    warnings = []
    if pdf and model is not None:
        marker = matches["model"]
        if marker["count"] and not marker["on_first_page"] and not marker["on_query_page"]:
            warnings.append("model_mentioned_elsewhere")
    if version is not None:
        marker = matches["version"]
        if marker["count"] and not marker["labelled_lines"]:
            warnings.append("version_context_unconfirmed")
    found = all(group["count"] for group in matches.values()) and not warnings
    return {
        "status": "review_required" if found else "unresolved",
        "warnings": warnings,
        "sha256": digest,
        "matches": matches,
        "pages": len(pages) if pdf else None,
        "pages_without_text": sum(not p.strip() for p in pages) if pdf else None,
        "scope": "Independent locations only. Check revision, headings, table columns and exclusions.",
    }


def public_page(repo, kind, number):
    # No local search terms, credentials, redirects, response URLs or other hosts.
    con = http.client.HTTPSConnection("api.github.com", timeout=12)
    try:
        con.request(
            "GET",
            f"/repos/{repo}/{kind}?per_page=100&page={number}",
            headers={"User-Agent": "BIRCH-lookup", "Accept": "application/vnd.github+json"},
        )
        with con.getresponse() as reply:
            if reply.status != 200:
                raise ValueError(f"github_http_{reply.status}")
            more = 'rel="next"' in reply.getheader("Link", "")
            data = reply.read((6 << 20) + 1)
            if len(data) > 6 << 20:
                raise ValueError("github_response_too_large")
    finally:
        con.close()
    batch = json.loads(data)
    if not isinstance(batch, list) or len(batch) > 100:
        raise ValueError("invalid_github_response")
    return batch, more


def github(repo, version, kind):
    if (
        kind not in {"releases", "tags"}
        or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}", repo)
        or repo.split("/")[1] in {".", ".."}
    ):
        raise ValueError("expected_public_owner_and_repository")
    exact = token(version, version=True)
    hits = []
    examined = 0
    for number in range(1, PAGE_LIMIT + 1):
        batch, more = public_page(repo, kind, number)
        examined += len(batch)
        for row in batch:
            if not isinstance(row, dict) or not row:
                raise ValueError("invalid_github_record")
            tag = row.get("tag_name" if kind == "releases" else "name")
            if not isinstance(tag, str) or not tag or len(tag) > 256 or tag in {".", ".."}:
                raise ValueError("invalid_github_tag")
            fields = {"tag": tag}
            if kind == "releases":
                fields.update(title=row.get("name"), notes=row.get("body"))
            found = [
                key for key, text in fields.items() if isinstance(text, str) and exact.search(text)
            ]
            if not found:
                continue
            area = "releases/tag" if kind == "releases" else "tree"
            lead = {
                "tag": tag,
                "in": found,
                "url": f"https://github.com/{repo}/{area}/{quote(tag, safe='')}",
                "candidate": "tag" in found and not row.get("prerelease") and not row.get("draft"),
            }
            if kind == "tags":
                commit = row.get("commit")
                if not isinstance(commit, dict) or not re.fullmatch(
                    "[a-f0-9]{40}", str(commit.get("sha"))
                ):
                    raise ValueError("invalid_github_commit")
                lead["commit"] = commit["sha"]
                lead["url"] = f"https://github.com/{repo}/tree/{commit['sha']}"
            hits.append(lead)
        if not more:
            break
    hits.sort(key=lambda m: not m["candidate"])
    candidates = sum(hit["candidate"] for hit in hits)
    status = "unresolved"
    if more or len(hits) > SAMPLE:
        status = "incomplete"
    elif candidates:
        status = "review_required" if candidates == 1 else "ambiguous"
    return {
        "status": status,
        "repository": repo,
        "source": kind,
        "examined": examined,
        "more_pages": more,
        "count": len(hits),
        "matches": hits[:SAMPLE],
        "scope": "Check publisher, product, SDK language, version roles and release notes. Tags may move.",
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="source", required=True)
    doc = commands.add_parser(
        "local", help="offline PDF (Poppler), TXT, Markdown or reStructuredText"
    )
    doc.add_argument("path", type=Path)
    doc.add_argument("query", help="literal phrase on one line, case insensitive")
    doc.add_argument("--model", help="locate this product identifier separately")
    doc.add_argument("--version", help="locate this version separately")
    doc.add_argument("--sha256", help="require an unchanged document")
    doc.add_argument(
        "--excerpt", action="store_true", help="expose short source text to the caller"
    )
    for kind in ("releases", "tags"):
        remote = commands.add_parser(kind, help=f"read public GitHub {kind} without authentication")
        remote.add_argument("repo", help="public OWNER/REPO sent to GitHub")
        remote.add_argument(
            "--version", required=True, help="match locally within the returned data"
        )
    args = vars(cli.parse_args())
    source = args.pop("source")
    try:
        result = local(**args) if source == "local" else github(kind=source, **args)
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError, RecursionError):
        result = {"status": "unresolved", "error": "source_unavailable_or_invalid"}
    except ValueError as exc:
        result = {"status": "unresolved", "error": str(exc)}
    print(json.dumps({"authority": "none", **result}, indent=2))
    return 0 if result["status"] == "review_required" else 1


if __name__ == "__main__":
    raise SystemExit(main())
