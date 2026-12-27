# MayOS Classic review candidate: independent color atlas (original mask ABI unchanged).
mayos_classic_sources := assets/classic/art.py assets/classic/export.py
build/linux_classic_icons.h: $(mayos_classic_sources) assets/linux_icons.py build/linux_icons.h | build
	$(PYTHON) -B assets/classic/export.py header $@
build/installer_classic_icons.h: $(mayos_classic_sources) scripts/installer_icons.py | build
	$(PYTHON) -B assets/classic/export.py installer-header $@
linux-installed-desktop: build/linux_classic_icons.h build/installer_classic_icons.h
build/linux/mayos-desktop-low-memory: build/linux_classic_icons.h
build/linux/mayos-files build/linux/mayos-archive build/linux/mayos-photos build/linux/mayos-screenshot: linux/native_classic_palette.h build/linux_classic_icons.h
.PHONY: classic-icon-stage
# Stage into an explicit build root only. Never overwrite host or vendor icons.
classic-icon-stage:
	$(PYTHON) -B assets/classic/export.py stage build/classic-icon-stage
