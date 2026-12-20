# Other DN2 / Gen-2 firmware work: peers, tools, OS status, facts to check, risks

Survey of 2026-12-20 (web + GitHub API; an earlier one 2026-11-16). Marks: **[V]** read at the source, **[R]** the project's
own claim, **[H]** second-hand (a search snippet, or a hub quoting someone). Treat [R] / [H] as leads: check them in the
emulator or on a unit before relying on them. Read repos with `gh api repos/OWNER/REPO/contents/PATH`; cloning third-party
code is a download: know where it came from.

## Status of Elektron's OS [V 2026-12-20]
- No Digitone II OS after **1.12 (2026-10-01)**; the release notes end there, the English manual was re-issued for 1.12.
  The siblings got their current OS the same day (Digitakt II 1.17, Syntakt 1.42, Analog Rytm MKII 1.74, A4 MKII 1.56).
- Elektron lists only the current OS for download: keep your own zip of every OS you build on.
- A new OS moves every ColdFire address: every project pins one OS by sha256. Section 7 (the DSP) has been
  byte-identical between releases so far. Porting: `os112.md`.

## Worth using now
| what | why |
|---|---|
| **Aggregat** (github 70b185/Aggregat) [V] | community hub and agent knowledge base with an MCP server (`preflight("DN2","1.12")`, `search_facts`, `check_address`); `hardware/INCIDENTS.md`, `RAM-TENANCY.md`, `ADDRESS-MAP.md`, `devices/digitone-2-internals.md`. Check a memory region against RAM-TENANCY before claiming it. |
| **mischa85/elektron-firmware-tool** (C, MIT) [V] | an independent oracle for the ELE3 container (HMAC-SHA256 trailer, SHA-256, CRC-32, aPLib levels, `-r` byte-exact repack, `-c` replace) for ELE3 / ELE2 / ELEK / AD / pre-ELE; the optimal-parse idea behind `scripts/optpack.c`. Cross-check a release's seal and checksums with it. |
| **naturarum/dn2-cfw "Digiwerk"** (DN2 1.12, GPL-2.0) [V/R] | the most detailed public DN2 notes: both main-OS loaders run under Unicorn (`notes/T1.2`; the upgrade validator has no build floor), free memory and reset ranges (`T1.3`), Overbridge (`OB01`), SHARC code size and compiler fixes (`DT01` / `DC01`), a 12-check pre-flash gate (`tools/brickcheck`), `sharcvm`. Reports L2 code in dead-FX spots stopping the DSP on a unit. |
| **De-Pattern/dn2mk2-firmware** (DN2 1.11, AGPL) [V/R] | `ship_gate.py` ("cleared to flash": boot / updater / meta byte-identical, stock machines bit-identical in a SHARC simulator, new voices bit-exact to reference models); ships `ghidra/` and `symbols/` for 1.11. "Stock machines bit-identical" is a gate worth having. |

## Tools worth evaluating
| tool | status | possible use |
|---|---|---|
| **open-sharc-sim** + **open-sharc-toolchain** (labeth; Rust) | active [V] | SHARC+ (`-mcpu=adsp-2156x`) C / **Faust** -> boot stream, `sharc-wcet`, a cycle-approximate simulator. The emulators here count instructions; a cycle model could replace some load measuring on the unit (emulators underestimate unit load ~1.3-3x [H]). |
| **selache** (js216; GPL-3.0) | active [V] | SHARC+ assembler / C99 compiler / linker / LDR / simulator. Its commits reject VISA words the silicon refuses and fix SIMD / `JUMP (CI)` timing: the "emulator fine, unit hangs" class. Compare its refused words with `hwrules.py`. |
| **ElekLabs/digikit** (formerly m-dwyer/digikit) | very active [V] | now emulates the ColdFire **and** the SHARC, USB audio, remote debug (keys, event log, memory peek), DSP conformance tests; a module runtime that loads machines and effects from the +Drive (no reflash per module; a way round the 2 MiB limit). `docs/FINDINGS.md`, `SHARC-ADDRESS-MAP.md`, `MIDI-SYSEX-RPC.md`, `findings/14-plus-drive-format.md`. |
| **xerydian/elektron-emu** (VST3, GPL) | [V] | the real DN2 OS in a plug-in, the SHARC translated to native code at first start (real time). Its 14 Unicorn 2.1.4 m68k patches fix EMAC MAC-with-load decoding and saturation, enable ISA_C on cfv4e and keep the TLB fast path with few hooked pages. Unknown whether it accepts a patched image. |
| **Iced-Cream/elkflash** | [V] | CLI flasher over USB MIDI RPC (DT1 / DN1 / DT2 / DN2 / Syntakt). Compare its RPC sequence with `rpc_flash.py` (the auto-commit pitfall, setup.md "Flashing"). |
| SYXGRID | [V] | a public DN2 SysEx sound / pattern map. |
| FirestormAudio/coldfire-rs | [H] | a Rust toolchain / HAL for ColdFire V4e aimed at DT2 / DN2: an alternative to m68k GCC. |
| Weichwolf/sharc (LLVM JIT) | [V] | ADSP-214xx only, not SHARC+. No public SHARC+ Ghidra SLEIGH module found. |

