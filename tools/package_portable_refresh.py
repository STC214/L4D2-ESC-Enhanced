"""Build a local portable refresh from the immutable v1.15.2 archive."""

import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

from c_menu_consolidation import CFG, FLASHLIGHT_FOV, validate
from c_session_release import GAME, copy_verified, save
from release_all_v140 import archive
from release_paths import C_FILENAME, ROOT
from vpk import read, write

WORK = ROOT / 'reports/portable_fov100'
BASE = ROOT / 'dist/release_v1.15.2/L4D2_Tools_Portable_v1.15.2.zip'
BASE_HASH = '9a44f19bf47eb13a521a8d4302d1332666094e199c8f75713c52e1d26965b6f8'
OUT = ROOT / 'dist/release_v1.15.3/L4D2_Tools_Portable_v1.15.3.zip'
VPK = 'left4dead2/addons/' + C_FILENAME
DLL = 'bin/neko/plugins/CSessionDefaults.dll'
EXE = 'CSP_Spray_Manager.exe'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def binary(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    assert path.read_bytes() == data


def open_bundle(path):
    with zipfile.ZipFile(path) as stream:
        assert len(stream.namelist()) == len(set(stream.namelist()))
        assert stream.testzip() is None
        files = {member: stream.read(member) for member in stream.namelist()}
    manifest = json.loads(files.pop('manifest.json'))
    assert manifest['files'] == {key: sha(data) for key, data in files.items()}
    checksums = files.pop('SHA256SUMS.txt')
    assert checksums == sums(files)
    return files


def sums(files):
    return ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(files.items())).encode()


def stage():
    assert FLASHLIGHT_FOV == '100'
    assert sha(BASE.read_bytes()) == BASE_HASH
    files = open_bundle(BASE)
    original = WORK / 'baseline' / C_FILENAME
    binary(original, files['game/' + VPK])
    members = read(original)
    before = members[CFG]
    assert before.count(b'r_flashlightfov 114\n') == 1
    members[CFG] = before.replace(b'r_flashlightfov 114\n', b'r_flashlightfov 100\n')
    validate(members)
    for path, data in files.items():
        if path.startswith('game/') and path != 'game/' + VPK:
            binary(WORK / 'payload' / path, data)
    vpk = WORK / 'payload/game' / VPK
    vpk.parent.mkdir(parents=True, exist_ok=True)
    write(vpk, members)
    assert read(vpk) == members
    build = json.loads((WORK / 'native-build.json').read_text(encoding='utf-8'))
    assert build['flashlight_fov'] == 100 and build['helper_version'] == '1.3.3'
    helper = (WORK / 'native/CSessionDefaults.dll').read_bytes()
    assert sha(helper) == build['dll_sha256']
    binary(WORK / 'payload/game' / DLL, helper)
    binary(WORK / 'rollback_114' / VPK, files['game/' + VPK])
    old_helper = (ROOT / 'reports/c_build26770911/CSessionDefaults.dll').read_bytes()
    assert sha(old_helper) == '3c552dac0f39bd670d4c9bd2b1b4c1a14ce16d9308e57d8b7ce7839dab979e7f'
    binary(WORK / 'rollback_114' / DLL, old_helper)
    print('PASS staged VPK/DLL with matching FOV 100; kept compatible FOV 114 rollback pair')
    return files, build


