"""Build the v1.15.4 portable refresh, preserving the original numbered spray payload."""

import argparse
import difflib
import json
import os
from pathlib import Path
import re
import tempfile

from c_flashlight_assets import SHADER, payload
from c_menu_consolidation import CFG, FLASHLIGHT_FAR, FLASHLIGHT_FOV, package as package_c, validate
from c_session_release import copy_verified, save
from package_portable_refresh import DLL, EXE, ROOT, VPK, binary, open_bundle, run, sha, sums
from release_all_v140 import archive, verify_go_test_output
from vpk import read, write

TAG = 'v1.15.4'
WORK = ROOT / 'reports' / ('release_' + TAG)
BASE = ROOT / 'dist/release_v1.15.3/L4D2_Tools_Portable_v1.15.3.zip'
BASE_SHA = '095042bcda7444f270a52c32d7a95f1109cce38a607268abe1932bb3648f00ea'
OUT = ROOT / 'dist' / ('release_' + TAG) / f'L4D2_Tools_Portable_{TAG}.zip'
PAYLOAD = WORK / 'payload/game'
PREVIEW_VPK = 'c2afc17e125effd572185b53629a4f1da38b298851538ebef6941817fefde74b'


def stage():
    assert (FLASHLIGHT_FOV, FLASHLIGHT_FAR) == ('114', '1350')
    assert sha(BASE.read_bytes()) == BASE_SHA
    files = open_bundle(BASE)
    original = WORK / 'baseline' / VPK
    binary(original, files['game/' + VPK])
    binary(WORK / 'baseline' / DLL, files['game/' + DLL])
    before = read(original)
    members = dict(before)
    for field, old, new in (('fov', '100', FLASHLIGHT_FOV), ('far', '3000', FLASHLIGHT_FAR)):
        prefix = f'r_flashlight{field} '
        line = (prefix + old + '\n').encode()
        assert members[CFG].count(line) == 1
        members[CFG] = members[CFG].replace(line, (prefix + new + '\n').encode())
    members.update(payload())
    validate(members)
    assert before.keys() == members.keys()
    assert {p for p in before if before[p] != members[p]} == {CFG, SHADER}
    for path, data in files.items():
        if path.startswith('game/') and path != 'game/' + VPK:
            binary(WORK / 'payload' / path, data)
    vpk = PAYLOAD / VPK
    vpk.parent.mkdir(parents=True, exist_ok=True)
    write(vpk, members)
    assert read(vpk) == members and sha(vpk.read_bytes()) == PREVIEW_VPK
    build = json.loads((WORK / 'native-build.json').read_text(encoding='utf-8'))
    assert build['flashlight_fov'] == 114 and build['helper_version'] == '1.3.6'
    helper = (WORK / 'native/CSessionDefaults.dll').read_bytes()
    assert sha(helper) == build['dll_sha256']
    binary(PAYLOAD / DLL, helper)
    diff = ''.join(difflib.unified_diff(before[CFG].decode().splitlines(keepends=True),
                                       members[CFG].decode().splitlines(keepends=True),
                                       'a/' + CFG, 'b/' + CFG))
    binary(WORK / 'flashlight-defaults.diff', diff.encode())
    records = []
    with tempfile.TemporaryDirectory(dir=WORK) as temp:
        fixture = Path(temp)
        binary(fixture / CFG, before[CFG])
        records.append(run(['git', '-c', 'core.autocrlf=false', 'apply',
                            '--directory=' + fixture.relative_to(ROOT).as_posix(),
                            str(WORK / 'flashlight-defaults.diff')], ROOT))
        assert (fixture / CFG).read_bytes() == members[CFG]
        for p in (VPK, DLL):
            binary(fixture / p, (PAYLOAD / p).read_bytes())
            copy_verified(WORK / 'baseline' / p, fixture / p, sha(files['game/' + p]))
            assert (fixture / p).read_bytes() == files['game/' + p]
    print('PASS VPK equals tested preview; only CFG/shader changed; diff replay and paired baseline rollback verified', flush=True)
    return files, build, records


