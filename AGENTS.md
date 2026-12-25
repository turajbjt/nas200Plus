# NAS200+ Repository Rules & Release Policy

Every change made in this repository MUST follow this end-to-end release pipeline so users always have an up-to-date, verified, downloadable firmware release and accurate documentation:

1. **Auto-Increment Release Version on Every Change**
   - Any time code, scripts, kernel/Buildroot configs, or Web UI files are changed, auto-increment the semantic version in `VERSION` using `python3 tools/bump_release.py` (patch bump by default, or `--minor` / `--major` when appropriate).
2. **Update Documentation Automatically**
   - Always keep `CHANGELOG.md`, `README.md`, and relevant `docs/*.md` (`docs/INSTALL.md`, `docs/WEBUI.md`, `docs/CLI.md`, `docs/STORAGE.md`, `docs/HARDWARE.md`, `docs/RECOVERY.md`) updated to reflect every user-visible or operational change and the new release version.
3. **Complete Testing Before Releasing**
   - Run all syntax checks (`sh -n`, `bash -n`, `python3 -m py_compile`, Web UI inline JS `node --check`), hardened C compilation (`-O2 -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3 -fstack-protector-strong -D_FILE_OFFSET_BITS=64 -Wall -Wextra -Werror -Wformat=2 -Wshadow`), unit tests (`make test-unit`), and the full **5-stage QEMU `i486` / 32 MB verification suite** (`make test-qemu`).
4. **Build New Downloadable Firmware Artifacts**
   - Rebuild any modified Buildroot packages/overlays, pack Flash Rescue + USB A/B images, generate the compressed `.img.xz` and `SHA256SUMS.txt` (`make all release-bundle`), and verify checksums before publishing.
5. **Publish & Tag Automatically**
   - Commit the code + version + documentation updates, tag `v<VERSION>`, and push to `origin/master` and `origin v<VERSION>` (GitHub Actions in `.github/workflows/ci.yml` also auto-bumps, builds, verifies in QEMU, and publishes a downloadable GitHub Release at `releases/latest` on pushes to `master`).
6. **Web UI & Input Security**
   - Every Web UI/CGI input must be strictly allowlisted and length-bounded server-side (`webui/cgi-bin/api.cgi`, `webui/cgi-bin/media.cgi`, and downstream `nas200-*` tools), all state-mutating endpoints must require `POST` + CSRF origin/referer/`Sec-Fetch-Site` validation, and `webui/index.html` must never use `innerHTML` or unsafe DOM sinks.
