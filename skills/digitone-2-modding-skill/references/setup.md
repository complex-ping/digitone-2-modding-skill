# Setup, building, flashing, recovery

## What you need
| piece | where | for |
|---|---|---|
| **Your own OS `.syx`** (1.11 or 1.12) | Elektron's Digitone II downloads, which list only the current OS (1.12): keep an untouched copy, it is your recovery image | everything; 1.11 sha256 `2af43e65…72e0`, 1.12 `7e5b8a73…eb35` (`dn2paths.OS_BY_SHA`). ColdFire addresses here are 1.11's; `os112.md` has them on 1.12 and says which tools run on which OS |
| **dnfw** | `git clone https://github.com/angellinares/dn2_firmware_explore $DN2_WORKSPACE/repos/dnfw` (AGPL, no firmware inside) | unpack / repack / sign containers, `cbuild` (C → ColdFire), the startup loader, boot-stream walker, `dnfw params`, `dnfw inspect` |
| **m68k GCC + binutils** | Linux / WSL: `apt install gcc-m68k-linux-gnu binutils-m68k-linux-gnu`. macOS: build GCC 13 + binutils 2.42 for `m68k-linux-gnu` from source (`--with-system-zlib`, `MAKEINFO=true`), install into `$DN2_WORKSPACE/m68k/bin` | ColdFire C mods (`-mcpu=5475`); objdump `-m m68k:cfv4e` is the only correct ColdFire V4e disassembler (`cfdis.sh`, `cfx.sh`) |
| **digikit** | `git clone https://github.com/m-dwyer/digikit $DN2_WORKSPACE/repos/digikit`, its README for the DN2 1.11 setup (venv, sections, boot snapshots), then `git apply scripts/digikit-local.patch` (ColdFire BITREV / BYTEREV, which Unicorn lacks) | the ColdFire emulator (real OS, panel, screen, sequencer) |
| **digiemu's patched Unicorn** (recommended) | `github.com/irpina/digiemu`, `tools/install-patched-unicorn.sh` into a copy of digikit's venv named `.venv-fast` | 2-6x faster ColdFire runs and **correct fractional EMAC** (plain Unicorn halves `0.5 x 0.5`: LFO / smoothing math wrong). cfkit also runs every EMAC instruction in Python as a fallback |
| PyPy 3.10+ | `brew install pypy3` / `apt install pypy3` | the SHARC emulator's Python paths, aPLib compression (~10x faster) |
| a C compiler + `cffi` | Xcode CLT / build-essential; `pip install cffi` | the SHARC emulator's C core (`simc`, ~30x the interpreter), fastemu's native stepper |
| `mido` + `python-rtmidi` | `pip install mido python-rtmidi` | `rpc_flash.py`, `transport.py`, `send_syx.py` |
| ADI docs | *SHARC Processor Programming Reference* (ADSP-214xx, rev 2.4: **its opcode tables are the correct ones**), *SHARC+ Core PRM* (its Type 2a/2b figures are wrong; grep the text for rules), the DN2 manual | encodings, hardware rules, panel gestures |

Then `python3 scripts/dn2setup.py` (checks everything, extracts sections, dumps the parameter table, caches the disassembly),
`--boot` (stock DSP boot snapshot, once) and `--template` (real OS frames for `dn2synth`, once). Set `DN2_WORKSPACE` if
you do not want `~/dn2-workspace`. Never commit or share anything from `extracted/`, `snap/`, `data/` or `build/`: it is
Elektron's code.

## Build, check, ship
- ColdFire: `cfmod.Mod(...)` → `.write(OUT.syx)` (examples/double_time/build.py). DSP: `dspblocks` + `sasm` / `fxdsl` →
  section 7, rebuilt with `cfmod.build_image` (examples/track_trim/build.py). Both: `Mod.write(out, sec7=...)`.
- Always: `python -m dnfw.cli.main inspect OUT.syx` must print 21 `[ok]` incl. "HMAC-SHA256 reproduced".
- **Image size: the running OS receives an upgrade into a 2 MiB buffer** (2,097,152 B = 8-byte preamble + container,
  padded to 101-byte packets). Over it the upload stalls and the unit keeps its old OS (the receiver does not check the
  size first). Stock uses ~1.87 MB: your mods share ~220 KB. `cfmod.flash_check` measures it (aPLib is nonlinear: code
  bytes map to packed bytes unpredictably, -72 B of code once moved it 0 packets: measure, never estimate). Keep a reserve
  of your own below the hard limit (a few KB) and treat crossing it as a decision, not a build error. Big DSP tables: store
  them compressible (delta-coded, byte-planar), share duplicates, use narrower samples where the error allows, zero what no
  index reaches.
- **Packer headroom [one-state parse HW-proven: released images use it; 8 states: emulator-checked]:** dnfw's packer parses greedily (1-step lazy;
  a deeper match chain than its default 32, e.g. 192, alone saved ~13 KB). `scripts/optpack.c` (`cc -O2 -o optpack
  optpack.c`; `optpack RAW OUT [CHAIN] [PARSE]`) does a cost-optimal parse in the same format, window and 2,048-byte match
  cap, keeping the 8 cheapest states (distinct last offsets) per position: a rep match is cheap only from a path whose
  last offset fits. On a ~3.3 MB modded MAIN OS the one-state parse was 4.6-5.3 % smaller than dnfw; 8 states saved another
  ~16 KB there and ~8 KB on a modded section 7 (~24 KB of image). Stock 1.12 at chain 192: section 3 1,069,604 -> 1,053,411 B,
  section 7 586,229 -> 582,658 B (one state -> 8). A MAIN OS packs in under a minute. Check every stream with
  `dnfw.codec.aplib.depack` and `dnfw inspect` before building with it.
