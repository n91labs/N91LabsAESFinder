# N91LabsAESFinder

A lightweight, zero-dependency Python script for Windows that automatically extracts the 256-bit AES key from Unreal Engine games using hardware **AES-NI** (`aesdec`) decryption.

## How It Works

1. Parses the PE headers of the target `.exe` and scans the `.text` section for the `aesdec` instruction (`66 0F 38 DE`).
2. Launches the game under a minimal native Windows debugger (`CreateProcessW` with `DEBUG_ONLY_THIS_PROCESS`).
3. Places a software breakpoint (`0xCC`) at the resolved `aesdec` address.
4. When the game begins decrypting `.pak` / `.utoc` data and hits the breakpoint, the script reads 32 bytes from the `RCX` register, prints the formatted `0x...` key, and terminates the process.

## Requirements

- **OS:** Windows (x64)
- **Python:** 3.8+ (uses only built-in libraries: `ctypes`, `struct`, `sys`)

## Usage

Pass the path to the game's shipping executable as an argument:

```powershell
python auto_aes_finder.py "C:\Path\To\Game\Binaries\Win64\Game-Win64-Shipping.exe"
```

Or set `DEFAULT_EXE` inside `auto_aes_finder.py` and run it without arguments:

```powershell
python auto_aes_finder.py
```

### Example Output

```text
[*] Found aesdec RVA: 0x80C807
[*] Launched process PID 13176, waiting for decryption...
[*] Breakpoint set at 0x7FF69B2DC807

[+] AES-256 KEY:
0xA1B2C3D4XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
```

The output key can be pasted directly into **FModel**, **retoc**, or other Unreal Engine asset tools.

## Compatibility & Limitations

**Typically works with:**
- Modern **UE 4.25–4.27** and **UE 5.x** games using standard `FAES` compiled with AES-NI.
- Unprotected single-player / co-op titles without kernel-level anti-cheat.

**Known limitations:**
- **Older UE4 builds (software AES):** Games that use S-Box lookup tables instead of `aesdec` are not supported.
- **Anti-cheat & packers:** Games protected by EAC, BattlEye, Denuvo, or Themida will usually block debugger attachment or crash on launch.
- **Multiple `aesdec` instances:** The script hooks the first `aesdec` found in `.text`. If a third-party library (e.g., OpenSSL, Steam SDK) appears earlier in the binary, it may capture a TLS session key instead of the `.pak` key.
- **Register differences:** Assumes the key pointer is passed in `RCX` (standard for many MSVC/Clang UE builds, though some compilers or inlined functions may use `RDX`, `R8`, or `R9`).

## Disclaimer

This tool is intended for educational purposes, reverse engineering research, and local game modding only.
