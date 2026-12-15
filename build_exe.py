#!/usr/bin/env python3
"""Build a single-file Windows EXE of this CHIRP checkout with PyInstaller.

Usage (from the repo root, the folder that has chirpwx.py):

    .venv\\Scripts\\python.exe build_exe.py            # -> dist\\CHIRP.exe
    .venv\\Scripts\\python.exe build_exe.py --console  # keep a console window for debugging
    .venv\\Scripts\\python.exe build_exe.py --name MyChirp --version 2.0-meanderpaul

Run it with the project's venv Python so wxPython, pyserial, etc. get
bundled. The script installs PyInstaller into that venv if it is missing.

What it does, and why:
  1. Copies the chirp package into dist\\_build\\stage, so your source tree
     is never modified.
  2. Rewrites chirp\\drivers\\__init__.py in the copy as a static driver
     list. directory.import_drivers() expects this in a frozen Windows
     build. Without it the EXE starts but can't find any radio models,
     because a frozen app has no .py files to glob.
  3. Compiles chirp\\locale\\*.po into <lang>\\LC_MESSAGES\\CHIRP.mo, which is
     the path wxui looks for. Only .po files are in git, so translations
     would be missing otherwise. Plain Python; no gettext tools needed.
  4. Writes a PyInstaller spec (onefile, windowed) that lists every chirp
     module as a hidden import, found by walking the files, so nothing has
     to be imported at build time. chirp.share, chirp.stock_configs and the
     locale folder are bundled as data, which the app reads through
     importlib.resources.
  Everything printed is also saved to build_exe.log next to this script.
"""

import argparse
import ast
import array
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC_PKG = os.path.join(ROOT, 'chirp')
DIST = os.path.join(ROOT, 'dist')          # already in .gitignore
WORK = os.path.join(DIST, '_build')
STAGE = os.path.join(WORK, 'stage')

# Dev and test tooling in the venv that must not be bundled into the EXE
EXCLUDES = ['pytest', '_pytest', 'flake8', 'pyflakes', 'pycodestyle', 'pep8',
            'mypy', 'mock', 'ddt', 'execnet', 'xdist', 'pytest_html',
            'pytest_metadata', 'jinja2', 'pygments', 'tkinter', 'tests',
            'wx.py', 'wx.tools']


# Personal channel lists that stay on this PC and are never put in the EXE.
# They still show up when running from source. To use one in the EXE, open
# the channel library and click "Import...".
PRIVATE_LISTS = ['US MA Cape Cod Repeaters.csv']

LOGFILE = os.path.join(ROOT, 'build_exe.log')
_logfh = None


def _write_log(line):
    global _logfh
    try:
        if _logfh is None:
            _logfh = open(LOGFILE, 'w', encoding='utf-8')
        _logfh.write(line + '\n')
        _logfh.flush()
    except OSError:
        pass


def log(msg):
    line = '[build_exe] %s' % msg
    print(line, flush=True)
    _write_log(line)


def _pause():
    # When the script is double-clicked, keep the window open on failure
    if sys.platform == 'win32' and '--no-pause' not in sys.argv:
        try:
            input('\nPress Enter to close...')
        except Exception:
            pass


def die(msg):
    line = '[build_exe] ERROR: %s' % msg
    print(line, file=sys.stderr, flush=True)
    _write_log(line)
    _pause()
    sys.exit(1)


# --------------------------------------------------------------------------
# Preflight
# --------------------------------------------------------------------------

def maybe_reexec_in_venv():
    """If launched with a Python that lacks wx, retry with .venv's Python."""
    try:
        import wx  # noqa: F401
        return
    except ImportError:
        pass
    venv_py = os.path.join(ROOT, '.venv', 'Scripts', 'python.exe')
    if not os.path.exists(venv_py):
        venv_py = os.path.join(ROOT, '.venv', 'bin', 'python')
    if (os.path.exists(venv_py) and
            os.path.normcase(os.path.abspath(sys.executable)) !=
            os.path.normcase(os.path.abspath(venv_py))):
        log('wxPython not found in %s; re-running with %s'
            % (sys.executable, venv_py))
        sys.exit(subprocess.call([venv_py, os.path.abspath(__file__)] +
                                 sys.argv[1:]))
    die('wxPython is not installed for %s. Activate the project venv or '
        'run: pip install -r requirements.txt' % sys.executable)


