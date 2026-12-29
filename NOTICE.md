# Third-party software

The source code in this repository is under the MIT license, except the patches below, which stay under the license of the program they change.

- `system/patches/*` and `system/tree/*`: patches for lxpanel, libfm, vte, Buildroot and others. License of each program.
- `system/package/*`: package recipes in the format of [Buildroot](https://buildroot.org) (GPL-2.0-or-later).

The image that `system/build.sh` produces contains, among others: Linux (GPL-2.0), BusyBox (GPL-2.0), glibc (LGPL-2.1), openbox (GPL-2.0), lxpanel, pcmanfm, lxterminal and libfm (GPL-2.0, LGPL-2.1), GTK (LGPL-2.1), Python (PSF-2.0), Xorg (MIT), opencode (MIT, a fork: changes and build script are in `agent/`). If you give the image to somebody, give them the sources too: `LEGAL=1 ./system/build.sh` puts them with all license texts into `legal-info`.

QEMU (GPL-2.0) is started as a separate program and is not part of this repository.
