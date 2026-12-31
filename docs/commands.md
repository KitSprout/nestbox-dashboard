# dashboard

A page in your browser with what Nestbox knows about this computer: usage and a forecast of the weekly limit, when each folder was online, what each session used, messages, records, folders, settings and extensions.

## In the background

Nestbox runs the page in the background, for this computer only, on port 8420 or the next free one. It is on when the extension is added, unless you choose no.

| Command | Does |
| --- | --- |
| `nestbox extensions stop dashboard` | ends it; it stays off, also after a restart of the computer |
| `nestbox extensions start dashboard` | starts it; it comes back after a restart of the computer |
| `nestbox extensions` | shows in the column SERVICE whether it runs |

## Commands

### `nestbox dashboard open [--port <port>] [--lan]`

Show the page until Ctrl+C, or until its terminal is closed. While the page runs in the background, it opens that one and ends; with `--port` or `--lan` it shows one of its own.

It prints the page's address and opens it in your browser; over SSH, and where there is no browser, it only prints it. The page reads and changes nothing. It is read again when you come back to it after five minutes, or reload it.

What each session used is an estimate made from Claude Code's transcripts. The totals of each day are kept in the extension's data folder when the page is opened, and every six hours in the background, because Claude Code deletes transcripts after 30 days by default; days are missing when neither happens for longer than that.

Kind: change.

| Option | Does |
| --- | --- |
| `--port <port>` | uses this port, and fails when it is taken; without it the page has port 8420, or the next free one |
| `--lan` | lets the home network open the page too; there is no password, so everyone in it sees what the page shows, the answers of your extensions' queries included. Under WSL the address is WSL's own, which other computers reach only with mirrored networking |

```console
# Show the page.
$ nestbox dashboard open
The page is at http://localhost:8420
Ctrl+C ends it.

# Show it on another port.
$ nestbox dashboard open --port 8500
The page is at http://localhost:8500
Ctrl+C ends it.

# Let the phone open it too.
$ nestbox dashboard open --lan
The page is at http://localhost:8420
From the home network: http://192.168.1.20:8420
Ctrl+C ends it.
```
