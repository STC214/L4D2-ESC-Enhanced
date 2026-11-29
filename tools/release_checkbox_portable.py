"""Stage, verify, and publish the v1.15.5 portable checkbox update."""

import argparse
import difflib
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.parse
import zipfile

from c_menu_consolidation import CFG, MENU, baseline, package as package_c, transform, validate
from c_session_release import copy_verified, safe_target, save
from package_portable_refresh import DLL, EXE, ROOT, VPK, binary, open_bundle, run, sha, sums
from publish_github_release import API, REPO, Github, git
from release_all_v140 import archive, verify_go_test_output
from vpk import read, write

TAG = 'v1.15.5'
BASE = ROOT / 'dist/release_v1.15.4/L4D2_Tools_Portable_v1.15.4.zip'
BASE_SHA = 'f1eb1b7a3d97d9af1a07e765c53e98184b188db29c72c5ce2f2de6e8e9ebcfb2'
WORK = ROOT / 'reports' / ('release_' + TAG)
OUT = ROOT / 'dist' / ('release_' + TAG) / f'L4D2_Tools_Portable_{TAG}.zip'
GAME_PAYLOAD = WORK / 'game'
BUILD_REPORT = WORK / 'native-build.json'
TESTED = {
    VPK: 'd275fb52593f80aad384970df5755b582043540f3c71ca9a563184cb4e281a0a',
    DLL: 'bc80522ca4b24a740073244905c97afdebeb04b877be3ce7bc24e7411593836f',
}


def stage():
    assert sha(BASE.read_bytes()) == BASE_SHA
    files = open_bundle(BASE)
    for p in TESTED:
        binary(WORK / 'baseline' / p, files['game/' + p])
    old = read(WORK / 'baseline' / VPK)
    new = transform(baseline())
    validate(new)
    assert old.keys() == new.keys() and {p for p in old if old[p] != new[p]} == {MENU, CFG}
    for p, data in files.items():
        if p.startswith('game/') and p not in {'game/' + VPK, 'game/' + DLL}:
            binary(WORK / p, data)
    path = GAME_PAYLOAD / VPK
    path.parent.mkdir(parents=True, exist_ok=True)
    write(path, new)
    assert read(path) == new and sha(path.read_bytes()) == TESTED[VPK]
    build = json.loads(BUILD_REPORT.read_text(encoding='utf-8'))
    helper = (WORK / 'native/CSessionDefaults.dll').read_bytes()
    assert build['helper_version'] == '1.3.8' and sha(helper) == build['dll_sha256'] == TESTED[DLL]
    assert (build['flashlight_fov'], build['flashlight_far']) == (114, 1350)
    assert all(row['exit_status'] == 0 for row in build['records'])
    binary(GAME_PAYLOAD / DLL, helper)
    diff = WORK / 'checkbox-update.diff'
    binary(diff, ''.join(''.join(difflib.unified_diff(
        old[p].decode().splitlines(keepends=True), new[p].decode().splitlines(keepends=True),
        'a/' + p, 'b/' + p)) for p in (MENU, CFG)).encode())
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        fixture = Path(folder)
        for p in (MENU, CFG):
            binary(fixture / p, old[p])
        cmd = ['git', '-c', 'core.autocrlf=false', 'apply',
               '--directory=' + fixture.relative_to(ROOT).as_posix(), str(diff)]
        replay = run(cmd, ROOT)
        assert all((fixture / p).read_bytes() == new[p] for p in (MENU, CFG))
        for p in TESTED:
            target = fixture / p
            binary(target, (GAME_PAYLOAD / p).read_bytes())
            copy_verified(WORK / 'baseline' / p, target, sha(files['game/' + p]))
            assert target.read_bytes() == files['game/' + p]
    print('PASS rebuilt C pair equals the locally tested pair; menu/CFG diff replay and exact rollback', flush=True)
    return files, build, [replay]