- **Shipping an optimal parse:** dnfw's packer cannot reproduce optpack's stream, so a patcher that rebuilds the image from
  the user's own OS would get another sha256. `PARSE` writes the chosen path as varints (literal run n: 2n; match of L at
  offset o: 2L + 1, then o): it holds no input bytes, and replaying it over the user's own section writes the identical
  stream in seconds.
- **Packing moves the ColdFire emulator's boot phase:** digikit's flash HLE serves the container and the OS depacks section 7
  from it, so another stream (same unpacked bytes) reaches the main screen at another phase. Fixed-wait UI tests fail after
  a packer change: poll for state (emulators.md "Tests that do not flake").
- **Section 4's in-place loader** (1.12; found and run under Unicorn by naturarum/dn2-cfw, `notes/T1.2`): when the power-on
  panel key read times out, the bootstrap runs section 4 (a factory board test, not an updater). It stages section 3
  with its 8-byte header at 0x40200000 and depacks in place to 0x40000400, so the stream has to stay ahead of the writer:
  margin = 2,096,128 + stored - unpacked. Stock 1.12 keeps +31,181 B. A mod that grows the unpacked MAIN OS by more than
  that, net of stream growth, hangs on this path (a better packer makes it worse). Nothing is written to flash there, and
  a power cycle with the panel answering boots normally. Measure it with `scripts/inplace_margin.c STORED 8 2096136`, on
  `dnfw extract --stored --section 3`. The normal path stages at 0x40400000 and has megabytes to spare. A MAIN OS that
  unpacks ~100 KB larger than stock is negative there whatever the parse (stored would have to be >= unpacked - 2,096,128):
  say so in release notes rather than chase it.
- **Never change a section's unpacked length by in-place edits**: ColdFire code goes to the appended area (dnfw loader),
  DSP code into new boot-stream blocks (`dspblocks`).
- **Section 7 under 1 MiB on a stock ColdFire:** the ColdFire's DSP uploader allocates two buffers and checks two sizes
  (compressed / unpacked) against 1 MiB; past it the DSP never boots. Patching those four 1 MiB constants (two allocations,
  two compares: 1.11 0x400cf54c, 0x400cf576, 0x400cf5ac, 0x400cf5e4; 1.12 0x400cf6b0, 0x400cf6da, 0x400cf710, 0x400cf748) raised the limit to 1.5 and later 1.75 MB on units [HW]. In the ColdFire emulator a
  ~1.44 MB section 7 already broke UI tests (the emulator's copy of the stream overruns): run every ColdFire test after
  section 7 grows. Grow data at run time (zero rings after boot) rather than padding blocks.

## Flashing
- **Elektron Transfer**: drag the `.syx` onto the running unit over USB; the unit asks UPGRADE OS NOW? → YES.
- **`rpc_flash.py IMG.syx`** (Transfer closed): the same MIDI RPC Transfer / Elektroid use (OsUpgradeStart 0x50 with a
  BIG-endian u32 size, Write 0x51 in 2 KB blocks with crc32, End 0x52 = commit). It commits explicitly (with the
  auto-commit flag the first upload after a boot is lost: the upgrade view is not open yet). Confirm on the unit, keep
  the USB quiet ~90 s while it writes flash; `--ping` checks the link, `--cancel` drops a pending upload. Python + mido can
  hang at exit in CoreMIDI: the script ends with `os._exit`; kill stale flashers before the next run.
- `transport.py start|stop` plays / stops the loaded pattern (SETTINGS > MIDI CONFIG > SYNC: TRANSPORT RECEIVE on).
- Don't flash or measure while a heavy local job runs: USB MIDI timing suffers.

## Recovery (always possible: reflash stock)
Hold **[FUNC]** at power-on → **[TRIG 4]** (OS upgrade) → send the stock `.syx` over a **DIN MIDI** cable (USB MIDI does not
work in this mode), ~12-15 min: `send_syx.py STOCK.syx 'YOUR MIDI INTERFACE'` paces it at DIN speed (keep the computer
otherwise idle: a stalled sender bursts and the bootloader has no retransmit). A raw SysEx send over USB to the running OS
is ignored.

## Other public work worth checking first
- **dnfw docs/** (~80 notes: SPI reply, SHARC load, MIDI RPC, usbprobe = a read-only SysEx PEEK mod with a screen grabber,
  sequencer playhead, arp hidden modes, waverider DSP notes) and **`csrc/include/dn2_111.h`** (~150 verified 1.11
  addresses). `git pull` it before re-deriving ColdFire plumbing: LFO4, arp p-locks, FX modulation came from there.
- dnfw's **mod platform** (`dnfw mods`): one loader + one appended area for many mods, with RAM declarations; its CODE
  chunks sit at 0x467c8000..0x467fffff -- if you combine with them, keep your code / RAM elsewhere (cfmod defaults to
  0x46800000).
- Everything else (peer firmwares, tools, OS status, facts to verify, Elektron's policy): `references/community.md`.
