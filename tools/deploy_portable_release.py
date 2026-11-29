"""Promote a verified portable bundle to the local tool directory and GitHub."""

import argparse
import csv
import io
import json
from pathlib import Path, PurePosixPath
import stat
import subprocess
import tempfile
import urllib.parse
import zipfile

from c_session_release import copy_verified, save
from package_portable_deploy import BASE, BASE_SHA, OUT, TAG, WORK
from package_portable_refresh import EXE, ROOT, binary, open_bundle, sha
from publish_github_release import API, REPO, Github, git

PROD = Path(r'D:\tools\01_Game_tools\L4D2_tools\L4D2_Tools_Portable')
BACKUP = WORK / 'production-before'
STAGED = WORK / 'production-after'


def checked(path):
    if (path.is_symlink() or path.is_junction() or
        getattr(path.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f'Reparse point: {path}')


def target(directory, key):
    relative = PurePosixPath(key)
    assert not relative.is_absolute() and '..' not in relative.parts and '\\' not in key and ':' not in key
    assert relative.parts and all(part.casefold() not in ('csp_spray_data', '.release-backups', '.git')
                                  for part in relative.parts)
    base = directory.resolve(strict=True)
    assert base == directory.absolute()
    result = base.joinpath(*relative.parts)
    assert result.resolve().is_relative_to(base)
    for p in (result, *result.parents):
        if p.exists() or p.is_symlink():
            checked(p)
        if p == base:
            break
    assert not result.exists() or result.is_file()
    return result


def raw_bundle(path):
    files = open_bundle(path)
    with zipfile.ZipFile(path) as archive:
        for key in ('manifest.json', 'SHA256SUMS.txt'):
            files[key] = archive.read(key)
    return files


def verify():
    proof = json.loads((WORK / 'verification.json').read_text(encoding='utf-8'))
    assert proof['status'] == 'PASS' and proof['game_payload_unchanged']
    assert sha(BASE.read_bytes()) == BASE_SHA and sha(OUT.read_bytes()) == proof['new_zip_sha256']
    assert all(row['exit_status'] == 0 for row in proof['commands'])
    assert any('TestIntegratedApplyPreservesEditImmediatelyBeforeWrite' in row['stdout']
               and 'TestIntegratedPlanRejectsStaleAddonSnapshot' in row['stdout'] for row in proof['commands'])
    old, new = raw_bundle(BASE), raw_bundle(OUT)
    assert old.keys() <= new.keys() and old[EXE] != new[EXE]
    assert all(old[k] == new[k] for k in old if k.startswith('game/'))
    assert sum(k.startswith('game/') for k in new) == 84
    return proof, old, new


def stopped():
    rows = subprocess.run(['tasklist', '/FI', f'IMAGENAME eq {EXE}', '/FO', 'CSV', '/NH'],
                          capture_output=True, text=True, errors='replace', check=True).stdout
    if any(row and row[0].casefold() == EXE.casefold() for row in csv.reader(io.StringIO(rows))):
        raise RuntimeError(f'Exit {EXE} before promotion')


def snapshot(path):
    return sha(path.read_bytes()) if path.exists() else None


def stage(old, new):
    changed = sorted(k for k in new if old.get(k) != new[k])
    for key in changed:
        binary(STAGED / key, new[key])
        if key in old:
            backup = BACKUP / key
            if not backup.exists():
                binary(backup, old[key])
            assert backup.read_bytes() == old[key]
    return changed


def transition(root, old, new, changed, reverse=False, production=False):
    before, after = (new, old) if reverse else (old, new)
    source, recovery = (BACKUP, STAGED) if reverse else (STAGED, BACKUP)
    paths = {k: target(root, k) for k in new}
    directory = (root / 'CSP_Spray_Data')
    data_identity = (directory.stat().st_dev, directory.stat().st_ino) if directory.is_dir() else None
    digest = lambda files, k: sha(files[k]) if k in files else None
    if production:
        assert root == PROD and data_identity is not None
        stopped()
    initial = {k: snapshot(p) for k, p in paths.items()}
    for k in paths:
        assert initial[k] in (digest(before, k), digest(after, k)), f'Unexpected production file: {paths[k]}'
    # Promote EXE last, so a completed launch always sees the new matching sidecar.
    order = sorted(changed, key=lambda k: (k == EXE, k))
    applied = []

    def copy(key, files, storage):
        path = target(root, key)
        if key not in files:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        assert target(root, key) == path
        copy_verified(storage / key, path, digest(files, key))

    try:
        for key in order:
            if production:
                stopped()
            path = paths[key]
            assert snapshot(target(root, key)) == initial[key], f'File changed during promotion: {path}'
            if initial[key] == digest(after, key):
                continue
            try:
                copy(key, after, source)
            except BaseException:
                if snapshot(path) == digest(after, key):
                    applied.append(key)
                raise
            applied.append(key)
        assert {k: snapshot(p) for k, p in paths.items()} == {k: digest(after, k) for k in paths}
        if data_identity is not None:
            assert data_identity == (directory.stat().st_dev, directory.stat().st_ino)
    except BaseException:
        for key in reversed(applied):
            if snapshot(target(root, key)) == digest(after, key):
                copy(key, before, recovery)
        raise
    return applied


def deploy(reverse=False):
    _, old, new = verify()
    changed = stage(old, new)
    with tempfile.TemporaryDirectory(dir=WORK, prefix='promotion-check-') as folder:
        fixture = Path(folder)
        for p, data in old.items():
            binary(fixture / p, data)
        private = fixture / 'CSP_Spray_Data/sentinel'
        binary(private, b'keep user state')
        assert transition(fixture, old, new, changed) == sorted(changed, key=lambda k: (k == EXE, k))
        assert not transition(fixture, old, new, changed)
        assert transition(fixture, old, new, changed, reverse=True)
        assert private.read_bytes() == b'keep user state'
    for key in changed:
        print('TARGET', target(PROD, key))
    applied = transition(PROD, old, new, changed, reverse=reverse, production=True)
    save(WORK / ('production-rollback.json' if reverse else 'production.json'),
         {'status': 'PASS', 'production': str(PROD), 'exe_sha256': sha((old if reverse else new)[EXE]),
          'changed': applied, 'all_bundle_files_verified': True, 'user_data_preserved': True,
          'rollback_fixture_verified': True})
    print('PASS production readback, idempotence and exact rollback fixture')


def publish():
    proof, _, new = verify()
    deployed = json.loads((WORK / 'production.json').read_text(encoding='utf-8'))
    assert deployed['status'] == 'PASS' and deployed['exe_sha256'] == sha(new[EXE])
    assert all(snapshot(target(PROD, k)) == sha(v) for k, v in new.items())
    assert not git('status', '--porcelain')
    commit = git('rev-parse', 'HEAD')
    assert git('rev-parse', TAG + '^{commit}') == commit
    api = Github()
    remote = api.request(API)
    assert remote['full_name'].lower() == REPO.lower() and remote['permissions']['push']
    assert api.request(API + '/git/ref/heads/main')['object']['sha'] == commit
    tag = api.request(API + '/git/ref/tags/' + TAG)['object']
    if tag['type'] == 'tag':
        tag = api.request(API + '/git/tags/' + tag['sha'])['object']
    assert tag['type'] == 'commit' and tag['sha'] == commit
    url = API + '/releases/tags/' + TAG
    release = api.request(url, missing=True)
    if release is None:
        release = next((r for r in api.request(API + '/releases?per_page=100') if r['tag_name'] == TAG), None)
    if release is None:
        release = api.request(API + '/releases', 'POST', {
            'tag_name': TAG, 'target_commitish': commit, 'draft': True, 'prerelease': False,
            'name': f'{TAG} — 区分两种部署',
            'body': (ROOT / f'docs/releases/{TAG}.md').read_text(encoding='utf-8')})
    endpoint = API + '/releases/' + str(release['id'])
    if release['draft'] and not release['assets']:
        upload = release['upload_url'].split('{', 1)[0]
        api.request(upload + '?' + urllib.parse.urlencode({'name': OUT.name}),
                    'POST', OUT.read_bytes(), binary=True)

    def asset(row):
        [uploaded] = row['assets']
        assert uploaded['name'] == OUT.name and uploaded['state'] == 'uploaded'
        assert uploaded['size'] == OUT.stat().st_size
        assert uploaded['digest'] == 'sha256:' + proof['new_zip_sha256']
        return uploaded

    release = api.request(endpoint)
    asset(release)
    if release['draft']:
        api.request(endpoint, 'PATCH', {'draft': False, 'prerelease': False, 'make_latest': 'true'})
    release = api.request(url)
    uploaded = asset(release)
    assert not release['draft'] and not release['prerelease']
    assert api.request(API + '/releases/latest')['tag_name'] == TAG
    save(WORK / 'published.json', {'commit': commit, 'url': release['html_url'], 'asset': {
        k: uploaded[k] for k in ('name', 'size', 'digest', 'browser_download_url')}})
    print('PASS GitHub Latest and verified upload:', release['html_url'])


if __name__ == '__main__':
    actions = {'deploy': deploy, 'rollback': lambda: deploy(reverse=True), 'publish': publish}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=actions)
    actions[parser.parse_args().action]()
