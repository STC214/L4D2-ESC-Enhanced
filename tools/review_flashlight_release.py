"""Read-only code/packaging and runtime-log checks for the v1.15.4 release."""

import argparse
import ctypes
import json
import re
import time

from c_session_release import GAME, safe_target, save
from deploy_flashlight_release import staged
from package_flashlight_release import BASE, OUT, PAYLOAD, ROOT, WORK, open_c_pair
from package_portable_refresh import DLL, EXE, VPK, open_bundle, sha, sums


def installed():
    _, expected = staged()
    assert sha(safe_target('vpk').read_bytes()) == expected[VPK]
    assert sha(safe_target('helper').read_bytes()) == expected[DLL]
    return expected


def runtime(pid):
    import psutil
    process = psutil.Process(pid)
    args = process.cmdline()
    assert process.exe().casefold() == str(GAME / 'left4dead2.exe').casefold()
    assert {'-windowed', 'c1m1_hotel'} <= set(args)
    assert not {'-c_flashlight_leaf_test', '-c_no_flashlight_leaf_fix', '-noborder'} & set(args)
    expected = installed()
    helper = str(safe_target('helper')).casefold()
    assert any(entry.path.casefold() == helper for entry in process.memory_maps())
    uptime = ctypes.windll.kernel32.GetTickCount64
    uptime.restype = ctypes.c_ulonglong
    latest = uptime()
    earliest = latest - round((time.time() - process.create_time()) * 1000) - 3000
    matching = []
    for line in (GAME / 'CSessionDefaults.log').read_text(encoding='utf-8', errors='replace').splitlines():
        fields = re.fullmatch(r'\[(\d+)\] (.*)', line)
        if fields and earliest <= int(fields[1]) <= latest:
            matching.append(fields[2])
    markers = ('ENGINE_VERIFIED:', 'CHECKBOX_READY:', 'FLASHLIGHT_LEAF_READY:',
               'FLASHLIGHT_LEAF_ACTIVE:', 'FLASHLIGHT_LEAF_SPLIT:',
               'DEFAULT_VERIFIED: r_flashlightconstant requested=1 actual=1;',
               'DEFAULT_VERIFIED: r_flashlightfar requested=1350 actual=1350;',
               'DEFAULT_VERIFIED: r_flashlightfov requested=114 actual=114;')
    rows = []
    for marker in markers:
        rows.append(next(line for line in matching if line.startswith(marker)))
    assert not any(line.startswith(('DISABLED:', 'FLASHLIGHT_LEAF_DISABLED:', 'FLASHLIGHT_LEAF_FALLBACK:'))
                   for line in matching)
    match = re.fullmatch(r'FLASHLIGHT_LEAF_SPLIT: queries=(\d+) leaves=(\d+)', rows[4])
    assert match is not None and 3 <= int(match[1]) <= 63 and 1024 < int(match[2]) <= 16384
    save(WORK / 'runtime.json', {'status': 'PASS', 'pid': pid, 'argv': args, 'observed': rows,
                                'helper_sha256': expected[DLL], 'vpk_sha256': expected[VPK],
                                'scope': 'local native logs; no new visual assessment'})
    print('\n'.join(rows))


def review():
    first = json.loads((WORK / 'native-build.json').read_text(encoding='utf-8'))
    repeat = json.loads((WORK / 'native-review.json').read_text(encoding='utf-8'))
    final = json.loads((WORK / 'final-native/native-review.json').read_text(encoding='utf-8'))
    builds = (first, repeat, final)
    assert len({build['dll_sha256'] for build in builds}) == 1
    assert all(sha((WORK / root / 'CSessionDefaults.dll').read_bytes()) == final['dll_sha256']
               for root in ('native', 'native-review', 'final-native/native'))
    assert all(row['exit_status'] == 0 for build in builds for row in build['records'])
    assert any('bounded/atomic fallback' in row['stdout'] for row in final['records'])
    baseline = open_bundle(BASE)
    before = open_bundle(WORK / 'first-review.zip')
    after = open_bundle(OUT)
    assert before.keys() == after.keys()
    assert {p for p in baseline if p.startswith(('game/', 'diagnostics/')) and baseline[p] != after[p]} == {
        'game/' + VPK, 'game/' + DLL}
    assert all(before[p] == after[p] for p in after if p != EXE)
    assert all((PAYLOAD / p).read_bytes() == after['game/' + p] for p in (VPK, DLL))
    assert after[EXE] == (WORK / EXE).read_bytes()
    dist = ROOT / 'dist'
    vpk = dist / VPK.rsplit('/', 1)[-1]
    c_bundle = dist / 'C_session_release.zip'
    assert open_c_pair(c_bundle) == {p: after['game/' + p] for p in (VPK, DLL)}
    assert vpk.read_bytes() == after['game/' + VPK]
    assert (dist / 'SHA256SUMS.txt').read_text(encoding='utf-8').encode() == sums({
        p.name: p.read_bytes() for p in (vpk, c_bundle)})
    proof = json.loads((WORK / 'verification.json').read_text(encoding='utf-8'))
    assert proof['new_zip_sha256'] == sha(OUT.read_bytes())
    assert all(row['exit_status'] == 0 for row in proof['commands'])
    expected = installed()
    assert all(sha(after['game/' + p]) == expected[p] for p in (VPK, DLL))
    save(WORK / 'final-review.json', {
        'status': 'PASS', 'native_fresh_builds': len(builds), 'reproducible_dll_sha256': final['dll_sha256'],
        'portable_sha256': proof['new_zip_sha256'], 'installed_pair_matches_archive': True,
        'candidate_comparison': 'only the rebuilt EXE may differ after default Go pin alignment',
        'canonical_pair_matches_archive': True, 'spray_assets_unchanged': True})
    print('PASS separate byte-level review: deterministic native builds, portable CRC/pins, unchanged sprays, canonical and game pairs')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-pid', type=int)
    args = parser.parse_args()
    runtime(args.runtime_pid) if args.runtime_pid else review()
