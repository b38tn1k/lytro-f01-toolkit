# Lytro F01 Toolkit · English Linux fork

Refocus first-generation Lytro photos, animate parallax and explore depth maps in a local browser. This fork adds a responsive English editor and an experimental 8 GB F01 USB importer for x86-64 Linux.

**[Linux setup and first photo](linux/README.md)** · [Original project](https://github.com/grmisiti/lytro-f01-toolkit) · [License](LICENSE)

The upstream notes below describe the original macOS camera workflow. This fork uses terminal commands for Linux imports.

---

# lytro-f01-toolkit

Recover and process photos from a **first-generation Lytro (F01)** without the
official software, which does not run on Apple Silicon Macs — its installer
fails loading an Intel-only kernel extension, and kexts don't go through Rosetta.

From raw sensor data to refocus, parallax, depth maps and 3D point clouds, with
a browser interface.

> The full documentation is in Portuguese. This file is a summary so the project
> can be evaluated without reading it. `COMO_USAR.md` holds the measured details.

## What runs where

Two halves with very different requirements:

| | needs | runs on |
|---|---|---|
| **Processing** already-downloaded photos | Python and four libraries | any macOS or Linux |
| **Importing** from the camera | the native `lyli` binary | macOS Apple Silicon only |

`lyli` is built for arm64 and links against Homebrew's OpenCV. Without it
everything still works except talking to the camera — you can process `.RAW`
files from someone else on any machine.

**The binary is not in this repository.** It is a compiled third-party fork and
serves one platform only. Build [martin-pr/lyli](https://github.com/martin-pr/lyli)
and place the executable at the project root with its libraries in `lib/`.

## Install

Three commands, from scratch:

```bash
git clone https://github.com/grmisiti/lytro-f01-toolkit.git
cd lytro-f01-toolkit
./INSTALACAO-lytro-f01-toolkit
```

No `chmod` needed — the executable bit ships with the repository.

`INSTALACAO-lytro-f01-toolkit` creates the virtualenv, installs the four dependencies (numpy,
scipy, Pillow, tifffile) and checks the rest. Safe to re-run; it deletes
nothing, and works from any directory — there are no absolute paths anywhere.

Requires Python 3.9 to 3.12. On macOS: `brew install python@3.11`.

## Photos already on disk

To process `.RAW` files from a backup, from someone else, or from an old
folder, without going through the camera:

```bash
./.venv/bin/python codigo/importar_disco.py ~/path/to/photos --simular
./.venv/bin/python codigo/importar_disco.py ~/path/to/photos --converter
```

`--simular` is a dry run. It searches recursively, copies (never moves, unless
`--mover`), numbers on from whatever `fotos/` already holds, and skips what is
already in.

**Every `.RAW` needs its `.TXT` beside it** — white balance, colour matrix,
gamma, and the zoom/focus that select the calibration all come from it. A lone
`.RAW` is refused, with the reason. The `.128` thumbnail is optional.

`.lfp` files from Lytro Desktop are a different, packed format this script does
not open.

## Factory calibration is per-camera

Before the first light field, with the camera connected:

```
sudo ./codigo/lyli -t ./calib
```

About 1 GB of factory white images describing the microlenses of **that
specific unit**. Calibration from another camera will not do: the microlens
centres differ, and their precision is exactly what makes refocus work.

## Layout

The root holds only what you use; everything else lives in folders.

| root | |
|---|---|
| `INSTALACAO-lytro-f01-toolkit` | prepares the environment, checks dependencies |
| `CONECTAR-lytro-f01-toolkit` | camera bridge + interface |
| `ABRIR-lytro-f01-toolkit` | interface only |

They carry **no extension** on purpose: in Finder a double click opens them in
Terminal, which `.sh` would not.

| folders | |
|---|---|
| `codigo/` | the Python pipeline, the web page, `lyli` and its libraries |
| `docs/` | detailed documentation (Portuguese) |
| `legado/` | scripts from the old path, kept for reference |
| `.venv/` | the environment, created at install time (hidden) |

Data lives at the root in `fotos/` (raw), `jpg/`, `calib/` and `campo/`
(outputs), all created on first use.

## Use

All commands run from inside the project folder:

```bash
./INSTALACAO-lytro-f01-toolkit    # once, at install time (and whenever you want to re-check)
./CONECTAR-lytro-f01-toolkit     # camera bridge + interface + browser
./ABRIR-lytro-f01-toolkit       # interface only, no camera, no password
```

Opens at `localhost:8765`. Import from the camera with previews before
transferring, extract the light field, pick the parallax anchor with the mouse,
and generate animations, depth maps and point clouds.

`CONECTAR-lytro-f01-toolkit` asks for your sudo password once: `lyli` needs root for direct USB
access. Only the bridge runs privileged — the web server does not.

Without a camera at hand, `ABRIR-lytro-f01-toolkit` is enough: it asks for no password and
processes any `.RAW` files already in `fotos/`.

Every step also works from the command line, for batch or scripted use — see
`COMO_USAR.md`.

## Approach

Two things shaped this project, both documented with measurements:

**Microlens centres are detected from the white image**, with sub-pixel
refinement, rather than modelled. On this camera that takes the aperture
profile contrast from 1.83 to 2.67 and moves its peak from offset (+2,+2) to a
centred (0,0).

**Validate by disparity, never by sharpness.** Laplacian variance misled this
project three separate times — it rises with noise and contrast, not only with
detail. Every claim in the docs is backed by a disparity measurement or a
held-out comparison.

## Credits

Built on the work of **Christopher Hahne** ([hahne.website](https://hahne.website/))
and **PlenoptiCam** ([github.com/hahnec/plenopticam](https://github.com/hahnec/plenopticam)).

PlenoptiCam was the starting point: it is how this project learned the Lytro raw
format, the microlens structure, and what extracting a light field means. The
first animations out of this camera came from it.

The current pipeline was eventually rewritten for one specific reason, not out
of merit: on the first-generation Lytro, PlenoptiCam's computed microlens
centres are off by 3.76 px on average within a 10 px microlens, so sampling
lands inside the neighbouring lens and the angular information is lost at the
very first step. `PATCHES.md` records the fixes applied before reaching that
conclusion.

None of which reduces the debt: without PlenoptiCam this project would not have
started, and rewriting was only possible because there was something to compare
against.

The `lyli` USB extractor is a fork of
[martin-pr/lyli](https://github.com/martin-pr/lyli), which is what makes talking
to the camera possible at all.

## License

GPL v3.0 — see `LICENSE`.
