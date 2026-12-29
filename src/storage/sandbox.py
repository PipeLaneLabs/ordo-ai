"""Run one command so that it can touch only its own folders, and no network.

Generated code is untrusted. This file is also a program: started as
``python -I sandbox.py <policy> <command...>``, it gives up its own rights for good and
then becomes the command. Every process that the command starts has the same limits.
It uses the standard library alone, because it runs outside the application.

Three features of the Linux kernel do the work. None needs root or a container:

- Landlock limits which files can be opened, and which processes can be signalled.
- Seccomp refuses new sockets, so there is no network, local services included.
- Resource limits cap the memory, the processes and the size of a file.
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import struct
import subprocess
import sys
from functools import cache
from pathlib import Path

# The exit code of a command that was refused because the sandbox could not be set up.
REFUSED = 126

_GIB = 1024**3
_MEMORY_BYTES = 4 * _GIB
_FILE_BYTES = 100 * 1024**2
# Processes and threads that a command may add to those the user already has.
_PROCESSES = 256

# Landlock. The numbers are the same on every processor.
_CREATE_RULESET, _ADD_RULE, _RESTRICT_SELF = 444, 445, 446
_EXECUTE, _WRITE, _READ, _LIST = 1 << 0, 1 << 1, 1 << 2, 1 << 3
_TRUNCATE = 1 << 14
_ALL_FILE_RIGHTS = (1 << 15) - 1
_DEVICES = 1 << 6 | 1 << 11  # Creating character and block devices
_LOOK = _EXECUTE | _READ | _LIST
_SCOPE_SIGNALS = 1 << 1
# Version 3 can stop a program from emptying files, version 6 from signalling others.
_OLDEST_LANDLOCK, _LANDLOCK_WITH_SCOPES = 3, 6

# prctl
_SET_SECCOMP, _SECCOMP_FILTER = 22, 2
_SET_SECUREBITS, _ROOT_IS_NOT_SPECIAL = 28, 0b11
_SET_NO_NEW_PRIVS = 38

# What a seccomp filter can answer
_ALLOW, _REFUSE, _KILL = 0x7FFF0000, 0x00050001, 0x80000000

# Per processor: its audit number and its numbers for the refused system calls.
_PROCESSORS = {
    "x86_64": (
        0xC000003E,
        {
            "socket": 41,
            "setpgid": 109,
            "setsid": 112,
            "kill": 62,
            "tkill": 200,
            "tgkill": 234,
        },
    ),
    "aarch64": (
        0xC00000B7,
        {
            "socket": 198,
            "setpgid": 154,
            "setsid": 157,
            "kill": 129,
            "tkill": 130,
            "tgkill": 131,
        },
    ),
}
_PIDFD_SEND_SIGNAL, _IO_URING_SETUP = 424, 425
_X32_CALLS = 0x40000000


class SandboxError(Exception):
    """The kernel cannot provide the sandbox."""


def command(args: list[str], writable: list[Path]) -> list[str]:
    """Return the command that runs another one in the sandbox.

    Args:
        args: The program and its arguments.
        writable: The folders that it may read and change. It can read Python and the
            system's programs too, and nothing else.
    """
    policy = json.dumps([str(folder.resolve()) for folder in writable])
    return [sys.executable, "-I", str(Path(__file__).resolve()), policy, *args]


@cache
def problem() -> str | None:
    """Say why this computer cannot run the sandbox, or None if it can."""
    if sys.platform != "linux":
        return "it needs Linux"
    # A real try: a container may have the features and still forbid them.
    result = subprocess.run(  # noqa: S603 - our own launcher and a fixed command
        command([sys.executable, "-c", ""], []),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode == 0:
        return None
    return result.stderr.strip()[-300:] or f"it exited with {result.returncode}"


def _check(result: int, step: str) -> int:
    if result < 0:
        raise SandboxError(f"{step}: {os.strerror(ctypes.get_errno())}")
    return result


def _limit_resources() -> None:
    import resource  # noqa: PLC0415 - Windows does not have it

    running = 0
    for entry in Path("/proc").iterdir():
        try:
            if entry.name.isdigit() and entry.stat().st_uid == os.getuid():
                running += len(list((entry / "task").iterdir()))
        except OSError:  # It has just ended
            continue
    for kind, wanted in (
        (resource.RLIMIT_AS, _MEMORY_BYTES),
        (resource.RLIMIT_FSIZE, _FILE_BYTES),
        (resource.RLIMIT_NPROC, running + _PROCESSES),
        (resource.RLIMIT_CORE, 0),
    ):
        most = resource.getrlimit(kind)[1]
        limit = wanted if most == resource.RLIM_INFINITY else min(wanted, most)
        resource.setrlimit(kind, (limit, limit))


def _drop_root(libc: ctypes.CDLL) -> None:
    """Give up what root may do beyond any other user."""
    if os.geteuid() != 0:
        return
    _check(libc.prctl(_SET_SECUREBITS, _ROOT_IS_NOT_SPECIAL, 0, 0, 0), "dropping root")
    header = struct.pack("Ii", 0x20080522, 0)
    _check(libc.capset(header, bytes(24)), "dropping root's capabilities")


def _limit_files(libc: ctypes.CDLL, writable: list[str]) -> bool:
    """Apply Landlock, and return whether it also stops signals to other processes."""
    version = _check(libc.syscall(_CREATE_RULESET, None, 0, 1), "Landlock")
    if version < _OLDEST_LANDLOCK:
        raise SandboxError("Landlock: this needs Linux 6.2 or later")
    scoped = version >= _LANDLOCK_WITH_SCOPES
    rules = struct.pack("QQQ", _ALL_FILE_RIGHTS, 0, _SCOPE_SIGNALS if scoped else 0)
    ruleset = _check(
        libc.syscall(
            _CREATE_RULESET, rules, ctypes.c_size_t(len(rules) if scoped else 8), 0
        ),
        "Landlock rules",
    )
    readable = {sys.prefix, sys.base_prefix, "/usr", "/bin", "/sbin", "/lib", "/lib64"}
    allowed = dict.fromkeys(readable, _LOOK)
    allowed |= dict.fromkeys(("/etc/ld.so.cache", "/etc/localtime"), _READ)
    # Python looks up the type of a file here, as when a web app sends a page.
    allowed["/etc/mime.types"] = _READ
    # Debian keeps a part of Python's start-up code here.
    allowed["/etc/python{}.{}".format(*sys.version_info)] = _READ | _LIST
    allowed |= dict.fromkeys(("/dev/urandom", "/dev/random", "/dev/zero"), _READ)
    allowed["/dev/null"] = _READ | _WRITE | _TRUNCATE
    allowed |= dict.fromkeys(writable, _ALL_FILE_RIGHTS & ~_DEVICES)
    for path, rights in allowed.items():
        try:
            folder = os.open(path, os.O_PATH | os.O_CLOEXEC)
        except FileNotFoundError:
            if path in writable:
                raise
            continue
        rule = struct.pack("=Qi", rights, folder)
        _check(libc.syscall(_ADD_RULE, ruleset, 1, rule, 0), f"Landlock for {path}")
        os.close(folder)
    _check(libc.syscall(_RESTRICT_SELF, ruleset, 0), "Landlock")
    os.close(ruleset)
    return scoped


def _limit_calls(libc: ctypes.CDLL, *, signals_are_limited: bool) -> None:
    """Refuse the system calls that lead to a network or out of the process group."""
    if platform.machine() not in _PROCESSORS or sys.maxsize < 2**32:
        raise SandboxError(f"no rules for a {platform.machine()} processor")
    audit, calls = _PROCESSORS[platform.machine()]
    # Leaving the process group would let a program outlive its run.
    refused = [calls["socket"], calls["setsid"], calls["setpgid"], _IO_URING_SETUP]
    own_only = []
    if not signals_are_limited:
        refused += [calls["tkill"], _PIDFD_SEND_SIGNAL]
        own_only = [calls["kill"], calls["tgkill"]]

    load, equal, at_least, answer = 0x20, 0x15, 0x35, 0x06
    program = [
        (load, 0, 0, 4),  # The processor: a 32-bit call would have other numbers
        (equal, 1, 0, audit),
        (answer, 0, 0, _KILL),
        (load, 0, 0, 0),  # The number of the call
    ]
    if platform.machine() == "x86_64":
        program += [(at_least, 0, 1, _X32_CALLS), (answer, 0, 0, _REFUSE)]
    for number in refused:
        program += [(equal, 0, 1, number), (answer, 0, 0, _REFUSE)]
    for number in own_only:
        program += [
            (equal, 0, 4, number),
            (load, 0, 0, 16),  # The first argument: which process
            (equal, 0, 1, os.getpid()),
            (answer, 0, 0, _ALLOW),
            (answer, 0, 0, _REFUSE),
        ]
    program.append((answer, 0, 0, _ALLOW))

    code = b"".join(struct.pack("HBBI", *step) for step in program)
    buffer = ctypes.create_string_buffer(code, len(code))
    header = struct.pack("HxxxxxxQ", len(program), ctypes.addressof(buffer))
    _check(libc.prctl(_SET_SECCOMP, _SECCOMP_FILTER, header, 0, 0), "seccomp")


def _restrict(writable: list[str]) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    _limit_resources()
    _drop_root(libc)
    _check(libc.prctl(_SET_NO_NEW_PRIVS, 1, 0, 0, 0), "no new privileges")
    scoped = _limit_files(libc, writable)
    _limit_calls(libc, signals_are_limited=scoped)


def main(argv: list[str]) -> int:
    """Restrict this process and become the command. Return only if that fails."""
    policy, *args = argv
    try:
        _restrict(json.loads(policy))
        os.execvp(args[0], args)  # noqa: S606 - running the command is the purpose
    except (OSError, SandboxError, ValueError) as e:
        sys.stderr.write(f"The sandbox refused to run this: {e}\n")
    return REFUSED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
