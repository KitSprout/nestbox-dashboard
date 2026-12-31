# Nestbox dashboard

**English** | [繁體中文](README.zh-TW.md)

A page in your browser with what [Nestbox](https://github.com/KitSprout/nestbox) knows about one computer. It is an extension of Nestbox: it adds the command `nestbox dashboard open`, and it only reads.

![The overview of a made-up computer: how long the weekly limit lasts, and the sessions that used most](docs/page.png)

## Use

```console
$ nestbox extensions add dashboard
$ nestbox dashboard open
```

The page opens in your browser. Nestbox runs it in the background, and it is there again after a restart of the computer; `nestbox extensions stop dashboard` ends it and `nestbox extensions start dashboard` starts it. While it is stopped, `nestbox dashboard open` shows the page until Ctrl+C. `nestbox dashboard open --lan` shows a page of its own, until Ctrl+C, that the home network can open too; there is no password. [docs/commands.md](docs/commands.md) has the rest.

It needs Nestbox 0.5.0 or later, on Linux or macOS, and no packages. Nestbox prepares it with [uv](https://docs.astral.sh/uv/) when the computer has it, and uv brings the Python; without uv it runs with the computer's Python 3.9 or later.

## What it shows

| Tab | Shows |
| --- | --- |
| Overview | what needs you, whether the weekly limit lasts until its reset, which sessions used most and how much of it was reading their context again, offline times, versions |
| Timeline | usage and each folder's state on one time axis, for 1 to 90 days |
| Sessions | what share of the usage each session had; `/clear` starts a new part of the same session, and its row opens to them |
| Inbox | the messages between sessions, with what became of them |
| Records | logs, events and changes in one list |
| Folders, Settings | the listed folders with the Claude Code settings in effect, and Nestbox's own settings |
| Extensions | the extensions with their commands, and the answers of the queries that need nothing typed |

## Where the data comes from

- **Nestbox's queries** (`nestbox <command> --json`), asked each time the page is read. Their forms are [documented](https://github.com/KitSprout/nestbox/blob/main/docs/json.md). Where an answer has a schema the page does not know, it says so.
- **Extensions' queries**, asked when the Extensions tab is opened: only those that need nothing typed. The page runs no actions and passes on nothing typed in the browser.
- **Claude Code's transcripts** (`~/.claude/projects`, or in `CLAUDE_CONFIG_DIR`), for what each session used. Their form is not documented. The shares are an estimate: tokens weighted by the API's prices, the table in `src/dashboard/transcripts.py`.
- **`daily-totals.json`** in the extension's data folder, the program's own file: what each session used on each day and what it is called (its title, or the first words of its first message), for up to 400 days. Also the account each session was begun under, as a hash.

Only the sessions of the account in use are counted, as Nestbox lists only those, and the ones that do not say whose they are; the page says how many it leaves out. They are back once their account is in use again.

The forecast takes the pace of at most the last three days. For the time before Nestbox recorded the folders' states, the computer counts as asleep where no usage reading was made for 25 minutes although they are recorded.

## Development

```console
$ uv run python -m unittest discover tests
$ uv run site/build.py --output /tmp/dashboard-site
$ nestbox extensions check .
```

- `src/main.py` is the program and runs without Nestbox's help too: `src/main.py open`. `src/main.py background` is what Nestbox runs in the background. `src/dashboard/` holds the server, what it reads, and the page. `nestbox.py` has the queries, with the fields each one names.
- `tests/fake.py` is a made-up computer with three folders and 60 days of records. It keeps to the forms in `tests/forms.json`, which `tests/forms.py` makes from a checkout of Nestbox, together with the samples in `tests/answers/`. `tests/picture.py` shows the page with it and takes the picture above.
- `site/` is the page that introduces the dashboard, in English and Chinese; `site/build.py` builds it, and GitHub Pages serves it once the repository is public.
- `pyproject.toml` and `uv.lock` carry the manifest's version: after changing it, run `uv lock`.
- `nestbox extensions add .` adds this folder in place, so a change takes effect the next time the page is opened, and in the background once it is stopped and started.

## License

[MIT](LICENSE). The typefaces in `src/dashboard/page/fonts` are under the SIL Open Font License; its texts are beside them.
