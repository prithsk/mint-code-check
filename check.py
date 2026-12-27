#!/usr/bin/env python3
"""Find translated docs pages whose code no longer matches the English page.

A translator may change comments, labels and sentences inside a code block.
Commands, keys, values, URLs and identifiers have to stay the same.
"""
import argparse
import difflib
import os
import re
import subprocess
import sys

C_LIKE = {"js", "jsx", "ts", "tsx", "javascript", "typescript", "json", "jsonc", "java", "go",
          "rust", "php", "swift", "kotlin", "csharp", "c", "cpp"}
HASH_LIKE = {"bash", "sh", "shell", "zsh", "python", "py", "yaml", "yml", "ruby", "rb", "toml",
             "powershell"}
LOCALES = {"ar", "ca", "cs", "cn", "de", "es", "fr", "he", "hi", "id", "it", "ja", "jp", "ko", "nl",
           "pl", "pt", "pt-BR", "ro", "ru", "sv", "tr", "uk", "vi", "zh", "zh-Hans", "zh-Hant"}
LABEL_KEYS = {"title", "sidebartitle", "description", "name", "group", "tab", "label", "anchor",
              "text", "placeholder", "heading", "message", "summary", "subtitle", "content", "alt",
              "caption", "header", "footer", "dropdown", "menu", "product", "question", "answer",
              "note", "prompt", "tooltip", "cta", "button", "hint", "error", "detail", "category",
              "item", "tag", "keywords"}
COMMANDS = ("npm ", "npx ", "pnpm ", "yarn ", "mint ", "git ", "curl ", "cd ", "pip ", "docker ",
            "brew ", "node ", "python ")

FENCE = re.compile(r"^([ \t]*)(`{3,}|~{3,})([^\n]*)\n(.*?)^[ \t]*\2[`~]*[ \t]*$", re.M | re.S)
STRINGS = r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`'
C_TOKEN = re.compile(rf"(?P<string>{STRINGS})|(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)")
HASH_TOKEN = re.compile(rf"(?P<string>{STRINGS})|(?P<comment>(?<![^\s])#[^\n]*)")
PLACEHOLDER = re.compile(
    r"<[^<>\n=/\"']*[-_ ][^<>\n=/\"']*>"
    r"|\b(?:YOUR|TU|SU|VOTRE|TON|your|tu|su|votre|ton)[_-][\w-]+"
    r"|(?<=[\"'=/])(?:你的|您的)[\w-]+"
)
IS_KEY = ":key"
JAVASCRIPT = {"js", "jsx", "ts", "tsx", "javascript", "typescript"}
JSX_TEXT = re.compile(r">([^<>{}=;()\"\n]*[^\s<>{}=;()\"\n][^<>{}=;()\"\n]*)<(?=[/A-Za-z])")
KEY_BEFORE = re.compile(r"[\"']?([A-Za-z_-]+)[\"']?\s*[:=]\s*$")
YAML_LABEL = re.compile(r"^(\s*-?\s*)([A-Za-z_-]+)(:\s+)([^\"'\[{|>&*].*)$")


def blocks(text):
    """Return (language, first body line number, body) for each fenced block."""
    found = []
    for m in FENCE.finditer(text):
        indent = len(m.group(1))
        body = "\n".join(line[indent:] for line in m.group(4).rstrip("\n").split("\n"))
        words = m.group(3).split()
        language = words[0].lower() if words else ""
        found.append((language, text.count("\n", 0, m.start(4)) + 1, body))
    return found


def skeleton(language, body, locale):
    """Turn a block into lines of (code without strings, strings, line offset)."""
    token = C_TOKEN if language in C_LIKE else HASH_TOKEN
    body = body.replace("\x00", "")
    body = re.sub(rf"(?<=[\"'(\s=]){re.escape('/' + locale)}(?=/)", "", body)
    body = PLACEHOLDER.sub("<>", body)
    if language in JAVASCRIPT:
        body = JSX_TEXT.sub(lambda m: f'>text="{m.group(1)}"<', body)
    strings = []

    def swap(m):
        if m.group("comment") is not None:
            return "\n" * m.group("comment").count("\n")
        strings.append(m.group("string"))
        return "\x00" + "\n" * m.group("string").count("\n")

    lines = []
    used = 0
    for offset, line in enumerate(token.sub(swap, body).split("\n")):
        count = line.count("\x00")
        own = [(s.strip("\"'`"), None) for s in strings[used:used + count]]
        used += count
        pieces = line.split("\x00")
        for i in range(count):
            key = KEY_BEFORE.search(pieces[i])
            name = key.group(1).lower() if key else None
            if not key and i and pieces[i].strip() == ":":
                name = own[i - 1][0].lower()
            if pieces[i + 1].lstrip().startswith(":") and "?" not in pieces[i]:
                name = IS_KEY
            if re.match(r"\s*[\"']?keywords\b", line):
                name = "keywords"
            own[i] = (own[i][0], name)
        if language in ("yaml", "yml"):
            label = YAML_LABEL.match(line)
            if label and label.group(2).lower() in LABEL_KEYS:
                line = "".join(label.group(1, 2, 3)) + "\x00"
                own = [(label.group(4).strip(), label.group(2).lower())]
        code = " ".join(line.split())
        if code:
            lines.append((code, own, offset))
    return lines


