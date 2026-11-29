"""Deploy/rollback only the v1.15.4 C pair and publish the verified portable ZIP."""

import argparse
import json
import urllib.parse

from c_session_release import GAME, copy_verified, safe_target, save, stopped
from package_flashlight_release import OUT, PAYLOAD, TAG, WORK
from package_portable_refresh import DLL, ROOT, VPK, binary, open_bundle, sha
from publish_github_release import API, REPO, Github, git

LOCAL_BEFORE = {
    VPK: 'c2afc17e125effd572185b53629a4f1da38b298851538ebef6941817fefde74b',
    DLL: '695886ed45fda3fa22eb78e9bba01f342caac568c60430107dc58c485affe2f6',
}
BACKUP = WORK / 'before-local-deployment'


def staged():
    native = json.loads((WORK / 'native-build.json').read_text(encoding='utf-8'))
    expected = {VPK: LOCAL_BEFORE[VPK], DLL: native['dll_sha256']}
    assert native['helper_version'] == '1.3.6'
    assert all(sha((PAYLOAD / p).read_bytes()) == digest for p, digest in expected.items())
    return native, expected


def protected_game_files():
    # Enumerate without reading unrelated addons or personal tool data. Only the
    # two checked targets are writable; report hashes for known spray resources.
    fixed = (GAME / 'left4dead2/addonlist.txt', GAME / 'bin/neko/plugins/CSPSelector.dll',
             GAME / 'left4dead2/addons/CSP_Numbered_Selector_TEST.vpk',
             GAME / 'left4dead2/addons/CSP_Personal_Sprays.vpk')
    spray = (GAME / 'left4dead2/materials/vgui/logos').glob('csp_*')
    return {str(p): sha(p.read_bytes()) if p.is_file() else None for p in sorted(set(fixed) | set(spray))}


def deploy(reverse=False, dry=False):
    native, new = staged()
    for relative, profile in (('bin/engine.dll', 'engine'), ('left4dead2/bin/client.dll', 'client'),
                              ('bin/gameui.dll', 'gameui'), ('bin/vstdlib.dll', 'vstdlib')):
        assert sha((GAME / relative).read_bytes()) == native[f'{profile}_profile_sha256'], relative
    assert (GAME / 'bin/left4neko.dll').is_file()
    stopped()
    targets = {VPK: safe_target('vpk'), DLL: safe_target('helper')}
    current = {p: sha(path.read_bytes()) for p, path in targets.items()}
    assert current in (LOCAL_BEFORE, new), 'Unexpected installed C pair; no writes'
    for path in targets.values():
        print('TARGET', path.resolve())
    addon_list = (GAME / 'left4dead2/addonlist.txt').read_bytes()
    name = VPK.split('/')[-1]
    assert name.encode('gbk') in addon_list or name.encode() in addon_list
    if dry:
        print('PASS known installed pair, game stopped, compatible game binaries')
        return
    if current == LOCAL_BEFORE and not reverse:
        for p, path in targets.items():
            backup = BACKUP / p
            if not backup.exists():
                binary(backup, path.read_bytes())
    assert all(sha((BACKUP / p).read_bytes()) == digest for p, digest in LOCAL_BEFORE.items())
    before, after = (new, LOCAL_BEFORE) if reverse else (LOCAL_BEFORE, new)
    destination, recovery = (BACKUP, PAYLOAD) if reverse else (PAYLOAD, BACKUP)
    unchanged = protected_game_files()
    if current != after:
        try:
            for p, path in targets.items():
                stopped()
                assert sha(path.read_bytes()) == before[p]
                if before[p] != after[p]:
                    copy_verified(destination / p, path, after[p])
        except BaseException:
            stopped()
            for p, path in targets.items():
                if before[p] != after[p] == sha(path.read_bytes()):
                    copy_verified(recovery / p, path, before[p])
            raise
    assert {p: sha(path.read_bytes()) for p, path in targets.items()} == after
    assert protected_game_files() == unchanged
    save(WORK / ('rollback-result.json' if reverse else 'deployment.json'),
         {'paths': {str(path): {'before': before[p], 'after': after[p]} for p, path in targets.items()},
          'protected': unchanged})
    print('PASS paired hashes verified; other addons, addonlist and spray assets untouched')


