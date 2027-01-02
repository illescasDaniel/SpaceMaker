# Python and Dafny server, side by side

```sh
uv run --frozen python dafny/bench/run.py [--server python|dafny|both] [--only NAME] [--json FILE] [--quick] [--big MIB]
```

Linux only (`/proc`). It starts each server in a private HOME, as `dafny/contract/servers.py` does (`SPACEMAKER_DAFNY`
points at another executable), makes its input files once in a temporary folder and removes everything. It prints a
Markdown table with Python, Dafny and how many times better or worse Dafny is.

A full run takes about 4 to 6 minutes, most of it waiting for the Python server, and needs 4 GiB of free disk; `--quick`
takes 1 to 2. The big file is 512 MiB (128 with
`--quick`); `--big 1024` measures 1 GiB.

## What is measured

| `--only` | Measured |
|---|---|
| `start` | launch until `GET /api/settings` answers; memory then |
| `settings` | `GET /api/settings` with no, 100 and 1000 transfer items and with a library of 5000 files: p50 and p95 with one client, requests/s with 8 connections |
| `wifi` | photos of 50 KB, one per request over 4 connections, and all in one request as the phone page sends them; one big file |
| `transfer-upload` | from a phone: one big file; 300 files of 100 KB in one request |
| `add` | paths added on the PC: 300 files at once; one big file |
| `zip` | a folder of 2000 files of 20 KB, and one with one big file, until the zip is ready |
| `download` | one big file; 8 at once of an eighth of it; 1 MB from its middle; Download all of 200 files of 1 MB |
| `save` | a big item saved to the PC folder |
| `ws` | what one `/ws` page gets while 200 files are uploaded |
| `unlock` | `POST /api/unlock` with the passcode |

Every run of the whole also has memory (RSS and peak, `VmHWM`) after it, and the peak during each large operation.

## How

- Each figure is the median of a few runs after a warm-up that does not count. The servers take turns, and who goes
  first alternates. `~` marks a figure whose runs differ by more than 30%; `--json` has every sample.
- Auto-save is off, so that an upload is not measured together with the copy that follows it.
- Times end when the client has the whole answer. Nothing is flushed with `fsync`; `sync` runs between measurements.
- The client (`wire.py`) uses raw sockets, `sendfile` and one fixed receive buffer. Each run prints what it reaches
  against a server that does nothing: a figure close to that one says more about the client than about the server.
- The load average is printed. Figures taken on a busy machine are not worth comparing.
