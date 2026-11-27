# Minimal native Qt bundle. No web engine, old project code, .env or user data.
from PyInstaller.utils.hooks import collect_all
from lucifer3 import __version__

raw_data, raw_binaries, raw_imports = collect_all('pypdfium2_raw')
a = Analysis(
    ['launcher.py'], pathex=['.'], binaries=raw_binaries,
    datas=raw_data + [('build/licenses', 'licenses'), ('README.md', '.'),
                      ('THIRD_PARTY.md', '.'), ('LICENSE', '.'), ('.env.example', 'config')],
    hiddenimports=raw_imports + ['lucifer3.jobs'],
    hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebEngineQuick',
              'PySide6.QtPdf', 'PySide6.QtPdfWidgets', 'matplotlib', 'numpy', 'tkinter', 'pytest'],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Lucifer3', debug=False,
          bootloader_ignore_signals=False, strip=False, upx=False, console=False,
          disable_windowed_traceback=False, argv_emulation=False, target_arch='arm64',
          codesign_identity=None, entitlements_file=None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='Lucifer3')
app = BUNDLE(coll, name='Lucifer3.app', icon='build/icon.icns',
             bundle_identifier='com.alexowcharow.lucifer3',
              info_plist={'CFBundleShortVersionString': __version__, 'CFBundleVersion': __version__,
                         'LSMinimumSystemVersion': '14.0', 'NSHighResolutionCapable': True,
                         'NSHumanReadableCopyright': '© 2026 Lucifer 3 contributors'})
