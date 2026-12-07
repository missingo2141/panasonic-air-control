"""Build on Windows: python scripts/build_windows.py --repository owner/repo"""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from version import VERSION
from updater import validate_repository

parser=argparse.ArgumentParser(); parser.add_argument('--repository',required=True)
args=parser.parse_args()
if sys.platform!='win32': raise SystemExit('Build the Windows executable on Windows or with the GitHub Actions workflow.')
repository=validate_repository(args.repository)
config=ROOT/'version.py'; original=config.read_text()
try:
    config.write_text('VERSION = '+repr(VERSION)+'\nRELEASE_REPOSITORY = '+repr(repository)+'\n')
    subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onefile','--windowed',
        '--name','Panasonic-Air-Control','--collect-all','aio_panasonic_comfort_cloud',
        '--copy-metadata','aio-panasonic-comfort-cloud','--collect-all','keyring',
        '--hidden-import','keyring.backends.Windows','--copy-metadata','keyring',
        str(ROOT/'control.py')],cwd=ROOT,check=True)
finally:
    config.write_text(original)
exe=ROOT/'dist'/'Panasonic-Air-Control.exe'
exe.with_suffix('.exe.sha256').write_text(hashlib.sha256(exe.read_bytes()).hexdigest()+'  '+exe.name+'\n')
print('Built',exe)