def check_runtime_deps():
    missing = []
    for mod in ('wx', 'serial', 'requests', 'yattag', 'suds', 'lark',
                'yaml'):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if sys.platform == 'win32':
        try:
            import win32api  # noqa: F401
        except ImportError:
            missing.append('pywin32')
    if missing:
        die('Missing runtime packages: %s\n  pip install pyserial requests '
            'yattag suds lark pyyaml pywin32 wxPython' % ', '.join(missing))


def ensure_pyinstaller():
    try:
        import PyInstaller  # noqa: F401
        log('PyInstaller %s found' % PyInstaller.__version__)
    except ImportError:
        log('PyInstaller not found; installing it into this environment...')
        rc = subprocess.call([sys.executable, '-m', 'pip', 'install',
                              '--upgrade', 'pyinstaller'])
        if rc:
            die('pip install pyinstaller failed (exit %i)' % rc)


# --------------------------------------------------------------------------
# Staging
# --------------------------------------------------------------------------

def stage_sources(version):
    if os.path.isdir(WORK):
        shutil.rmtree(WORK)
    os.makedirs(STAGE)
    log('Copying sources to %s' % STAGE)
    shutil.copytree(
        SRC_PKG, os.path.join(STAGE, 'chirp'),
        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.xcf',
                                      '*.mo', '*.pot'))
    shutil.copy2(os.path.join(ROOT, 'chirpwx.py'), STAGE)

    for name in PRIVATE_LISTS:
        path = os.path.join(STAGE, 'chirp', 'stock_configs', name)
        if os.path.exists(path):
            os.remove(path)
            log('Left out personal channel list: %s' % name)

    if version:
        init = os.path.join(STAGE, 'chirp', '__init__.py')
        with open(init, encoding='utf-8') as f:
            text = f.read()
        text = text.replace('CHIRP_VERSION = "py3dev"',
                            'CHIRP_VERSION = %r' % version)
        with open(init, 'w', encoding='utf-8') as f:
            f.write(text)
        log('Stamped CHIRP_VERSION = %r' % version)


def freeze_driver_list():
    drv_dir = os.path.join(STAGE, 'chirp', 'drivers')
    names = sorted(fn[:-3] for fn in os.listdir(drv_dir)
                   if fn.endswith('.py') and not fn.startswith('__'))
    # Fail early on a driver with a syntax error. In the EXE it would only
    # show up as a model that silently goes missing.
    for name in names:
        path = os.path.join(drv_dir, name + '.py')
        with open(path, 'rb') as f:
            try:
                ast.parse(f.read(), path)
            except SyntaxError as e:
                die('Syntax error in driver %s: %s' % (name, e))
    with open(os.path.join(drv_dir, '__init__.py'), 'w',
              encoding='utf-8') as f:
        f.write('# Generated by build_exe.py for the frozen build\n')
        f.write('__all__ = [\n')
        for name in names:
            f.write('    %r,\n' % name)
        f.write(']\n')
    log('Froze driver list: %i driver modules' % len(names))
    return names


# --------------------------------------------------------------------------
# Minimal msgfmt (.po -> .mo), equivalent to CPython's Tools/i18n/msgfmt.py
# --------------------------------------------------------------------------

def _po_unquote(s):
    return ast.literal_eval(s)


def parse_po(path):
    """Return {msgid_bytes: msgstr_bytes} for translated, non-fuzzy entries."""
    messages = {}
    with open(path, encoding='utf-8') as f:
        lines = f.read().splitlines()
    lines.append('')

    ctx = msgid = msgid_plural = None
    msgstr = {}
    fuzzy = False
    section = None

    def flush():
        if msgid is None:
            return
        if fuzzy and msgid != '':
            return
        if msgid_plural is not None:
            key = msgid + '\0' + msgid_plural
            val = '\0'.join(msgstr[i] for i in sorted(msgstr))
        else:
            key = msgid
            val = msgstr.get(0, '')
        if ctx is not None:
            key = ctx + '\x04' + key
        if val.replace('\0', '') == '':
            return  # untranslated
        messages[key.encode('utf-8')] = val.encode('utf-8')

    for line in lines:
        line = line.strip()
        if line.startswith('#,') and 'fuzzy' in line:
            if section == 'msgstr':
                flush()
                ctx = msgid = msgid_plural = None
                msgstr = {}
                section = None
            fuzzy = True
            continue
        if line.startswith('#') or not line:
            if section == 'msgstr' and not line.startswith('#~'):
                flush()
                ctx = msgid = msgid_plural = None
                msgstr = {}
                fuzzy = False
                section = None
            continue
        if line.startswith('msgctxt'):
            if section == 'msgstr':
                flush()
                msgid = msgid_plural = None
                msgstr = {}
                fuzzy = False
            ctx = _po_unquote(line[7:].strip())
            section = 'ctx'
        elif line.startswith('msgid_plural'):
            msgid_plural = _po_unquote(line[12:].strip())
            section = 'plural'
        elif line.startswith('msgid'):
            if section == 'msgstr':
                flush()
                ctx = None
                msgid_plural = None
                msgstr = {}
                fuzzy = False
            msgid = _po_unquote(line[5:].strip())
            section = 'id'
        elif line.startswith('msgstr['):
            idx = int(line[7:line.index(']')])
            msgstr[idx] = _po_unquote(line[line.index(']') + 1:].strip())
            section = 'msgstr'
            cur_idx = idx
        elif line.startswith('msgstr'):
            msgstr[0] = _po_unquote(line[6:].strip())
            section = 'msgstr'
            cur_idx = 0
        elif line.startswith('"'):
            s = _po_unquote(line)
            if section == 'ctx':
                ctx += s
            elif section == 'id':
                msgid += s
            elif section == 'plural':
                msgid_plural += s
            elif section == 'msgstr':
                msgstr[cur_idx] += s
    flush()
    return messages