def refresh_docs(files):
    portable_doc = 'docs/便携整合包使用说明.md'
    c_doc = 'docs/C使用说明.md'
    for name in ('PORTABLE_README.md', portable_doc):
        text = files[name].decode('utf-8').replace('v1.15.2', 'v1.15.3')
        files[name] = text.replace('只需下载', '使用本地包').encode()
    text = files[c_doc].decode('utf-8')
    text = text.replace('整包 1.3.2／DLL 1.3.1', '便携版 v1.15.3／DLL 1.3.3')
    text = text.replace('配套 DLL 沿用 1.3.1', '配套 DLL 1.3.3 适配 Steam Build 26770911')
    text = text.replace('**1.3.1**', '**1.3.3**').replace('配套 DLL 1.3.1；', '配套 DLL 1.3.3；')
    text = text.replace('114', '100')
    start = text.index('进入 [v1.15.2')
    end = text.index('\n', start)
    text = text[:start] + ('本地使用 **`L4D2_Tools_Portable_v1.15.3.zip`**。整包可双击根目录 '
                            '`Deploy.cmd`；只更新 C 时，请在退出游戏后配对复制下面两个文件。') + text[end:]
    files[c_doc] = text.encode()
    release_readme = ('# v1.15.3 本地便携版\n\n'
                      '- 进图手电光圈默认值改为 **100**，滑条仍为 50–200；手动值在当前地图内保留。\n'
                      '- C VPK 与配套 DLL **1.3.3** 成套更新，保留 Steam Build 26770911 兼容。\n'
                      '- Spray Studio 1.12.1 的喷漆功能不变；根目录 EXE 已重建，校验本版 C 配套文件。\n'
                      '- 只更新 C：退出游戏后，按 `game/` 相对目录替换 C VPK 和 CSessionDefaults.dll。'
                      '不要为更新光圈而覆盖自己的喷漆。\n'
                      '- 装完整数字喷漆底板才使用 `Deploy.cmd`；管理个人喷漆用 `Spray_Manager.cmd`。\n'
                      '- 旧版验收资料保留作历史参考；本版构建验收见 `evidence/portable-fov100.json`。\n\n'
                      '详细步骤见 [便携部署说明](PORTABLE_README.md)。运行前请完整解压。\n')
    files['INSTALL.md'] = release_readme.encode()
    files['README.md'] = release_readme.encode()


def run(command, cwd, env=None):
    proc = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=600)
    if proc.returncode:
        lines = proc.stdout.splitlines()
        print('\n'.join(line for line in lines if 'FAIL' in line or '_test.go:' in line))
        print('\n'.join(lines[-12:]))
        print(proc.stderr, end='')
        proc.check_returncode()
    return dict(command=list(map(str, command)), cwd=str(cwd), stdout=proc.stdout,
                stderr=proc.stderr, exit_status=proc.returncode)


def rollback_pair(root):
    # This tool only replays rollback under its workspace fixture, never the game.
    assert root.resolve().is_relative_to(WORK.resolve())
    for relative in (VPK, DLL):
        source = WORK / 'rollback_114' / relative
        target = root / relative
        assert target.resolve().is_relative_to(root.resolve())
        assert target.read_bytes() == (WORK / 'payload/game' / relative).read_bytes()
        copy_verified(source, target, sha(source.read_bytes()))


def test_rollback():
    with tempfile.TemporaryDirectory(dir=WORK) as temp:
        root = Path(temp)
        for relative in (VPK, DLL):
            binary(root / relative, (WORK / 'payload/game' / relative).read_bytes())
        rollback_pair(root)
        assert all((root / p).read_bytes() == (WORK / 'rollback_114' / p).read_bytes() for p in (VPK, DLL))
        vpk = read(root / VPK)
        assert b'r_flashlightfov 114\n' in vpk[CFG]
    print('PASS rollback replay restored the compatible 114 VPK/DLL pair byte-for-byte')


def record_patch():
    old = read(WORK / 'baseline' / C_FILENAME)[CFG]
    new = read(WORK / 'payload/game' / VPK)[CFG]
    lines = difflib.unified_diff(old.decode().splitlines(keepends=True),
                                 new.decode().splitlines(keepends=True),
                                 fromfile='a/' + CFG, tofile='b/' + CFG)
    patch = WORK / 'fov-default.diff'
    binary(patch, ''.join(lines).encode())
    with tempfile.TemporaryDirectory(dir=WORK) as temp:
        root = Path(temp)
        binary(root / CFG, old)
        prefix = root.relative_to(ROOT).as_posix()
        result = run(['git', '-c', 'core.autocrlf=false', 'apply', '--directory=' + prefix, str(patch)], ROOT)
        assert (root / CFG).read_bytes() == new, result
    return result


