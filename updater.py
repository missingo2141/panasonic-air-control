"""Public GitHub Releases updates, with bounded downloads and SHA-256 checking."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse, quote
from urllib.request import Request, urlopen
from packaging.version import Version, InvalidVersion

ASSET_NAME = 'Panasonic-Air-Control.exe'
MAX_EXE_BYTES = 250 * 1024 * 1024
MAX_METADATA_BYTES = 2 * 1024 * 1024
class UpdateError(Exception): pass

@dataclass(frozen=True)
class Release:
    version: str
    executable_url: str
    checksum_url: str
    notes: str
    repository: str

def validate_repository(value):
    value=value.strip()
    if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9_.-]{1,100}',value):
        raise UpdateError('Enter a public GitHub repository as owner/repository.')
    if value.split('/')[1] in ('.','..'):
        raise UpdateError('Invalid repository name.')
    return value

def validate_asset_url(url, repository, filename):
    p=urlparse(url)
    prefix='/'+repository+'/releases/download/'
    if p.scheme!='https' or p.netloc!='github.com' or p.query or p.fragment or not p.path.startswith(prefix):
        raise UpdateError('The release points outside the configured GitHub repository.')
    tail=p.path[len(prefix):].split('/')
    if len(tail)!=2 or tail[-1]!=filename or not tail[0]:
        raise UpdateError('Unexpected release asset URL.')
    return url

def read_url(url, limit):
    request=Request(url,headers={'User-Agent':'Panasonic-Air-Control-Updater','Accept':'application/vnd.github+json' if 'api.github.com' in url else 'application/octet-stream'})
    try:
        with urlopen(request,timeout=30) as response:
            data=response.read(limit+1)
            if len(data)>limit: raise UpdateError('The download exceeds the allowed size.')
            return data
    except HTTPError as exc:
        if exc.code==404: raise UpdateError('No public release found. Publish the Windows release on GitHub first.') from exc
        if exc.code in (403,429): raise UpdateError('GitHub temporarily refused the request. Try again later.') from exc
        raise UpdateError('GitHub download failed (HTTP '+str(exc.code)+').') from exc
    except (URLError,TimeoutError,OSError) as exc:
        raise UpdateError('Could not contact GitHub. Check your internet connection.') from exc

def parse_release(data,repository,current_version):
    repository=validate_repository(repository)
    if data.get('draft') or data.get('prerelease'): return None
    try:
        tag=data['tag_name']
        version=Version(tag.lstrip('v'))
        current=Version(current_version)
    except (KeyError,TypeError,InvalidVersion) as exc:
        raise UpdateError('The release version is invalid.') from exc
    if version.is_prerelease or version.is_devrelease or version<=current: return None
    assets={asset.get('name'):asset for asset in data.get('assets',[]) if isinstance(asset,dict)}
    def asset(name):
        item=assets.get(name,{})
        if item.get('state')!='uploaded' or not isinstance(item.get('browser_download_url'),str):
            raise UpdateError('The release is missing its Windows application or SHA-256 checksum.')
        return validate_asset_url(item['browser_download_url'],repository,name)
    return Release(str(version),asset(ASSET_NAME),asset(ASSET_NAME+'.sha256'),str(data.get('body') or '')[:8000],repository)

def check_release(repository,current_version):
    repository=validate_repository(repository)
    raw=read_url('https://api.github.com/repos/'+repository+'/releases/latest',MAX_METADATA_BYTES)
    try: data=json.loads(raw)
    except (ValueError,UnicodeError) as exc: raise UpdateError('GitHub returned invalid release data.') from exc
    if not isinstance(data,dict): raise UpdateError('GitHub returned invalid release data.')
    return parse_release(data,repository,current_version)

def parse_checksum(raw):
    try: text=raw.decode('ascii').strip()
    except UnicodeError as exc: raise UpdateError('Invalid checksum file.') from exc
    match=re.fullmatch(r'([0-9a-fA-F]{64})(?:[ \t]+\*?'+re.escape(ASSET_NAME)+')?',text)
    if not match: raise UpdateError('Invalid checksum file.')
    return match.group(1).lower()

def stage_release(release,data_directory):
    validate_asset_url(release.executable_url,release.repository,ASSET_NAME)
    validate_asset_url(release.checksum_url,release.repository,ASSET_NAME+'.sha256')
    expected=parse_checksum(read_url(release.checksum_url,4096))
    stage=Path(data_directory)/'updates'; stage.mkdir(parents=True,exist_ok=True)
    folder=Path(tempfile.mkdtemp(prefix='release-',dir=stage))
    output=folder/ASSET_NAME
    try:
        digest=hashlib.sha256(); total=0
        request=Request(release.executable_url,headers={'User-Agent':'Panasonic-Air-Control-Updater'})
        with urlopen(request,timeout=45) as response, output.open('wb') as stream:
            while True:
                chunk=response.read(1024*1024)
                if not chunk: break
                total+=len(chunk)
                if total>MAX_EXE_BYTES: raise UpdateError('The application download is unexpectedly large.')
                digest.update(chunk); stream.write(chunk)
        if digest.hexdigest()!=expected: raise UpdateError('Checksum mismatch. The update was not installed.')
        with output.open('rb') as stream:
            if stream.read(2)!=b'MZ': raise UpdateError('The download is not a Windows application.')
        return output,expected
    except Exception:
        output.unlink(missing_ok=True)
        raise

# This helper runs independently after the main executable exits. Paths are passed
# as argv, never interpolated into PowerShell commands. It retains one rollback copy.
INSTALL_SCRIPT = r'''param(
 [Parameter(Mandatory=$true)][string]$Target,
 [Parameter(Mandatory=$true)][string]$Payload,
 [Parameter(Mandatory=$true)][string]$Expected,
 [Parameter(Mandatory=$true)][int]$ParentPid
)
$ErrorActionPreference='Stop'
$Log=Join-Path (Split-Path -Parent $Payload) 'install.log'
$Backup=$Target+'.previous'
$Incoming=$Target+'.incoming'
$Moved=$false
try {
 $Process=Get-Process -Id $ParentPid -ErrorAction SilentlyContinue
 if ($Process) {
  if (-not $Process.WaitForExit(60000)) { throw 'The application did not close within 60 seconds.' }
 }
 if ((Get-FileHash -LiteralPath $Payload -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Expected) { throw 'Checksum mismatch before installation.' }
 Copy-Item -LiteralPath $Payload -Destination $Incoming -Force
 if ((Get-FileHash -LiteralPath $Incoming -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Expected) { throw 'Checksum mismatch after copy.' }
 for ($Attempt=0; $Attempt -lt 20; $Attempt++) {
  try {
   if (Test-Path -LiteralPath $Backup) { Remove-Item -LiteralPath $Backup -Force }
   Move-Item -LiteralPath $Target -Destination $Backup -Force
   $Moved=$true
   break
  } catch {
   if ($Attempt -eq 19) { throw }
   Start-Sleep -Milliseconds 500
  }
 }
 Move-Item -LiteralPath $Incoming -Destination $Target -Force
 Start-Process -FilePath $Target -WorkingDirectory (Split-Path -Parent $Target)
 'Update installed successfully.' | Set-Content -LiteralPath $Log
 Remove-Item -LiteralPath $Payload -Force -ErrorAction SilentlyContinue
} catch {
 $Failure=$_.Exception.Message
 if ($Moved -and (Test-Path -LiteralPath $Backup)) {
  try {
   if (Test-Path -LiteralPath $Target) { Remove-Item -LiteralPath $Target -Force }
   Move-Item -LiteralPath $Backup -Destination $Target -Force
   Start-Process -FilePath $Target -WorkingDirectory (Split-Path -Parent $Target)
  } catch { $Failure += ' Rollback also failed: '+$_.Exception.Message }
 }
 $Failure | Set-Content -LiteralPath $Log
 Add-Type -AssemblyName System.Windows.Forms
 [System.Windows.Forms.MessageBox]::Show('Update failed. '+$Failure+"`nLog: "+$Log,'Air Control update') | Out-Null
 exit 1
} finally {
 Remove-Item -LiteralPath $Incoming -Force -ErrorAction SilentlyContinue
}
'''

def launch_installer(payload,expected):
    if sys.platform!='win32' or not getattr(sys,'frozen',False):
        raise UpdateError('In-app installation requires the packaged Windows application. Use GitHub Releases or build it first.')
    target=Path(sys.executable).resolve()
    if not os.access(target.parent,os.W_OK):
        raise UpdateError('Install Air Control in your user folder before using in-app updates.')
    payload=Path(payload).resolve()
    if hashlib.sha256(payload.read_bytes()).hexdigest()!=expected:
        raise UpdateError('The staged update changed. Nothing was installed.')
    script=payload.parent/'install-update.ps1'; script.write_text(INSTALL_SCRIPT,encoding='utf-8-sig')
    powershell=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
    subprocess.Popen([str(powershell),'-NoProfile','-ExecutionPolicy','Bypass','-File',str(script),
        '-Target',str(target),'-Payload',str(payload),'-Expected',expected,'-ParentPid',str(os.getpid())],
        creationflags=subprocess.CREATE_NO_WINDOW|subprocess.DETACHED_PROCESS,close_fds=True)