def package():
    files, build, records = stage()
    after = dict(files)
    for p in (VPK, DLL):
        after['game/' + p] = (PAYLOAD / p).read_bytes()
    go = ROOT / 'native/spray_importer'
    source_pins = (go / 'portable_windows.go').read_text(encoding='utf-8')
    for symbol, path in (('portableCVPKHash', VPK), ('portableCDLLHash', DLL)):
        [pin] = re.findall(rf'^var {symbol} = "([a-f0-9]{{64}})"$', source_pins, re.MULTILINE)
        assert pin == sha(after['game/' + path]), symbol
    candidate = WORK / EXE
    env = os.environ | {'GOOS': 'windows', 'GOARCH': 'amd64', 'CGO_ENABLED': '0',
                        'CSP_PORTABLE_TEST_PAYLOAD': str(PAYLOAD),
                        'GOCACHE': str(ROOT / 'reports/go_cache')}
    for binary_name in ('local_cvars_test.exe', 'leaf_split_test.exe'):
        records.append(run([str(WORK / 'native' / binary_name)], ROOT))
    def pins(pkg):
        return f'-X {pkg}.portableCVPKHash={sha(after["game/" + VPK])} -X {pkg}.portableCDLLHash={sha(after["game/" + DLL])}'

    row = run(['go', 'test', '-count=2', '-v', '-ldflags=' + pins('l4d2esc/sprayimporter'), './...'], go, env)
    verify_go_test_output(row['stdout'], 113)
    records.append(row)
    print('PASS 113 Go tests, two complete rounds', flush=True)
    records.append(run(['go', 'vet', '-unsafeptr=false', './...'], go, env))
    records.append(run(['go', 'build', '-trimpath', '-ldflags=-H=windowsgui -s -w -buildid= ' + pins('main'),
                        '-o', str(candidate), '.'], go, env))
    after[EXE] = candidate.read_bytes()
    assert all(sha(after['game/' + p]).encode() in after[EXE] for p in (VPK, DLL))
    for option, inputs, name in (('--verify-icon', [str(go / 'assets/app.ico')], 'icon.json'),
                                 ('--smoke', [], 'win32-smoke.json')):
        report = WORK / name
        row = run([str(candidate), option, *inputs, str(report)], WORK)
        row['report'] = json.loads(report.read_text(encoding='utf-8'))
        assert row['report']['status'] == 'PASS'
        records.append(row)
    for doc in ('docs/C使用说明.md', 'docs/便携整合包使用说明.md', 'docs/INDEX.md',
                'docs/releases/v1.15.3.md', f'docs/releases/{TAG}.md'):
        after[doc] = (ROOT / doc).read_text(encoding='utf-8').encode()
    after['PORTABLE_README.md'] = after['docs/便携整合包使用说明.md']
    for doc in ('INSTALL.md', 'README.md'):
        after[doc] = (f'# {TAG} 便携版\n\n'
                      '完整解压后用 `Deploy.cmd` 安装 C＋数字喷漆，或用 `Spray_Manager.cmd` 管理个人喷漆。\n'
                      '已有个人喷漆、只需升级 C 时，请按 [便携部署说明](PORTABLE_README.md) 仅替换 C VPK 和配套 DLL。\n'
                      f'详见 [发布说明](docs/releases/{TAG}.md)。\n').encode()
    after['evidence/flashlight-leaf.json'] = json.dumps({
        'helper_version': build['helper_version'], 'fov': 114, 'far': 1350,
        'changed_vpk_members': [CFG, SHADER], 'known_engine_build': 26770911,
        'portable_go_test_rounds': 2, 'portable_go_tests_per_round': 113,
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
    save(WORK / 'verification.json', {
        'baseline_zip_sha256': BASE_SHA, 'new_zip_sha256': sha(OUT.read_bytes()),
        'native_build': build, 'commands': records, 'verified_rollback': True,
        'changed_vpk_members': [CFG, SHADER], 'changed_zip_members': sorted(
            p for p in after if p not in files or files[p] != after[p])})
    print('PASS portable ZIP CRC, manifests, original spray assets, EXE and checksum:', OUT)


def export_c_pair():
    files = open_bundle(OUT)
    payload_files = {p: files['game/' + p] for p in (VPK, DLL)}
    for p, data in payload_files.items():
        assert (PAYLOAD / p).read_bytes() == data
    dist = ROOT / 'dist'
    standalone = dist / VPK.rsplit('/', 1)[-1]
    bundle = dist / 'C_session_release.zip'
    staged_bundle = WORK / bundle.name
    package_c(PAYLOAD / VPK, PAYLOAD / DLL, staged_bundle, WORK / 'native-build.json')
    assert open_c_pair(staged_bundle) == payload_files
    binary(standalone, payload_files[VPK])
    binary(bundle, staged_bundle.read_bytes())
    binary(dist / 'SHA256SUMS.txt', sums({
        standalone.name: payload_files[VPK], bundle.name: staged_bundle.read_bytes()}))
    print('PASS canonical dist VPK and paired bundle match the portable ZIP')


def open_c_pair(bundle):
    import zipfile
    with zipfile.ZipFile(bundle) as stream:
        assert stream.testzip() is None and len(stream.namelist()) == 3
        manifest = json.loads(stream.read('manifest.json'))
        assert (manifest['helper_version'], manifest['flashlight_far']) == ('1.3.6', 1350)
        matched = {p: stream.read(p) for p in (VPK, DLL)}
        assert manifest['files'] == {p: sha(data) for p, data in matched.items()}
        return matched


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    actions = {'stage': stage, 'package': package, 'export-c-pair': export_c_pair}
    parser.add_argument('action', choices=actions)
    actions[parser.parse_args().action]()
