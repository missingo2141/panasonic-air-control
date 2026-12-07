import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import updater as u

REPO='example/panasonic-air-control'
def release(version='v5.0.0'):
    return {'tag_name':version,'body':'New version','draft':False,'prerelease':False,
            'assets':[{'name':name,'state':'uploaded','browser_download_url':'https://github.com/'+REPO+'/releases/download/'+version+'/'+name}
                for name in (u.ASSET_NAME,u.ASSET_NAME+'.sha256')]}
class BytesResponse:
    def __init__(self,data): self.data=data; self.position=0
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def read(self,size):
        chunk=self.data[self.position:self.position+size]; self.position+=len(chunk); return chunk

class ReleaseTests(unittest.TestCase):
    def test_new_version_and_assets(self):
        r=u.parse_release(release(),REPO,'4.0.0')
        self.assertEqual(r.version,'5.0.0')
    def test_current_older_and_prerelease_ignored(self):
        for version in ('v4.0.0','v3.0.0','v5.0.0rc1'):
            self.assertIsNone(u.parse_release(release(version),REPO,'4.0.0'))
    def test_draft_ignored(self):
        r=release(); r['draft']=True
        self.assertIsNone(u.parse_release(r,REPO,'4.0.0'))
    def test_malformed_version(self):
        with self.assertRaises(u.UpdateError): u.parse_release(release('garbage'),REPO,'4.0.0')
    def test_missing_checksum_rejected(self):
        r=release(); r['assets'].pop()
        with self.assertRaises(u.UpdateError): u.parse_release(r,REPO,'4.0.0')
    def test_other_repository_rejected(self):
        r=release(); r['assets'][0]['browser_download_url']='https://github.com/evil/app/releases/download/v5.0.0/'+u.ASSET_NAME
        with self.assertRaises(u.UpdateError): u.parse_release(r,REPO,'4.0.0')
    def test_bad_repositories(self):
        for repo in ('../bad','owner/repo/path','https://github.com/a/b','owner/repo;rm','owner/..'):
            with self.assertRaises(u.UpdateError): u.validate_repository(repo)
    def test_checksum_strict(self):
        digest='a'*64
        self.assertEqual(u.parse_checksum((digest+'  '+u.ASSET_NAME).encode()),digest)
        for data in (b'bad',('a'*64+' other.exe').encode()):
            with self.assertRaises(u.UpdateError): u.parse_checksum(data)
    def test_verified_stage(self):
        payload=b'MZ'+b'application bytes'; digest=hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as folder,patch.object(u,'read_url',return_value=digest.encode()),patch.object(u,'urlopen',return_value=BytesResponse(payload)):
            output,expected=u.stage_release(u.parse_release(release(),REPO,'4.0.0'),folder)
            self.assertEqual(output.read_bytes(),payload); self.assertEqual(expected,digest)
    def test_corrupt_download_not_installed(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(u,'read_url',return_value=b'a'*64),patch.object(u,'urlopen',return_value=BytesResponse(b'MZwrong')):
            with self.assertRaises(u.UpdateError): u.stage_release(u.parse_release(release(),REPO,'4.0.0'),folder)
            self.assertFalse(list(Path(folder).rglob('*.exe')))
    def test_non_executable_rejected(self):
        payload=b'not an exe'; digest=hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as folder,patch.object(u,'read_url',return_value=digest.encode()),patch.object(u,'urlopen',return_value=BytesResponse(payload)):
            with self.assertRaises(u.UpdateError): u.stage_release(u.parse_release(release(),REPO,'4.0.0'),folder)
    def test_source_cannot_replace_running_python(self):
        with self.assertRaises(u.UpdateError): u.launch_installer(Path('unused'),'a'*64)

if __name__=='__main__': unittest.main()
