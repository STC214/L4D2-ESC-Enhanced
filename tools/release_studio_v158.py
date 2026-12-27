"""Verify, package, publish or deploy the v1.15.8 Spray Studio UI refresh."""

import argparse
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.parse

from c_session_release import copy_verified, save
from deploy_portable_release import PROD, raw_bundle, snapshot, stopped, target
from package_portable_refresh import DLL, EXE, ROOT, VPK, binary, open_bundle, run, sha, sums
from publish_github_release import API, REPO, Github, git
from release_all_v140 import archive

TAG, PREVIOUS = 'v1.15.8', 'v1.15.7'
BASE_SHA = 'c19f6cbaf700f29deb5a1faf8bd357efea9f599cd2676876aa48dd17febb1a16'
BASE = ROOT / 'dist' / f'release_{PREVIOUS}' / f'L4D2_Tools_Portable_{PREVIOUS}.zip'
OUT = ROOT / 'dist' / f'release_{TAG}' / f'L4D2_Tools_Portable_{TAG}.zip'
WORK = ROOT / 'reports' / f'release_{TAG}'
GO = ROOT / 'native/spray_importer'
REVIEW = ROOT / 'tools/review_studio_ui.py'
LAYOUT_REVIEW = None
EXTRA_INPUTS = ()
EXTRA_GO_TESTS = frozenset()
RELEASE_TITLE = '喷漆工作台界面更新'
PREVIEW = WORK / 'studio-preview.png'
NOTES = f'docs/releases/{TAG}.md'
GUIDE = 'docs/喷漆工具使用说明.md'
PORTABLE = 'docs/便携整合包使用说明.md'
DOCS = (NOTES, GUIDE, PORTABLE, 'docs/C使用说明.md', 'docs/INDEX.md')
UI_CHECKS = ('action_ids_and_captions_verified', 'native_tab_order',
             'minimum_window_and_button_text_fit', 'scrollable_status_preserved_on_slot_change',
             'actions_disabled_during_work_and_restored', 'full_deploy_button_hover_verified',
             'game_path_saved_and_restored', 'animation_timer_completed', 'deploy_plan_completion_routed')


def inputs():
    sources = {p for p in GO.rglob('*') if p.is_file()}
    sources.update(ROOT / x for x in (*DOCS, 'README.md'))
    sources.update({
        REVIEW, ROOT / 'tools/release_studio_v158.py', ROOT / 'tools/deploy_portable_release.py',
        ROOT / 'tools/package_portable_refresh.py', ROOT / 'tools/c_session_release.py',
        ROOT / 'tools/release_all_v140.py', ROOT / 'tools/publish_github_release.py',
    })
    sources.update(EXTRA_INPUTS)
    hashes = {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in sorted(sources)}
    assert sha(BASE.read_bytes()) == BASE_SHA
    hashes[BASE.relative_to(ROOT).as_posix()] = BASE_SHA
    return {'files': hashes, 'sha256': sha(json.dumps(hashes, sort_keys=True).encode())}


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def check_same(source, exe, digest):
    assert source == inputs() and sha(exe.read_bytes()) == digest, 'Candidate or inputs changed during review'


