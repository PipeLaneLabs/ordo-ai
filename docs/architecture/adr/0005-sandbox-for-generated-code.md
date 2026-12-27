# ADR-0005: A sandbox from the Linux kernel for generated code

**Status:** accepted, 2026-12-27

## Context

The agents run code that a model wrote. It ran as the service's own user, so a hostile or careless reply could read the `.env` file, take the API keys from the server's memory, change other workflows or send data away.

The usual answers do not fit. A container for each run needs access to the Docker socket, which is as powerful as root on the host. Tools built on user namespaces, such as Bubblewrap, are often blocked inside a container. A hosted sandbox costs money and needs another account.

## Decision

`Workspace.run` starts every tool through `src/storage/sandbox.py`. That program gives up its own rights for good and then becomes the tool, so all that the tool starts has the same limits:

| Limit | Kernel feature |
|---|---|
| Reads and writes only the workspace and a private temporary folder. Can also read Python and the system's programs | Landlock |
| Opens no sockets, not even to localhost | seccomp |
| Cannot signal or inspect processes outside | Landlock, or seccomp on kernels before 6.12 |
| 4 GB of memory for each process, 256 more processes, 100 MB for each file | Resource limits |
| Nothing runs on after the tool | One process group, which it cannot leave |

It works without root, inside a container with Docker's default settings, and adds no dependency.

It fails closed. The app does not start, and no tool runs, where the sandbox does not work. A person can set `SANDBOX=off`, but not in production. The offline demo runs only scripted code, so it goes on without the sandbox and says so.

## Consequences

- Windows and macOS need Docker or a codespace for real runs.
- A generated test cannot start a local server or use `multiprocessing`'s shared memory. The agents are told to use a framework's test client.
- Root is exempt from the limit on processes. The production image does not run as root.
- The sandbox does not limit the total disk space, or changes to the permissions of the service's own files (roadmap, D-01).
- The kernel is shared, so a fault in it could break the sandbox. Serving strangers needs a virtual machine for each run as well.