def publish():
    _, expected = staged()
    record = json.loads((WORK / 'verification.json').read_text(encoding='utf-8'))
    assert record['new_zip_sha256'] == sha(OUT.read_bytes()) and record['verified_rollback']
    assert all(row['exit_status'] == 0 for row in record['commands'])
    payload = open_bundle(OUT)
    assert all(sha(payload['game/' + p]) == digest for p, digest in expected.items())
    runtime = json.loads((WORK / 'runtime.json').read_text(encoding='utf-8'))
    assert runtime['status'] == 'PASS' and runtime['helper_sha256'] == expected[DLL]
    review = json.loads((WORK / 'final-review.json').read_text(encoding='utf-8'))
    assert review['status'] == 'PASS' and review['portable_sha256'] == record['new_zip_sha256']
    assert not git('status', '--porcelain')
    commit = git('rev-parse', 'HEAD')
    assert git('rev-parse', TAG + '^{commit}') == commit
    api = Github()
    repo = api.request(API)
    assert repo['full_name'].lower() == REPO.lower() and repo['permissions']['push']
    assert api.request(API + '/git/ref/heads/main')['object']['sha'] == commit
    tag_ref = api.request(API + '/git/ref/tags/' + TAG)['object']
    if tag_ref['type'] == 'tag':
        tag_ref = api.request(API + '/git/tags/' + tag_ref['sha'])['object']
    assert tag_ref['type'] == 'commit' and tag_ref['sha'] == commit
    url = API + '/releases/tags/' + TAG
    release = api.request(url, missing=True)
    if release is None:
        release = next((r for r in api.request(API + '/releases?per_page=100') if r['tag_name'] == TAG), None)
    if release is None:
        release = api.request(API + '/releases', 'POST', {
            'tag_name': TAG, 'target_commitish': commit, 'name': f'{TAG} — 修复宽光圈手电掉光',
            'body': (ROOT / f'docs/releases/{TAG}.md').read_text(encoding='utf-8'),
            'draft': True, 'prerelease': False})
    endpoint = API + '/releases/' + str(release['id'])
    if release['draft'] and not release['assets']:
        upload = release['upload_url'].split('{', 1)[0]
        api.request(upload + '?' + urllib.parse.urlencode({'name': OUT.name}),
                    'POST', OUT.read_bytes(), binary=True)
    def check_asset(release):
        [asset] = release['assets']
        assert asset['name'] == OUT.name and asset['state'] == 'uploaded'
        assert asset['size'] == OUT.stat().st_size and asset['digest'] == 'sha256:' + record['new_zip_sha256']
        return asset
    release = api.request(endpoint)
    check_asset(release)
    if release['draft']:
        api.request(endpoint, 'PATCH', {'draft': False, 'prerelease': False, 'make_latest': 'true'})
    release = api.request(url)
    asset = check_asset(release)
    assert not release['draft'] and not release['prerelease']
    assert api.request(API + '/releases/latest')['tag_name'] == TAG
    save(WORK / 'published.json', {'commit': commit, 'tag': TAG, 'url': release['html_url'],
         'asset': {key: asset[key] for key in ('name', 'size', 'digest', 'browser_download_url')}})
    print('PASS stable Latest release, remote commit, tag, asset size and SHA-256')
    print(release['html_url'])


if __name__ == '__main__':
    actions = {'deploy-check': lambda: deploy(dry=True), 'deploy': deploy,
               'rollback': lambda: deploy(reverse=True), 'publish': publish}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=actions)
    actions[parser.parse_args().action]()