def write_mo(messages, path):
    keys = sorted(messages)
    ids = strs = b''
    offsets = []
    for k in keys:
        offsets.append((len(ids), len(k), len(strs), len(messages[k])))
        ids += k + b'\0'
        strs += messages[k] + b'\0'
    keystart = 7 * 4 + 16 * len(keys)
    valuestart = keystart + len(ids)
    koffsets = []
    voffsets = []
    for o1, l1, o2, l2 in offsets:
        koffsets += [l1, o1 + keystart]
        voffsets += [l2, o2 + valuestart]
    output = array.array('I', [0x950412de, 0, len(keys),
                               7 * 4, 7 * 4 + len(keys) * 8, 0, 0])
    output.extend(array.array('I', koffsets + voffsets))
    data = output.tobytes() + ids + strs
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def compile_locales():
    loc_dir = os.path.join(STAGE, 'chirp', 'locale')
    if not os.path.isdir(loc_dir):
        log('No locale directory; skipping translations')
        return 0
    count = 0
    for fn in sorted(os.listdir(loc_dir)):
        if not fn.endswith('.po'):
            continue
        lang = fn[:-3]
        try:
            msgs = parse_po(os.path.join(loc_dir, fn))
        except Exception as e:
            log('WARNING: could not compile %s (%s); skipping' % (fn, e))
            continue
        write_mo(msgs, os.path.join(loc_dir, lang, 'LC_MESSAGES',
                                    'CHIRP.mo'))
        count += 1
    log('Compiled %i translation catalogs' % count)
    return count


# --------------------------------------------------------------------------
# PyInstaller
# --------------------------------------------------------------------------

def module_list():
    """All chirp module names, found by walking files (no imports needed)."""
    mods = []
    pkg = os.path.join(STAGE, 'chirp')
    skip = {'share', 'locale', 'stock_configs', '__pycache__'}
    for dirpath, dirnames, filenames in os.walk(pkg):
        dirnames[:] = [d for d in dirnames if d not in skip]
        rel = os.path.relpath(dirpath, STAGE)
        base = rel.replace(os.sep, '.')
        for fn in filenames:
            if not fn.endswith('.py'):
                continue
            mod = base if fn == '__init__.py' else base + '.' + fn[:-3]
            mods.append(mod)
    return sorted(mods)


SPEC_TEMPLATE = """# Generated by build_exe.py -- do not edit, it is rewritten each build
from PyInstaller.utils.hooks import collect_data_files

hiddenimports = {hidden!r}

# wxPython's compiled modules import each other from C (wx.richtext needs
# wx._xml, wx.html2 needs wx._html, ...), which PyInstaller can't see.
# Bundle every one of them.
import importlib.util as _ilu
import os as _os
_wxspec = _ilu.find_spec('wx')
for _wxdir in (_wxspec.submodule_search_locations or []):
    for _fn in _os.listdir(_wxdir):
        if _fn.startswith('_') and _fn.endswith(('.pyd', '.so')):
            hiddenimports.append('wx.' + _fn.split('.')[0])
        elif (_fn.endswith('.py') and not _fn.startswith('__')):
            hiddenimports.append('wx.' + _fn[:-3])
print('build_exe: wx modules added: %s' % sorted(
    m for m in hiddenimports if m.startswith('wx.')))

datas = {datas!r}
for _pkg in ('lark', 'certifi'):
    try:
        datas += collect_data_files(_pkg)
    except Exception as e:
        print('build_exe: could not collect data for %s: %s' % (_pkg, e))

a = Analysis(
    [{script!r}],
    pathex=[{stage!r}],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={{}},
    runtime_hooks=[],
    excludes={excludes!r},
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name={name!r},
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console={console!r},
    icon={icon!r},
)
"""