def package():
    files, build = stage()
    before = dict(files)
    records = []
    native = WORK / 'native/local_cvars_test.exe'
    baseline_test = ROOT / 'dist/c_session_helper/local_cvars_test.exe'
    for executable, fov in ((baseline_test, 114), (native, 100)):
        row = run([str(executable)], ROOT)
        assert f'map entry FOV {fov} without ESC' in row['stdout']
        records.append(row)

    go = ROOT / 'native/spray_importer'
    candidate = WORK / EXE
    env = os.environ | {'GOOS': 'windows', 'GOARCH': 'amd64', 'CGO_ENABLED': '0',
                        'CSP_PORTABLE_TEST_PAYLOAD': str(WORK / 'payload/game'),
                        'GOCACHE': str(ROOT / 'reports/go_cache')}
    vpk = (WORK / 'payload/game' / VPK).read_bytes()
    dll = (WORK / 'payload/game' / DLL).read_bytes()
    def pins(pkg):
        return f'-X {pkg}.portableCVPKHash={sha(vpk)} -X {pkg}.portableCDLLHash={sha(dll)}'

    # A Go test binary links package main by its module import path.
    row = run(['go', 'test', '-count=1', '-v', '-ldflags=' + pins('l4d2esc/sprayimporter'), './...'], go, env)
    passed = re.findall(r'^--- PASS: (Test[^ /\s]+) \(', row['stdout'], re.MULTILINE)
    assert len(set(passed)) == len(passed) == 113 and '--- SKIP:' not in row['stdout']
    records.append(row)
    print('PASS 113 Go tests, including portable install and exact rollback', flush=True)
    records.append(run(['go', 'vet', '-unsafeptr=false', './...'], go, env))
    records.append(run(['go', 'build', '-trimpath', '-ldflags=-H=windowsgui -s -w -buildid= ' + pins('main'),
                        '-o', str(candidate), '.'], go, env))
    exe = candidate.read_bytes()
    assert sha(vpk).encode() in exe and sha(dll).encode() in exe
    for option, inputs, name in (('--verify-icon', [str(go / 'assets/app.ico')], 'icon.json'),
                                 ('--smoke', [], 'win32-smoke.json')):
        report = WORK / name
        row = run([str(candidate), option, *inputs, str(report)], WORK)
        row['report'] = json.loads(report.read_text(encoding='utf-8'))
        assert row['report']['status'] == 'PASS', row
        records.append(row)
    test_rollback()

    files.update({'game/' + VPK: vpk, 'game/' + DLL: dll, EXE: exe})
    old_members = read(WORK / 'baseline' / C_FILENAME)
    after_members = read(WORK / 'payload/game' / VPK)
    assert old_members.keys() == after_members.keys()
    assert {key for key in old_members if old_members[key] != after_members[key]} == {CFG}
    files.update({'evidence/portable-fov100.json': json.dumps({
        'baseline_fov': 114, 'new_fov': 100, 'game_build': '26770911',
        'helper_version': build['helper_version'], 'native_checks': 'PASS',
        'go_checks': '113 tests; portable install and exact rollback on fixture',
        'changed_vpk_member': CFG, 'real_game_deployment': False}, indent=2).encode()})
    refresh_docs(files)
    changed = {key for key in before if before[key] != files[key]}
    assert changed == {'game/' + VPK, 'game/' + DLL, EXE, 'INSTALL.md', 'README.md', 'PORTABLE_README.md',
                       'docs/便携整合包使用说明.md', 'docs/C使用说明.md'}
    files['SHA256SUMS.txt'] = sums(files)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    archive(OUT, files)
    reopened = open_bundle(OUT)
    assert {key: val for key, val in files.items() if key != 'SHA256SUMS.txt'} == reopened
    assert sha(BASE.read_bytes()) == BASE_HASH
    assert (GAME / VPK).read_bytes() == before['game/' + VPK]
    assert (GAME / DLL).read_bytes() == (WORK / 'rollback_114' / DLL).read_bytes()
    records.append(record_patch())
    report = {'baseline_zip_sha256': BASE_HASH, 'new_zip_sha256': sha(OUT.read_bytes()),
              'native_build': build, 'commands': records, 'changed_members': sorted(changed),
              'changed_vpk_member': CFG, 'verified_rollback': True, 'installed_game_pair_untouched': True}
    save(WORK / 'verification.json', report)
    print('PASS final ZIP reopened and all member hashes verified:', OUT)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    actions = {'stage': stage, 'package': package, 'rollback-check': test_rollback, 'patch-check': record_patch}
    parser.add_argument('action', choices=actions)
    actions[parser.parse_args().action]()