def looks_like_code(value):
    if value.startswith(COMMANDS):
        return True
    if " " in value.strip() or not value.isascii():
        return False
    return bool(re.search(r"://|^\.{0,2}/|[\w-]+[./_:@-][\w-]|[a-z][A-Z]|^--?\w|^[A-Z0-9]+_[A-Z0-9_]+$", value))


def may_translate(english, translated, key):
    """True when a change inside a string is ordinary translation work."""
    if english == translated or english in ("required", "optional"):
        return True
    if key == IS_KEY or looks_like_code(english) or key in ("command", "cmd", "run", "script"):
        return False
    if key in LABEL_KEYS:
        return True
    if " " in english.strip():
        return True
    return bool(re.fullmatch(r"[A-Z][a-z]+[.!?:]?", english))


def compare_block(language, english, translated, locale):
    """Return (line offset in the translation, message) for each problem."""
    a = skeleton(language, english, locale)
    b = skeleton(language, translated, locale)
    problems = []
    matcher = difflib.SequenceMatcher(a=[x[0] for x in a], b=[x[0] for x in b], autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for (code, ea, _), (_, tr, offset) in zip(a[i1:i2], b[j1:j2]):
                for (x, key), (y, _k) in zip(ea, tr):
                    if not may_translate(x, y, key):
                        problems.append((offset, f"value changed from `{x}` to `{y}`"))
        else:
            offset = b[j1][2] if j1 < len(b) else (b[-1][2] if b else 0)
            was = a[i1][0].replace("\x00", '"…"') if i1 < i2 else ""
            now = b[j1][0].replace("\x00", '"…"') if j1 < j2 else ""
            kind = {"delete": f"line is missing `{was}`",
                    "insert": f"extra line `{now}`",
                    "replace": f"code changed from `{was}` to `{now}`"}[tag]
            problems.append((offset, kind))
    return problems


def likeness(english, translated, locale):
    """How likely it is that two blocks are the same example. Zero means they are not."""
    code = C_LIKE | HASH_LIKE
    if english[0] not in code and translated[0] not in code:
        return 0.5
    if english[0] != translated[0]:
        return 0.0
    a, b = ("\n".join(x[0] for x in skeleton(english[0], block[2], locale)) for block in (english, translated))
    ratio = difflib.SequenceMatcher(a=a, b=b, autojunk=False).ratio()
    return ratio if ratio >= 0.3 else 0.0


def align(a, b, locale):
    """Pair up blocks in page order so that one added block does not shift the rest."""
    score = [[likeness(x, y, locale) for y in b] for x in a]
    best = [[0.0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            pair = best[i + 1][j + 1] + score[i][j] if score[i][j] else 0.0
            best[i][j] = max(best[i + 1][j], best[i][j + 1], pair)
    i = j = 0
    while i < len(a) or j < len(b):
        if i < len(a) and j < len(b) and score[i][j] and best[i][j] == best[i + 1][j + 1] + score[i][j]:
            yield a[i], b[j]
            i, j = i + 1, j + 1
        elif i < len(a) and (j == len(b) or best[i][j] == best[i + 1][j]):
            yield a[i], None
            i += 1
        else:
            yield None, b[j]
            j += 1


def compare(english, translated, locale):
    """Compare two pages. Return a list of (line, message) findings."""
    findings = []
    line = 1
    for source, other in align(blocks(english), blocks(translated), locale):
        if other is None:
            findings.append((line, f"a `{source[0] or 'plain'}` block from the English page is missing"))
            continue
        line = other[1]
        if source is None:
            findings.append((line, f"a `{other[0] or 'plain'}` block is not on the English page"))
        elif source[0] in C_LIKE | HASH_LIKE:
            findings += [(line + offset, msg) for offset, msg in
                         compare_block(source[0], source[2], other[2], locale)]
    return findings


def git(root, *args):
    return subprocess.run(["git", "-C", root, "-c", "core.quotepath=off", *args], check=True,
                          capture_output=True, encoding="utf-8", errors="replace").stdout


def last_commits(root):
    """Map each path to the newest commit that touched it."""
    newest, commit = {}, None
    for line in git(root, "log", "--relative", "--name-only", "--format=%x01%H").split("\n"):
        if line.startswith("\x01"):
            commit = line[1:]
        elif line:
            newest.setdefault(line, commit)
    return newest


def pairs(root, locales):
    for locale in locales:
        for folder, _, names in os.walk(os.path.join(root, locale)):
            for name in sorted(names):
                if not name.endswith((".md", ".mdx")):
                    continue
                translated = os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/")
                english = translated[len(locale) + 1:]
                if os.path.isfile(os.path.join(root, english)):
                    yield locale, english, translated


def read(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("docs", nargs="?", default=".", help="folder that holds the English pages")
    parser.add_argument("--locales", help="comma separated, such as es,fr,zh")
    parser.add_argument("--base", help="only check translated pages changed since this git ref")
    parser.add_argument("--as-translated", action="store_true",
                        help="compare with the English page as it was when the translation last changed")
    args = parser.parse_args(argv)
    root = args.docs
    if args.locales:
        locales = [x.strip() for x in args.locales.split(",") if x.strip()]
    else:
        locales = sorted(x for x in os.listdir(root)
                         if x in LOCALES and os.path.isdir(os.path.join(root, x)))
    changed = None
    if args.base:
        changed = set(git(root, "diff", "--relative", "--name-only", "--diff-filter=AMR",
                          f"{args.base}...HEAD").split("\n"))
    history = last_commits(root) if args.as_translated else {}
    in_actions = os.environ.get("GITHUB_ACTIONS") == "true"
    checked = bad_pages = total = 0
    for locale, english, translated in pairs(root, locales):
        if changed is not None and translated not in changed:
            continue
        source = None
        if args.as_translated and translated in history:
            try:
                source = git(root, "show", f"{history[translated]}:./{english}")
            except subprocess.CalledProcessError:
                continue
        if source is None:
            source = read(os.path.join(root, english))
        checked += 1
        findings = compare(source, read(os.path.join(root, translated)), locale)
        bad_pages += bool(findings)
        total += len(findings)
        for line, message in findings:
            message = message.replace('text="…"', "…")
            if in_actions:
                print(f"::error file={os.path.normpath(os.path.join(root, translated))},line={line}::{message.replace('%', '%25')}")
            else:
                print(f"{translated}:{line}: {message}")
    print(f"checked {checked} translated pages, found {total} problems on {bad_pages} pages")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
