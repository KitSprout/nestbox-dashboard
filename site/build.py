#!/usr/bin/env python3
"""Build the page that introduces the dashboard, in English and Traditional Chinese.

    uv run site/build.py --output <new or empty directory>

writes index.html, zh-TW/index.html and assets/. The words of each language are in content.json and content.zh-TW.json
under the same keys, and page.html.tmpl holds a {key} token for each. What the extension declares is read where it is
declared: its version and its commands' options from nestbox-extension.json, a command's form and examples from
docs/commands.md. A command, an option or an example without words in a language stops the build.
Only the Python standard library is used."""

import argparse
import html
import json
import re
import shutil
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parent
REPOSITORY = "https://github.com/KitSprout/nestbox-dashboard"
LANGUAGES = (
    # (locale file, output folder, html lang, path to the site's root)
    ("content.json", "", "en", ""),
    ("content.zh-TW.json", "zh-TW", "zh-Hant", "../"),
)
COPY_ICON = ('<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" '
             'aria-hidden="true"><rect x="5.5" y="5.5" width="8" height="8" rx="1.5"/>'
             '<path d="M10.5 3.5v-1a1 1 0 0 0-1-1h-6a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h1"/></svg>')
TOKEN = re.compile(r"\{([A-Za-z0-9_.-]+)\}")
COMMAND = re.compile(r"^### `(nestbox dashboard (\S+)[^`]*)`$", re.M)
EXAMPLE = re.compile(r"(?:\A|\n\n)# [^\n]+\n\$ (nestbox [^\n]+)\n?((?:(?!\n\n# ).)*)", re.S)


def documented():
    """Each command's form and its examples, (line, output) each, as docs/commands.md has them."""
    text = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    found = list(COMMAND.finditer(text))
    out = {}
    for n, match in enumerate(found):
        part = text[match.end():found[n + 1].start() if n + 1 < len(found) else len(text)]
        block = re.search(r"```console\n(.*?)\n```", part, re.S)
        out[match[2]] = {"form": match[1], "examples": [(line, shown.strip("\n")) for line, shown in EXAMPLE.findall(block[1])]}
    return out


def command_line(text, words):
    """A command line with its copy button."""
    return (f'<div class="cmd"><span>{html.escape(text)}</span>'
            f'<button type="button" hidden aria-label="{html.escape(words["aria.copy"])}">{COPY_ICON}</button></div>')


def commands(manifest, words):
    """The index's links and the entries of the commands."""
    forms, index, out = documented(), [], []
    for c in manifest["commands"]:
        name, told, form = c["name"], words["commands"][c["name"]], forms[c["name"]]
        anchor = "dashboard-" + name.replace(" ", "-")
        index.append(f'<li><a href="#{anchor}">{html.escape(name)}</a></li>')
        out += [f'<article class="entry" id="{anchor}">',
                f'<h3><a href="#{anchor}">nestbox dashboard {html.escape(name)}</a><span class="kind">{c["kind"]}</span></h3>',
                f'<p class="syn">{html.escape(form["form"])}</p>',
                f'<p class="does">{html.escape(told["does"])}</p>', f'<p class="more-on">{html.escape(told["more"])}</p>']
        flags = c.get("flags", [])
        if flags:
            rows = "".join(f'<dt>--{f["name"]}{"" if f.get("type") == "switch" else " &lt;" + f["name"] + "&gt;"}</dt>'
                           f'<dd>{html.escape(told["options"][f["name"]])}</dd>' for f in flags)
            out.append(f'<h4>{html.escape(words["commands.options"])}</h4><dl class="opts">{rows}</dl>')
        if len(told["examples"]) != len(form["examples"]):
            raise ValueError(f"{name}: the examples of docs/commands.md and the words for them differ in number")
        out.append(f'<h4>{html.escape(words["commands.examples"])}</h4>')
        for doc, (line, shown) in zip(told["examples"], form["examples"]):
            out.append(f'<div class="ex"><p>{html.escape(doc)}</p>{command_line(line, words)}'
                       f'<pre class="out" tabindex="0">{html.escape(shown)}</pre></div>')
        out.append("</article>")
    return "".join(index), "\n".join(out)


def page(template, words, manifest, lang, root, other):
    fixed = {"_lang": lang, "_root": root, "_other": root + (other[1] + "/" if other[1] else ""), "_other_lang": other[2],
             "_repository": REPOSITORY, "_version": html.escape(manifest["version"])}
    fixed["_add"] = command_line("nestbox extensions add dashboard", words) + command_line("nestbox dashboard open", words)
    fixed["_tabs"] = "".join(f"<dt>{html.escape(name)}</dt><dd>{html.escape(text)}</dd>" for name, text in words["tabs"])
    fixed["_sources"] = "".join(f"<li><b>{html.escape(name)}</b>, {html.escape(text)}</li>" if lang == "en" else
                                f"<li><b>{html.escape(name)}</b>：{html.escape(text)}</li>" for name, text in words["sources"])
    fixed["_index"], fixed["_commands"] = commands(manifest, words)

    def fill(match):
        key = match[1]
        if key in fixed:
            return fixed[key]
        if not isinstance(words.get(key), str):
            raise ValueError(f"no words for the token {{{key}}}")
        return html.escape(words[key])
    return TOKEN.sub(fill, template)


def build(out):
    manifest = json.loads((ROOT / "nestbox-extension.json").read_text(encoding="utf-8"))
    template = (SOURCE / "page.html.tmpl").read_text(encoding="utf-8")
    texts = [json.loads((SOURCE / name).read_text(encoding="utf-8")) for name, *_ in LANGUAGES]
    if set(texts[0]) != set(texts[1]):
        raise ValueError(f"the languages differ in keys: {', '.join(sorted(set(texts[0]) ^ set(texts[1])))}")
    pages = [(folder, page(template, words, manifest, lang, root, LANGUAGES[1] if folder == "" else LANGUAGES[0]))
             for (_, folder, lang, root), words in zip(LANGUAGES, texts)]
    out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SOURCE / "assets", out / "assets")
    shutil.copytree(ROOT / "src" / "dashboard" / "page" / "fonts", out / "assets" / "fonts")
    shutil.copyfile(ROOT / "docs" / "page.png", out / "assets" / "page.png")
    for name in ("favicon.ico", "nestbox-mark.svg", "apple-touch-icon.png"):
        shutil.copyfile(ROOT / "src" / "dashboard" / "page" / name, out / "assets" / name)
    for folder, text in pages:
        (out / folder).mkdir(parents=True, exist_ok=True)
        (out / folder / "index.html").write_text(text, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", required=True, type=Path, help="new or empty output directory")
    out = parser.parse_args().output
    try:
        if out.exists() and (not out.is_dir() or any(out.iterdir())):
            raise ValueError("output must be a new or empty directory")
        build(out)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"build: {error!r}\n")
    print(out.resolve() / "index.html")


if __name__ == "__main__":
    main()
