import ctypes
import struct
import sys

DEFAULT_EXE = r"C:\Path\To\Game\Binaries\Win64\Game-Win64-Shipping.exe"

kernel32 = ctypes.windll.kernel32
DEBUG_ONLY_THIS_PROCESS = 0x00000002
DBG_CONTINUE = 0x00010002
DBG_EXCEPTION_NOT_HANDLED = 0x80010001
EXCEPTION_DEBUG_EVENT = 1
CREATE_PROCESS_DEBUG_EVENT = 3
EXIT_PROCESS_DEBUG_EVENT = 5
EXCEPTION_BREAKPOINT = 0x80000003
THREAD_GET_CONTEXT = 0x0008
CONTEXT_INTEGER = 0x00100002


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_uint32), ("lpReserved", ctypes.c_wchar_p),
        ("lpDesktop", ctypes.c_wchar_p), ("lpTitle", ctypes.c_wchar_p),
        ("dwX", ctypes.c_uint32), ("dwY", ctypes.c_uint32),
        ("dwXSize", ctypes.c_uint32), ("dwYSize", ctypes.c_uint32),
        ("dwXCountChars", ctypes.c_uint32), ("dwYCountChars", ctypes.c_uint32),
        ("dwFillAttribute", ctypes.c_uint32), ("dwFlags", ctypes.c_uint32),
        ("wShowWindow", ctypes.c_uint16), ("cbReserved2", ctypes.c_uint16),
        ("lpReserved2", ctypes.c_void_p), ("hStdInput", ctypes.c_void_p),
        ("hStdOutput", ctypes.c_void_p), ("hStdError", ctypes.c_void_p),
    ]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", ctypes.c_void_p), ("hThread", ctypes.c_void_p),
        ("dwProcessId", ctypes.c_uint32), ("dwThreadId", ctypes.c_uint32),
    ]


def find_aesdec_rva(exe_path: str) -> int:
    with open(exe_path, "rb") as f:
        data = f.read()
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    num_sec = struct.unpack_from("<H", data, pe_off + 6)[0]
    opt_size = struct.unpack_from("<H", data, pe_off + 20)[0]
    sec_off = pe_off + 24 + opt_size
    for i in range(num_sec):
        off = sec_off + i * 40
        if data[off:off + 8].rstrip(b"\x00") == b".text":
            text_va = struct.unpack_from("<I", data, off + 12)[0]
            text_size, text_raw = struct.unpack_from("<II", data, off + 16)
            pos = data.find(b"\x66\x0f\x38\xde", text_raw, text_raw + text_size)
            if pos != -1:
                return text_va + (pos - text_raw)
    raise RuntimeError("Could not find aesdec instruction in the .text section.")


def main():
    exe_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_EXE
    rva = find_aesdec_rva(exe_path)
    print(f"[*] Found aesdec RVA: 0x{rva:X}")

    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(si)
    pi = PROCESS_INFORMATION()

    ok = kernel32.CreateProcessW(
        exe_path, None, None, None, False,
        DEBUG_ONLY_THIS_PROCESS, None, None,
        ctypes.byref(si), ctypes.byref(pi)
    )
    if not ok:
        raise ctypes.WinError()

    print(f"[*] Launched process PID {pi.dwProcessId}, waiting for decryption...")

    buf = ctypes.create_string_buffer(256)
    bp_addr = 0
    first_sys_bp = True

    while kernel32.WaitForDebugEvent(ctypes.byref(buf), 0xFFFFFFFF):
        code, pid, tid = struct.unpack_from("<III", buf.raw, 0)
        cont_status = DBG_CONTINUE

        if code == CREATE_PROCESS_DEBUG_EVENT:
            base = struct.unpack_from("<Q", buf.raw, 40)[0]
            bp_addr = base + rva
            int3 = ctypes.c_ubyte(0xCC)
            written = ctypes.c_size_t(0)
            kernel32.WriteProcessMemory(
                pi.hProcess, ctypes.c_void_p(bp_addr),
                ctypes.byref(int3), 1, ctypes.byref(written)
            )
            kernel32.FlushInstructionCache(pi.hProcess, ctypes.c_void_p(bp_addr), 1)
            print(f"[*] Breakpoint set at 0x{bp_addr:X}")

        elif code == EXCEPTION_DEBUG_EVENT:
            exc_code = struct.unpack_from("<I", buf.raw, 16)[0]
            exc_addr = struct.unpack_from("<Q", buf.raw, 32)[0]

            if exc_code == EXCEPTION_BREAKPOINT:
                if exc_addr == bp_addr:
                    h_thread = kernel32.OpenThread(THREAD_GET_CONTEXT, False, tid)
                    ctx_raw = ctypes.create_string_buffer(1232 + 16)
                    addr = ctypes.addressof(ctx_raw)
                    aligned = (addr + 15) & ~15
                    offset = aligned - addr
                    struct.pack_into("<I", ctx_raw, offset + 0x30, CONTEXT_INTEGER)

                    if kernel32.GetThreadContext(h_thread, ctypes.c_void_p(aligned)):
                        rcx = struct.unpack_from("<Q", ctx_raw.raw, offset + 0x80)[0]
                        key_buf = ctypes.create_string_buffer(32)
                        read_n = ctypes.c_size_t(0)
                        kernel32.ReadProcessMemory(
                            pi.hProcess, ctypes.c_void_p(rcx),
                            key_buf, 32, ctypes.byref(read_n)
                        )
                        print(f"\n[+] AES-256 KEY:\n0x{key_buf.raw.hex().upper()}\n")
                    kernel32.CloseHandle(h_thread)
                    kernel32.TerminateProcess(pi.hProcess, 0)
                    break
                elif first_sys_bp:
                    first_sys_bp = False
                else:
                    cont_status = DBG_EXCEPTION_NOT_HANDLED
            else:
                cont_status = DBG_EXCEPTION_NOT_HANDLED

        elif code == EXIT_PROCESS_DEBUG_EVENT:
            print("[-] Process exited before the breakpoint was hit.")
            break

        kernel32.ContinueDebugEvent(pid, tid, cont_status)

    kernel32.CloseHandle(pi.hThread)
    kernel32.CloseHandle(pi.hProcess)


if __name__ == "__main__":
    main()