def package():
    source = inputs()
    old = open_bundle(BASE)
    files = dict(old)
    payload = {key: value for key, value in old.items() if key.startswith('game/')}
    assert len(payload) == 84
    WORK.mkdir(parents=True, exist_ok=True)
    exe = WORK / EXE
    with tempfile.TemporaryDirectory(dir=WORK, prefix='audit-') as scratch:
        temp = Path(scratch)
        for key, value in payload.items():
            binary(temp / key, value)
        env = os.environ | {'GOOS': 'windows', 'GOARCH': 'amd64', 'CGO_ENABLED': '0',
                            'CSP_PORTABLE_TEST_PAYLOAD': str(temp / 'game'),
                            'GOCACHE': str(ROOT / 'reports/go_cache')}
        # The verified input manifest supplies provenance independently of the
        # current Git index; committing these exact sources must not alter the PE.
        args = ('go', 'build', '-buildvcs=false', '-trimpath',
                f'-ldflags=-H=windowsgui -s -w -buildid= -X main.portableReleaseVersion={TAG}',
                '-o', str(exe), '.')
        build = [run(['go', 'version'], GO, env), run(args, GO, env)]
        digest = sha(exe.read_bytes())
        check_same(source, exe, digest)
        assert exe.read_bytes() != old[EXE]
        assert all(sha(payload['game/' + key]).encode() in exe.read_bytes() for key in (VPK, DLL))

        # Round 1: source contracts, all package tests (including deployed-file
        # transactions on fixtures) and the linked resource check.
        suite = run(['go', 'test', '-count=1', '-v', './...'], GO, env)
        cases = set(re.findall(r'^--- PASS: (Test[^ /\s]+) \(', suite['stdout'], re.MULTILINE))
        assert len(cases) >= 120 and '--- SKIP:' not in suite['stdout']
        assert ({'TestStudioGeometryBounds', 'TestStudioTextContrast', 'TestFullDeployButtonAmberStates',
                 'TestOneClickUsesCurrentSpraysAndRollsBackCPair'} | EXTRA_GO_TESTS) <= cases
        round1 = [suite, run(['go', 'vet', '-unsafeptr=false', './...'], GO, env)]
        icon_report = WORK / 'icon.json'
        round1.append(run([str(exe), '--verify-icon', str(GO / 'assets/app.ico'), str(icon_report)], temp))
        assert load(icon_report)['status'] == 'PASS' and load(icon_report)['exe_sha256'] == digest
        check_same(source, exe, digest)
        print(f'PASS round 1: {len(cases)} Go tests, vet, linked icons, source and EXE identity', flush=True)

        # Round 2: native baseline/candidate comparison, actual user-flow
        # interactions, and an offscreen (not desktop) illustration.
        round2 = []
        for label, content in (('baseline', old[EXE]), ('candidate', exe.read_bytes())):
            ui = temp / label / EXE
            published_proof = WORK / f'{label}-native.json'
            proof = ui.parent / 'native.json' if LAYOUT_REVIEW is not None else published_proof
            binary(ui, content)
            row = run([str(ui), '--smoke', str(proof)], ui.parent)
            row['report'] = load(proof)
            if proof != published_proof:
                binary(published_proof, proof.read_bytes())
            assert row['report']['status'] == 'PASS'
            assert row['report']['portable_release_version'] == (PREVIOUS if label == 'baseline' else TAG)
            if label == 'candidate':
                assert sha(ui.read_bytes()) == digest and all(row['report'][key] for key in UI_CHECKS)
            round2.append(row)
        layout_evidence = {}
        if LAYOUT_REVIEW is not None:
            layout = WORK / 'layout-review.json'
            round2.append(run(['python', str(LAYOUT_REVIEW), str(temp / 'baseline'),
                               str(temp / 'candidate'), str(layout)], temp, env))
            layout_evidence = load(layout)
            assert layout_evidence['status'] == 'PASS'
            assert layout_evidence['baseline']['exe_sha256'] == sha(old[EXE])
            assert layout_evidence['candidate']['exe_sha256'] == digest
        ui = temp / 'user-flow' / EXE
        binary(ui, exe.read_bytes())
        flow = WORK / 'user-workflows.json'
        round2.append(run(['python', str(REVIEW), str(ui.parent), str(flow)], temp, env))
        assert load(flow)['status'] == 'PASS' and sha(ui.read_bytes()) == digest
        round2.append(run([str(exe), '--studio-preview', str(PREVIEW)], temp))
        assert PREVIEW.read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
        check_same(source, exe, digest)
        print('PASS round 2: baseline and candidate native smoke, user-workflow replay and render', flush=True)

    for doc in DOCS:
        files[doc] = (ROOT / doc).read_bytes()
    files['PORTABLE_README.md'] = files[PORTABLE]
    files['使用说明.md'] = files[GUIDE].replace(
        '(便携整合包使用说明.md)'.encode(), b'(PORTABLE_README.md)').replace(
        '(喷漆导入工具.md)'.encode(), '(docs/喷漆导入工具.md)'.encode())
    for doc in ('INSTALL.md', 'README.md'):
        files[doc] = files[NOTES] + '\n[便携使用说明](PORTABLE_README.md)\n'.encode()
    files[EXE] = exe.read_bytes()
    files[f'images/studio-{TAG}.png'] = PREVIEW.read_bytes()
    files[f'evidence/studio-{TAG}.json'] = (json.dumps({
        'version': TAG, 'exe_sha256': digest, 'source_sha256': source['sha256'],
        'go_tests': len(cases), 'native': load(WORK / 'candidate-native.json'),
        'user_workflows': [row['scenario'] for row in load(flow)['scenarios']],
        'unchanged_game_payload_files': len(payload), 'actual_game_launched': False,
        **({'layout_review': layout_evidence} if layout_evidence else {}),
    }, ensure_ascii=False, indent=2) + '\n').encode()
    assert {k: v for k, v in files.items() if k.startswith('game/')} == payload
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT.parent, prefix='verify-') as temp:
        candidate = Path(temp) / OUT.name
        archive(candidate, files | {'SHA256SUMS.txt': sums(files)})
        assert open_bundle(candidate) == files
        if OUT.exists():
            assert OUT.read_bytes() == candidate.read_bytes(), 'Release asset already exists with different bytes'
        else:
            candidate.replace(OUT)
    assert open_bundle(OUT) == files
    save(WORK / 'verification.json', {
        'status': 'PASS', 'baseline_zip_sha256': BASE_SHA, 'exe_sha256': digest,
        'zip_sha256': sha(OUT.read_bytes()), 'source': source, 'build': build,
        'rounds': [{'source_sha256': source['sha256'], 'exe_sha256': digest, 'commands': rows}
                   for rows in (round1, round2)],
        'changes': sorted(key for key in files if files[key] != old.get(key)),
        'go_tests': len(cases), 'real_game_launched': False,
    })
    print('PASS intact portable bundle:', OUT, flush=True)


