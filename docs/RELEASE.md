# Release checklist

Target: Apple Silicon, macOS 14+, unsigned/not notarized, ad-hoc signed by
PyInstaller. No Apple credentials needed. Build on arm64 macOS, not cross-compiled.
Compatibility with older OS versions is not certified solely by deployment target.

1. Install pinned dependencies and editable package in a fresh virtual environment.
2. Run `ruff check .` and `QT_QPA_PLATFORM=offscreen python -m pytest -q`.
3. Run `python scripts/build_macos.py`. This produces the .app, arm64 DMG,
   SHA256 checksum, and dependency/license notices.
4. Run source and frozen-app `--smoke-test` using an isolated `LUCIFER3_HOME`.
5. Run frozen `--worker-smoke-test`: exercise packaged subprocess import without
   credentials or lectures. A missing binary/import must fail the build.
6. Verify app signature with `codesign --verify --deep --strict` and DMG with
   `hdiutil verify`. Check no `.env`, local project, lecture or key is bundled.
7. Perform live acceptance with user-provided credentials: SAP and OpenRouter,
   a representative German lecture, vector diagram/scanned page, box grouping,
   cancellation/reopen/resume, full card/source review, actual Anki import.
   Offline tests do not establish AI output quality or private SAP accessibility.
8. Push source, tag `v3.0.0`, attach DMG/checksum to GitHub release. The Actions
   workflow repeats tests and packaging for subsequent tags.

User-data location is independent of the installation. For backups: close the app,
copy the whole project container. Updating the DMG does not overwrite project data.
