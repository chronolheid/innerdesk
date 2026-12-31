# Security

The user is the master of the guest, so the border is outside it. The whole guest is treated as hostile.

| Threat | What stands in the way |
| --- | --- |
| The bridge becomes a proxy to the internet or to the host | It has no code for network, files or starting programs at the guest's request. A call that is not in your list is refused |
| Forged or flooding calls | The bridge rebuilds every value, cuts length and rate, drops invisible characters. **What the call means is for your program to check**, and in an online game for your server: never trust a client |
| Network from the guest | No network card. The kernel has TCP/IP only for the loopback `lo`, so that programs of the guest can talk to each other; there is no IPv6 and no route anywhere. Jailed scripts do not get even that |
| Host files | No shared folders. QEMU sees the image and one disk file |
| Escape through QEMU | Few devices; on Windows QEMU sits in a job object: one process, no clipboard, dies with the bridge. There is no full sandbox (AppContainer) yet |
| Untrusted scripts inside the guest | `worker.py`: own user id, own namespaces, empty `/home`, `/run`, `/tmp`, limits on memory and processes, one socket out |
| The model is used to reach something else | `ai.chat` is rebuilt field by field: no address, key or model name can be passed. An agent of yours runs as the user of the guest and can do what the user can, no more |
| Damage to the system | The root and your programs are read-only, there is no setuid and no root password. Only the user's disk is writable |

Check it from the inside: `innerdesk-probe --run check`.

Found a hole? Please open a private security advisory rather than an issue.