def verify():
    proof = load(WORK / 'verification.json')
    assert proof['status'] == 'PASS'
    check_same(proof['source'], WORK / EXE, proof['exe_sha256'])
    assert sha(OUT.read_bytes()) == proof['zip_sha256']
    assert len(proof['rounds']) == 2 and all(
        row['exe_sha256'] == proof['exe_sha256'] and row['source_sha256'] == proof['source']['sha256']
        and row['commands'] and all(command['exit_status'] == 0 for command in row['commands'])
        for row in proof['rounds'])
    old, new = raw_bundle(BASE), raw_bundle(OUT)
    assert sha(new[EXE]) == proof['exe_sha256']
    assert old.keys() <= new.keys()
    assert {k: v for k, v in old.items() if k.startswith('game/')} == {
        k: v for k, v in new.items() if k.startswith('game/')}
    return proof, old, new


def hashes(files):
    return {k: sha(v) for k, v in files.items()}


def switch(root, before, after, *, production=False):
    keys = before.keys() | after.keys()
    paths = {key: target(root, key) for key in keys}
    data = root / 'CSP_Spray_Data'
    assert data.is_dir() and not data.is_symlink() and not data.is_junction()
    identity = data.stat().st_dev, data.stat().st_ino
    digest_before, digest_after = hashes(before), hashes(after)
    snapshot_tree = lambda: {k: snapshot(path) for k, path in paths.items()}
    expectations = lambda items: {k: items.get(k) for k in paths}
    if production:
        assert root == PROD
        stopped()
    actual = snapshot_tree()
    if actual == expectations(digest_after):
        return []
    differences = [k for k in keys if actual[k] != digest_before.get(k)]
    if differences:
        raise ValueError(f'Unexpected files under {root}: {sorted(differences)}')
    changed = sorted((k for k in keys if before.get(k) != after.get(k)), key=lambda k: (k == EXE, k))
    storage = {}
    for label, contents in (('before', before), ('after', after)):
        storage[label] = {}
        for key in changed:
            if key in contents:
                name = WORK / 'rollback-files' / sha(contents[key]) / key
                if name.exists():
                    assert name.read_bytes() == contents[key]
                else:
                    binary(name, contents[key])
                storage[label][key] = name

    def apply(key, material, expected):
        path = target(root, key)
        if expected is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            assert target(root, key) == path
            copy_verified(storage[material][key], path, expected)

    applied = []
    try:
        for key in changed:
            if production:
                stopped()
            assert snapshot(target(root, key)) == actual[key], f'File changed during promotion: {paths[key]}'
            try:
                apply(key, 'after', digest_after.get(key))
            finally:
                if snapshot(paths[key]) == digest_after.get(key):
                    applied.append(key)
        assert snapshot_tree() == expectations(digest_after)
        assert identity == (data.stat().st_dev, data.stat().st_ino)
    except BaseException:
        for key in reversed(applied):
            if snapshot(target(root, key)) == digest_after.get(key):
                apply(key, 'before', digest_before.get(key))
        raise
    return applied


