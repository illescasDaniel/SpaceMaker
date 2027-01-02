# SpaceMaker in Dafny: photo backup and transfers

An experiment. It ports two parts of SpaceMaker to [Dafny](https://dafny.org) with
[dafny-plus](https://github.com/illescasDaniel/dafny-plus): **photo backup** (Wi-Fi and USB) and **transfers** (the shared
list with its phone page, and USB file transfer). The rule: correctness, legibility and performance.

The result is one native executable that answers the **same HTTP contract** as the Python server and serves the **same,
unchanged web UI** from `src/spacemaker/adapters/inbound/web/static`. So one contract suite and one benchmark run against both.

## Scope

| In | Out, and what the server says instead |
|---|---|
| Wi-Fi photo upload, pause, resume, stop, size-match skip | Conversion: `compress_media` is off and its control disabled, so Easy mode promotes originals as they are |
| USB photo extract and USB file transfer over ADB, Copy and Move | Gallery: 404 |
| Transfers: files in place, folders as zips, phone uploads, messages, auto-save, Download all | Browsing a device and its previews: 404. Folders and extras still work |
| LAN policy, network passcode, QR codes, settings, `/ws` | iPhone (AFC): 501 |
| | Installing tools, the desktop window: the Python shell keeps them |

## Layers

Hexagonal, as in the Python code. Imports only go down.

| Folder | Holds | Effects |
|---|---|---|
| `src/domain` | rules and state as datatypes and functions, with proofs | none |
| `src/application` | the whole state (`App`), each event as a pure step `App -> (App, commands)`, and the workers that do the commands | through adapters |
| `src/adapters` | disk, ADB, preferences, passcode file, HTTP, snapshot JSON | yes |
| `src/Main.dfy` | puts it together | |

**One state, one cell.** All state that requests share is one immutable `App` in one `Plus.Shared.Cell`. A request or a worker
changes it with a pure step, and the step returns what is to be done (`StartZip`, `StartSave`, `Publish`, ...). There are no
locks to take in the right order, and a rule proved for the steps holds for the server.

**Long work** (a zip, a save, a USB job) runs in a thread of its own. It asks the state whether to go on, between files and
between pieces of 1 MiB, and it reports what happened with another step.

## What is proved

1. **Names:** the names in a transfers session are never equal, whatever arrives at the same time.
2. **Originals:** everything that the server deletes is inside its staging folder, or a partial copy that it made itself. A file
   shared from the PC (`owned == false`) is never in a command that deletes.
3. **Move:** a file on the phone is deleted only when its size is known, above 0, and equal to that of the local copy.
4. **Limits:** at most one zip and two saves run at a time; a job that stopped starts no new file.
5. **Paths:** a path that comes from a phone stays under the folder that it is joined to.
6. **LAN:** a request that is not from this machine reaches only what is on the list, and nothing but the unlock page without
   the login while a passcode is set.

Not proved: the externs, what the disk does, and that the web UI fits the JSON. The contract suite checks that last part.

## Checks

- `tests/*.dfy`: unit tests of pure functions.
- `contract/`: pytest over HTTP, for either server. `SPACEMAKER_SERVER=python|dafny`. A fake ADB server stands in for the phone.
- `bench/`: the same measurements for either server.

## Conventions

Tabs. ASCII case folding for folder names and extensions (the names that matter are ASCII). `seq` in compiled loops is indexed,
never sliced. Each `.dfy` file starts with what it is for. Friction with dafny-plus goes to `memory/friction/`.
