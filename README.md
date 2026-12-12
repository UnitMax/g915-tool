# g915

A small Python tool for the Logitech G915 keyboard on Windows. It sets the key
colours and reprograms the G-keys (G1-G5) without G HUB.

It is a single file, `g915.py`, with no packages to install. You run it when you
want to change something; nothing stays running in the background.

## Requirements

- Windows with Python 3 (developed on Python 3.14)
- A Logitech G915, connected through its LIGHTSPEED receiver

The USB cable connection is in the code too, but has not been tested.

## Running it

From PowerShell:

```powershell
python g915.py gkeys
```

From WSL, use the Windows Python. Linux Python does not work, because the tool
calls Windows DLLs:

```bash
python.exe g915.py gkeys
```

The examples below use `python`; in WSL, write `python.exe` instead.

## G-keys

Show what G1-G5 currently send:

```powershell
python g915.py gkeys
```

Assign new keys, in order from G1 to G5:

```powershell
python g915.py gkeys F13 F14 F15 F16 F17
```

This is saved in the keyboard's flash memory, so you only need to do it once. It
keeps working without this tool, after a restart and on other computers.

Available keys are `F1`-`F24` and `0`-`9`. Modifier combinations such as Ctrl+F13
are not supported.

### Profiles

The keyboard stores three profiles, selected with the M1, M2 and M3 keys. Each
has its own G1-G5 assignment. Changes go to M1 unless you add `--profile`:

```powershell
python g915.py gkeys F18 F19 F20 F21 F22 --profile 2
```

### Factory defaults

| Profile | G1-G5 send | Command to restore |
|---|---|---|
| M1 | F1-F5 | `python g915.py gkeys F1 F2 F3 F4 F5` |
| M2 | 1-5 | `python g915.py gkeys 1 2 3 4 5 --profile 2` |
| M3 | 6-0 | `python g915.py gkeys 6 7 8 9 0 --profile 3` |

### Checking that it works

Run this in PowerShell, then press a G-key. It prints the name of the key:

```powershell
[Console]::ReadKey($true).Key
```

## Lighting

```powershell
python g915.py            # blue base colour
python g915.py FF8800     # any other base colour, as RRGGBB
```

Some keys get their own colour on top of the base: G1-G5 are red and both Enter
keys are green. To change this, edit `KEY_COLORS` near the top of `g915.py`. The
key names you can use are listed in `KEYS`, just above it.

### Saving the lighting on the keyboard

Without `--save`, the colours are temporary. To store the base colour on the
keyboard:

```powershell
python g915.py --save                        # blue, for profile M1
python g915.py FF8800 --save --profile 2     # orange, for profile M2
```

What is kept when you switch the keyboard off and on (tested on a G915):

| Setting | Kept? |
|---|---|
| Base colour | Yes, with `--save` |
| Individual key colours (`KEY_COLORS`) | No |

So after a power cycle the whole keyboard shows the base colour. To get the
individual key colours back, run `python g915.py` again.

The base colour goes into the profile's flash memory, at half brightness when the
keyboard is idle. It replaces that profile's built-in lighting effect.

The keyboard has a "save" flag for individual key colours. The tool sends it and
the keyboard accepts it, but the colours are not restored. G HUB appears to store
custom lighting another way, by uploading a file through the firmware-update
feature (`0x00D0`). This tool does not do that because it is riskier.

Use `--save` when you change colours, not on every start: each use writes to the
keyboard's memory.

There is no command to restore the factory lighting effects.

## Troubleshooting

- **"G915 not found"**: the keyboard is probably asleep. Press a key and run the
  command again.
- **A G-key types a digit**: you are in profile M2 or M3. Press M1.
- **"keyboard is in host mode"**: other software, usually G HUB, has taken over
  and the stored profiles are inactive. Close it and try again.
- **G-keys changed after installing G HUB**: G HUB can overwrite the stored
  profiles. Run your `gkeys` command again.
- **"Verification failed"**: the write did not complete correctly. Run the same
  command again.
- **"bad checksum"**: the stored profile is damaged or in an unknown format, so
  the tool refuses to change it.

## How it works

The tool uses `ctypes` to call `hid.dll` and `setupapi.dll`, and talks to the
keyboard in HID++ 2.0, Logitech's own protocol. It uses these features:

| Feature | Purpose |
|---|---|
| `0x8071` RGB Effects | Base colour (live) |
| `0x8081` Per-key lighting | Individual key colours |
| `0x8100` Onboard Profiles | G-key assignments and base colour in flash |

Each profile is a 255-byte flash sector. The G-key assignments start at offset
`0x20`, with 4 bytes per key: `80 02 <modifiers> <HID key code>`. Four 11-byte
lighting effects start at `0xD0`: logo, keys, then the same two for idle. The last
two bytes are a CRC-CCITT checksum. Before writing, the tool checks the existing
checksum; afterwards, it reads the sector back and compares it. The keyboard also
keeps a read-only factory copy of every profile.

## License

MIT, see [LICENSE](LICENSE).