def package():
    files, build, records = stage()
    after = dict(files)
    for p in TESTED:
        after['game/' + p] = (GAME_PAYLOAD / p).read_bytes()
    go = ROOT / 'native/spray_importer'
    source_pins = (go / 'portable_windows.go').read_text(encoding='utf-8')
    for symbol, path in (('portableCVPKHash', VPK), ('portableCDLLHash', DLL)):
        [pin] = re.findall(rf'^var {symbol} = "([a-f0-9]{{64}})"$', source_pins, re.MULTILINE)
        assert pin == TESTED[path], symbol

    test_env = os.environ | {'GOOS': 'windows', 'GOARCH': 'amd64', 'CGO_ENABLED': '0',
                             'CSP_PORTABLE_TEST_PAYLOAD': str(GAME_PAYLOAD),
                             'GOCACHE': str(ROOT / 'reports/go_cache')}
    # Exercise the same default source pins as the release binary.
    row = run(['go', 'test', '-count=2', '-v', './...'], go, test_env)
    verify_go_test_output(row['stdout'], 113)
    records.append(row)
    print('PASS 113 Go tests in each of two rounds', flush=True)
    records.append(run(['go', 'vet', '-unsafeptr=false', './...'], go, test_env))
    candidate = WORK / EXE
    records.append(run(['go', 'build', '-trimpath', '-ldflags=-H=windowsgui -s -w -buildid=',
                        '-o', str(candidate), '.'], go, test_env))
    after[EXE] = candidate.read_bytes()
    assert all(pin.encode() in after[EXE] for pin in TESTED.values())
    for option, args, filename in (('--verify-icon', [str(go / 'assets/app.ico')], 'icon.json'),
                                    ('--smoke', [], 'win32-smoke.json')):
        target = WORK / filename
        row = run([str(candidate), option, *args, str(target)], WORK)
        row['report'] = json.loads(target.read_text(encoding='utf-8'))
        assert row['report']['status'] == 'PASS'
        records.append(row)
    patch_dir = WORK / 'c-review'
    patch_dir.mkdir(exist_ok=True)
    patch = patch_dir / 'patch.zip'
    reviewed_vpk = patch_dir / VPK.rsplit('/', 1)[-1]
    from c_menu_consolidation import build as build_c
    build_c(output=reviewed_vpk, dll=GAME_PAYLOAD / DLL, bundle=WORK / 'C_session_release.zip',
            patch=patch, diff_path=patch_dir / 'menus.patch', build_report=BUILD_REPORT)
    assert sha(reviewed_vpk.read_bytes()) == TESTED[VPK]
    env = os.environ | {'C_TEST_VPK': str(reviewed_vpk), 'C_TEST_PATCH': str(patch)}
    row = run([os.sys.executable, '-B', '-X', 'utf8', 'tools/test_c.py'], ROOT, env)
    assert 'Ran 50 tests' in row['stderr'] and row['stderr'].rstrip().endswith('OK')
    records.append(row)
    for doc in ('docs/C使用说明.md', 'docs/便携整合包使用说明.md', 'docs/INDEX.md',
                f'docs/releases/{TAG}.md'):
        after[doc] = (ROOT / doc).read_text(encoding='utf-8').encode()
    after['PORTABLE_README.md'] = after['docs/便携整合包使用说明.md']
    for doc in ('INSTALL.md', 'README.md'):
        after[doc] = after[doc].replace(b'v1.15.4', TAG.encode())
    after['evidence/checkbox-defaults.json'] = json.dumps({
        'checkboxes': 17, 'static_labels': True, 'helper_version': '1.3.8', 'defaults': {
            'z_gun_vertical_punch': 0, 'r_flashlight_attach_to_viewmodel': 0, 'r_flashlightmuzzleflash': 0},
        'changed_vpk_members': [MENU, CFG], 'go_test_rounds': 2, 'go_tests_per_round': 113,
        'c_tests': 50, 'verified_rollback': True,
    }, indent=2).encode()
    assert {p for p in files if p.startswith(('game/', 'diagnostics/')) and files[p] != after[p]} == {
        'game/' + VPK, 'game/' + DLL}
    assert all(after[p] == files[p] for p in ('Deploy.cmd', 'Spray_Manager.cmd'))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.candidate.zip')
    archive(tmp, after | {'SHA256SUMS.txt': sums(after)})
    assert open_bundle(tmp) == after
    if OUT.exists():
        assert OUT.read_bytes() == tmp.read_bytes(), 'Existing release archive differs'
        tmp.unlink()
    else:
        tmp.replace(OUT)
    assert open_bundle(OUT) == after and sha(BASE.read_bytes()) == BASE_SHA
    save(WORK / 'verification.json', {'status': 'PASS', 'new_zip_sha256': sha(OUT.read_bytes()),
         'previous_zip_sha256': BASE_SHA, 'pair_sha256': TESTED, 'commands': records,
         'verified_rollback': True, 'changed_members': sorted(p for p in after if files.get(p) != after[p])})
    print('PASS portable ZIP reopened; exact payload checks and original spray assets:', OUT)