def run_pyinstaller(name, console):
    pkg = os.path.join(STAGE, 'chirp')
    icon = os.path.join(pkg, 'share', 'chirp.ico')
    hidden = module_list() + ['serial.tools.list_ports',
                              'serial.tools.list_ports_windows']
    datas = [
        (os.path.join(pkg, 'share'), 'chirp/share'),
        (os.path.join(pkg, 'stock_configs'), 'chirp/stock_configs'),
        (os.path.join(pkg, 'locale'), 'chirp/locale'),
    ]
    spec = os.path.join(WORK, name + '.spec')
    with open(spec, 'w', encoding='utf-8') as f:
        f.write(SPEC_TEMPLATE.format(
            datas=datas, script=os.path.join(STAGE, 'chirpwx.py'),
            stage=STAGE, hidden=hidden, excludes=EXCLUDES, name=name,
            console=bool(console),
            icon=icon if os.path.exists(icon) else None))
    log('Wrote %s (%i hidden imports)' % (spec, len(hidden)))

    cmd = [sys.executable, '-m', 'PyInstaller', spec,
           '--noconfirm', '--clean',
           '--distpath', DIST,
           '--workpath', os.path.join(WORK, 'pyi')]
    log('Running PyInstaller (this takes a few minutes)...')
    log('  ' + ' '.join('"%s"' % c if ' ' in c else c for c in cmd))
    # Run with the staging dir as cwd so nothing imports from the real tree
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    proc = subprocess.Popen(cmd, cwd=WORK, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding='utf-8', errors='replace')
    for line in proc.stdout:
        line = line.rstrip()
        print(line, flush=True)
        _write_log(line)
    rc = proc.wait()
    if rc:
        die('PyInstaller failed (exit code %i). The full output is in %s'
            % (rc, LOGFILE))


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--name', default='CHIRP',
                   help='EXE name (default: CHIRP)')
    p.add_argument('--version', default=None,
                   help='Override CHIRP_VERSION in the build '
                        '(default: leave as py3dev)')
    p.add_argument('--console', action='store_true',
                   help='Show a console window (useful for debugging)')
    p.add_argument('--keep-work', action='store_true',
                   help='Keep dist/_build after a successful build')
    p.add_argument('--no-pause', action='store_true',
                   help='Do not wait for Enter when the build fails')
    p.add_argument('--stage-only', action='store_true',
                   help='Only prepare the staged sources; skip PyInstaller')
    args = p.parse_args()

    log('Python %s at %s' % (sys.version.split()[0], sys.executable))
    if not os.path.exists(os.path.join(ROOT, 'chirpwx.py')):
        die('Put build_exe.py in the CHIRP repo root (next to chirpwx.py)')

    if not args.stage_only:
        if sys.platform != 'win32':
            log('WARNING: PyInstaller does not cross-compile. Run this on '
                'Windows to get a .exe; on %s you will get a native '
                'binary.' % sys.platform)
        maybe_reexec_in_venv()
        check_runtime_deps()
        ensure_pyinstaller()

    stage_sources(args.version)
    freeze_driver_list()
    compile_locales()

    if args.stage_only:
        log('Staged build tree is at %s' % STAGE)
        return

    run_pyinstaller(args.name, args.console)

    exe = os.path.join(DIST, args.name + ('.exe' if sys.platform == 'win32'
                                          else ''))
    if not os.path.exists(exe):
        die('PyInstaller finished but %s was not produced' % exe)
    if not args.keep_work:
        shutil.rmtree(WORK, ignore_errors=True)
    size_mb = os.path.getsize(exe) / (1024 * 1024)
    log('Done: %s (%.1f MB)' % (exe, size_mb))


if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        raise
    except BaseException:
        import traceback
        tb = traceback.format_exc()
        print(tb, file=sys.stderr)
        _write_log(tb)
        die('Unexpected error (details above and in %s)' % LOGFILE)