def fixture(old, new):
    with tempfile.TemporaryDirectory(dir=WORK, prefix='roll-back-') as directory:
        root = Path(directory)
        for key, content in old.items():
            binary(root / key, content)
        sentinel = root / 'CSP_Spray_Data/user-file'
        binary(sentinel, b'private user data')
        assert switch(root, old, new) and not switch(root, old, new)
        assert switch(root, new, old) and not switch(root, new, old)
        assert sentinel.read_bytes() == b'private user data'
        assert all((root / key).read_bytes() == value for key, value in old.items())
        assert all(not (root / key).exists() for key in new.keys() - old.keys())
    print('PASS fixture: deploy, idempotence, rollback, unchanged user data', flush=True)


def production(reverse=False):
    _, old, new = verify()
    fixture(old, new)
    for key in sorted(old.keys() | new.keys()):
        if old.get(key) != new.get(key):
            print('TARGET', target(PROD, key), flush=True)
    if reverse:
        old, new = new, old
    applied = switch(PROD, old, new, production=True)
    result = WORK / ('production-rollback.json' if reverse else 'production.json')
    save(result, {'status': 'PASS', 'target': str(PROD), 'changed': applied,
                  'exe_sha256': snapshot(PROD / EXE), 'rollback_fixture_replayed': True,
                  'user_data_directory_preserved': True})
    assert load(result)['exe_sha256'] == sha(new[EXE])
    print('PASS production readback:', result, flush=True)


def preflight():
    _, old, new = verify()
    fixture(old, new)
    stopped()
    assert {k: snapshot(target(PROD, k)) for k in old.keys() | new.keys()} == {
        k: sha(old[k]) if k in old else None for k in old.keys() | new.keys()}
    print(f'PASS production matches the immutable {PREVIOUS} baseline; no production writes', flush=True)


def publish():
    proof, _, _ = verify()
    commit = git('rev-parse', 'HEAD')
    assert not git('status', '--porcelain') and git('rev-parse', TAG + '^{commit}') == commit
    api = Github()
    repo = api.request(API)
    assert repo['full_name'].lower() == REPO.lower() and repo['permissions']['push']
    assert api.request(API + '/git/ref/heads/main')['object']['sha'] == commit
    remote = api.request(API + '/git/ref/tags/' + TAG)['object']
    if remote['type'] == 'tag':
        remote = api.request(API + '/git/tags/' + remote['sha'])['object']
    assert remote['type'] == 'commit' and remote['sha'] == commit
    url = API + '/releases/tags/' + TAG
    release = api.request(url, missing=True)
    if release is None:
        release = next((r for r in api.request(API + '/releases?per_page=100') if r['tag_name'] == TAG), None)
    if release is None:
        release = api.request(API + '/releases', 'POST', {
            'tag_name': TAG, 'target_commitish': commit, 'draft': True, 'prerelease': False,
            'name': f'{TAG} — {RELEASE_TITLE}', 'body': (ROOT / NOTES).read_text(encoding='utf-8')})
    endpoint = API + '/releases/' + str(release['id'])
    if release['draft'] and not release['assets']:
        upload = release['upload_url'].split('{', 1)[0]
        api.request(upload + '?' + urllib.parse.urlencode({'name': OUT.name}),
                    'POST', OUT.read_bytes(), binary=True)

    def checked_asset(row):
        asset, = row['assets']
        assert asset['name'] == OUT.name and asset['state'] == 'uploaded'
        assert asset['size'] == OUT.stat().st_size and asset['digest'] == 'sha256:' + proof['zip_sha256']
        return asset

    release = api.request(endpoint)
    checked_asset(release)
    if release['draft']:
        api.request(endpoint, 'PATCH', {'draft': False, 'prerelease': False, 'make_latest': 'true'})
    release = api.request(url)
    assert not release['draft'] and not release['prerelease']
    assert api.request(API + '/releases/latest')['tag_name'] == TAG
    asset = checked_asset(release)
    save(WORK / 'published.json', {'commit': commit, 'url': release['html_url'], 'asset': {
        field: asset[field] for field in ('name', 'size', 'digest', 'browser_download_url')}})
    print('PASS published stable GitHub release and attachment SHA-256:', release['html_url'], flush=True)


if __name__ == '__main__':
    actions = {'package': package, 'preflight': preflight, 'publish': publish,
               'deploy': production, 'rollback': lambda: production(reverse=True)}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=actions)
    actions[parser.parse_args().action]()