## Peer firmwares and coexistence
- DN2 1.12 mods: Overtone (made with this skill), Digiwerk (naturarum), DigiRust (nzimas), DigiGlide (michaeltietjen),
  Multitone (w0ts), digi_macro (toonst), terrain-dn2, elekloader mods, FRACTURE-OS (preview). Runtimes: digikit's core,
  elekloader's core (`machines-dn2`: SHARC synths with IDs 5..31, filters 6..31, shown to the stock UI as FM TONE / LOWPASS 4).
- DN2 1.11: dn2mk2 and its forks; armio/dn2-dt2-firmware-research (Digitakt II sampler machines on the DN2, a sample
  filesystem in unused flash, 42-channel USB audio).
- **Multitone** (a multi-boot kernel for 1.12: chains a firmware from the +Drive, falls back to stock after 2 failed boots,
  STOP-held escape) proposes a firmware-identity registry and a shared +Drive data rule.
- Kit portability: mods reuse machine IDs, CC values and LFO WAVE values. A kit saved under one mod and loaded under
  another may show wrong machines: document your IDs.
- Going from a 1.12-based mod to a 1.11-based one is a downgrade: projects saved on 1.12 may not open on 1.11.
- digikit's core, elekloader's core and Multitone all hook the 1.12 boot and claim DDR / +Drive areas: running two of them
  together is untested. Say so in release notes.
- Others: elekloader/telos (mods kept on the unit), Donmanouche/OpenBridge-Digitone-2 (Linux Overbridge),
  ethernet8023/rytm-fw-re (Analog Rytm MKII: boot contract, display FIFO, MIDI UART; the same ColdFire family),
  emuyia/ems-machinedrum-firmware, endlea/digimod, Bezronczek/syntakt-firmware-workbench; elektronmods.com (mostly DN1 / DT1).

## Facts to verify (from others)
- [H] a 1024-byte bulk IN transfer wedges the DN2's USB controller (64-byte TX buffer per endpoint): keep IN packets <= 64 B.
- [H] MIDI RPC requests are dropped during the boot intro: wait until the OS is up (~60 s after a flash) before RPC.
- [H] the stock song LOAD trusts the stored row count: a corrupt song crashes on load.
- [H] the USB upgrade receiver does not check the 2 MiB limit (matches the stall in setup.md "Build, check, ship").
- Section 4's in-place margin: stock +31,182 B; a default-level recompress -39,318 B [H] (setup.md "Section 4's in-place loader").

## Risks
- **Elektron's policy** (Elektronauts, 2026-09-16) [V]: no sharing of mods, tools or links on Elektronauts and its channels;
  warnings about bricking, future updates, warranty and IP; general discussion is fine (clarified 2026-09-23). No takedown,
  DMCA or legal action found as of 2026-12-20. The norm every project follows: start from the user's own stock file
  (sha256-matched) and ship no Elektron bytes. Digiwerk checks that no 16-byte run of Elektron's file is in its patch: a
  cheap gate for any patcher.
- **Bricking**: every project documents the same recovery (setup.md "Recovery"). No unrecoverable DN2 reported [H].
- **Credit and licences**: a community hub (modwerk.app, Octatrack) stopped over credit disputes. Credit exactly what you
  take (GPL-2.0 Digiwerk / digikit, GPL-3.0 selache, AGPL dnfw / dn2mk2, MIT elektron-firmware-tool).
