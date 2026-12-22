from pathlib import Path
import ast
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    ROOT / 'app.py', ROOT / 'desktop_app.py', ROOT / 'wan_adapter.py',
    ROOT / 'wan_discovery.py', ROOT / 'model_download_runner.py',
    ROOT / 'standalone_runner.py', ROOT / 'requirements-standalone.txt',
    ROOT / 'templates' / 'index.html', ROOT / 'static' / 'app.js',
    ROOT / 'static' / 'style.css', ROOT / 'static' / 'blackbone-icon.svg',
    ROOT / 'static' / 'blackbone.ico',
    ROOT / 'build_tools' / 'build_windows.bat', ROOT / 'build_tools' / 'installer.iss',
    ROOT / 'BlackBone Video AI.spec',
]
missing = [str(p.relative_to(ROOT)) for p in REQUIRED if not p.is_file()]
if missing:
    print('MISSING:', ', '.join(missing))
    sys.exit(1)
for path in ROOT.rglob('*.py'):
    if any(part in {'build', 'dist', '__pycache__', '.build-venv'} for part in path.parts):
        continue
    ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
app = (ROOT / 'app.py').read_text(encoding='utf-8')
if 'debug=True' in app or 'use_reloader=True' in app:
    print('Unsafe debug/reloader configuration detected')
    sys.exit(1)
if 'LOCALAPPDATA' not in app or 'RESOURCE_BASE' not in app:
    print('Expected resource/data path split was not found')
    sys.exit(1)
if 'C:\\Users\\Giovanni' in app:
    print('Personal absolute Windows path detected')
    sys.exit(1)
spec = (ROOT / 'BlackBone Video AI.spec').read_text(encoding='utf-8')
for filename in ('standalone_runner.py', 'requirements-standalone.txt', 'model_download_runner.py'):
    if filename not in spec:
        print(f'Required packaged resource missing from PyInstaller spec: {filename}')
        sys.exit(1)
print(f'OK: {len(REQUIRED)} required files present; Python syntax parsed; release path checks passed.')
print('NOTE: this validates source/package structure, not GPU generation.')
