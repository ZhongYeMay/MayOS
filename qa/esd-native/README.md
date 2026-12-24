# MayOS Linux64 C-ESD native QA

D86 is an independent QA candidate, not a MayOS release. The product retains its 0.5.4 version string. Only the installed-desktop Makefile and linux/installed/linux_pty.c differ from the D82 source lock; D86 adds bounded error handling for the failed-exec diagnostic. The D85 strict Debian archive co-signature checks are unchanged. In this QA build only, MayOS omits the optional Easter artwork from the installed desktop and installer renderer. The factory wallpaper and user-authorized native installer icons are preserved.

The single approved workflow builds a temporary ESD ISO from signed Debian inputs, verifies the real offline installer on a new 32 GiB virtual disk, then boots that exact installation without optical media or guest networking. If all native checks pass, the run exposes only two unscaled 1920×1080 PNGs: Settings About and native MayOS Terminal running the official Fastfetch binary. Nothing in this branch replaces a release, changes a website, or publishes the ISO.

See source-lock.tsv for the scoped checkout lock and each helper for the build and evidence contract.
