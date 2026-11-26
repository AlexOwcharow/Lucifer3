# Third-party notices

Original Lucifer 3 code is MIT licensed. Runtime components are independently
licensed; no Lucifer 2 source is included.

- **Qt for Python / PySide6 Essentials / Shiboken6**: LGPLv3 (alternative commercial
  terms are available from Qt). Dynamically linked libraries remain separate in
  the app's `Contents/Frameworks`; users may inspect/debug their use and replace
  them with compatible modified versions. Re-sign modified binaries ad-hoc on
  Apple Silicon as required by macOS. Source:
  https://code.qt.io/cgit/pyside/pyside-setup.git/ and https://code.qt.io/cgit/qt/
  Corresponding version is recorded in the bundled dependency inventory.
- **pypdf**: BSD-3-Clause.
- **pypdfium2**: Apache-2.0 / BSD-3-Clause; PDFium and bundled third parties have
  their own notices distributed with the PDFium binary.
- **Pillow**: MIT-CMU.
- **genanki, jsonschema, python-dotenv**: MIT.
- **Anthropic Python SDK**: MIT. **httpx**: BSD-3-Clause.
- Transitive dependencies retain their included notices/licenses.
- **PyInstaller** (build tool/bootloader): GPLv2 with distribution exception.

The build copies installed package license/notice files and a complete version
inventory into `Contents/Resources/licenses/`. Qt/PDFium source and license
references are supplied here; their licenses are also bundled. We do not prohibit
reverse engineering for debugging modifications to LGPL components.