def verify():
    proof = json.loads((WORK / 'verification.json').read_text(encoding='utf-8'))
    assert proof['status'] == 'PASS' and proof['verified_rollback'] and proof['pair_sha256'] == TESTED
    assert proof['new_zip_sha256'] == sha(OUT.read_bytes())
    assert all(row['exit_status'] == 0 for row in proof['commands'])
    files = open_bundle(OUT)
    assert all(sha(files['game/' + p]) == digest for p, digest in TESTED.items())
    assert all(digest.encode() in files[EXE] for digest in TESTED.values())
    dist = ROOT / 'dist'
    vpk, bundle = dist / VPK.rsplit('/', 1)[-1], WORK / 'C_session_release.zip'
    with zipfile.ZipFile(bundle) as stream:
        assert stream.testzip() is None
        manifest = json.loads(stream.read('manifest.json'))
        assert manifest['helper_version'] == '1.3.8' and manifest['files'] == TESTED
        assert all(stream.read(p) == files['game/' + p] for p in TESTED)
    return proof, files, vpk, bundle


def export():
    _, files, vpk, bundle = verify()
    dist = ROOT / 'dist'
    binary(vpk, files['game/' + VPK])
    binary(dist / bundle.name, bundle.read_bytes())
    binary(dist / 'SHA256SUMS.txt', sums({p.name: p.read_bytes() for p in (vpk, dist / bundle.name)}))
    print('PASS canonical C VPK/bundle and checksum updated')


def check_local():
    proof, files, vpk, bundle = verify()
    dist = ROOT / 'dist'
    assert vpk.read_bytes() == files['game/' + VPK]
    assert (dist / bundle.name).read_bytes() == bundle.read_bytes()
    assert (dist / 'SHA256SUMS.txt').read_text(encoding='utf-8').encode() == sums({
        p.name: p.read_bytes() for p in (vpk, dist / bundle.name)})
    assert sha(safe_target('vpk').read_bytes()) == TESTED[VPK]
    assert sha(safe_target('helper').read_bytes()) == TESTED[DLL]
    runtime = json.loads((ROOT / 'reports/c_checkbox_defaults/runtime.json').read_text(encoding='utf-8'))
    style = json.loads((ROOT / 'reports/c_checkbox_always_bright/runtime.json').read_text(encoding='utf-8'))
    assert runtime['status'] == style['status'] == 'PASS' and runtime['installed'] == TESTED
    assert len(runtime['maps']) == 2
    assert style['measurements']['label']['mean_abs_delta'] < 2
    print('PASS installed C pair, two in-game map defaults, and visual state evidence match the release lineage')
    return proof


def publish():
    proof = check_local()
    assert not git('status', '--porcelain')
    commit = git('rev-parse', 'HEAD')
    assert git('rev-parse', TAG + '^{commit}') == commit
    api = Github()
    repo = api.request(API)
    assert repo['full_name'].lower() == REPO.lower() and repo['permissions']['push']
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
            'name': f'{TAG} — ESC 勾选框与进图默认',
            'body': (ROOT / f'docs/releases/{TAG}.md').read_text(encoding='utf-8')})
    endpoint = API + '/releases/' + str(release['id'])
    if release['draft'] and not release['assets']:
        upload = release['upload_url'].split('{', 1)[0]
        api.request(upload + '?' + urllib.parse.urlencode({'name': OUT.name}),
                    'POST', OUT.read_bytes(), binary=True)
    def check_asset(release):
        [asset] = release['assets']
        assert asset['name'] == OUT.name and asset['state'] == 'uploaded'
        assert asset['size'] == OUT.stat().st_size and asset['digest'] == 'sha256:' + proof['new_zip_sha256']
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
    print('PASS GitHub Latest, branch, tag, asset byte count and SHA-256:', release['html_url'])


if __name__ == '__main__':
    actions = {'stage': stage, 'package': package, 'export': export, 'check': check_local, 'publish': publish}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=actions)
    actions[parser.parse_args().action]()
