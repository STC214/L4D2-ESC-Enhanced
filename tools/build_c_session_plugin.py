"""Build the pinned-ABI x86 L4N helper and execute its standalone state tests."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from release_paths import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'dist/c_session_helper')
    parser.add_argument('--report', type=Path, default=ROOT / 'reports/c_session_plugin_build.json')
    args = parser.parse_args()
    vc = Path(r'C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC\14.44.35207')
    sdk = Path(r'C:\Program Files (x86)\Windows Kits\10')
    version = '10.0.26100.0'
    env = os.environ.copy()
    env['PATH'] = str(vc / 'bin/Hostx64/x86') + os.pathsep + env.get('PATH', '')
    env['INCLUDE'] = ';'.join(map(str, (vc / 'include', sdk / 'Include' / version / 'ucrt', sdk / 'Include' / version / 'shared', sdk / 'Include' / version / 'um')))
    env['LIB'] = ';'.join(map(str, (vc / 'lib/x86', sdk / 'Lib' / version / 'ucrt/x86', sdk / 'Lib' / version / 'um/x86')))
    source = ROOT / 'native/c_session_defaults'
    out = args.out.resolve()
    target = args.report.resolve()
    out.mkdir(parents=True, exist_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    compiler = str(vc / 'bin/Hostx64/x86/cl.exe')
    common = [compiler, '/nologo', '/std:c++17', '/W4', '/WX', '/EHsc', '/MT', '/Brepro']
    commands = [
        common + [str(source / 'test_session_state.cpp'), '/Fo' + str(out / 'test.obj'), '/Fe' + str(out / 'session_state_test.exe'), '/link', '/Brepro', '/MACHINE:X86'],
        [str(out / 'session_state_test.exe')],
        common + [str(source / 'test_local_cvars.cpp'), '/Fo' + str(out / 'local_cvars.obj'), '/Fe' + str(out / 'local_cvars_test.exe'), '/link', '/Brepro', '/MACHINE:X86'],
        [str(out / 'local_cvars_test.exe')],
        common + [str(source / 'test_checkbox_bridge.cpp'), '/Fo' + str(out / 'checkbox.obj'), '/Fe' + str(out / 'checkbox_bridge_test.exe'), '/link', '/Brepro', '/MACHINE:X86', 'user32.lib'],
        [str(out / 'checkbox_bridge_test.exe')],
        common + [str(source / 'test_flashlight_leaf_split.cpp'), '/Fo' + str(out / 'leaf_split.obj'),
                  '/Fe' + str(out / 'leaf_split_test.exe'), '/link', '/Brepro', '/MACHINE:X86'],
        [str(out / 'leaf_split_test.exe')],
        common + ['/LD', str(source / 'plugin.cpp'), '/Fo' + str(out / 'plugin.obj'), '/Fe' + str(out / 'CSessionDefaults.dll'), '/link', '/Brepro', '/MACHINE:X86', 'user32.lib', 'bcrypt.lib'],
        common + [str(source / 'test_plugin_contract.cpp'), '/Fo' + str(out / 'contract.obj'), '/Fe' + str(out / 'plugin_contract_test.exe'), '/link', '/Brepro', '/MACHINE:X86'],
        [str(out / 'plugin_contract_test.exe'), str(out / 'CSessionDefaults.dll')],
        common + [str(source / 'test_window_bootstrap.cpp'), '/Fo' + str(out / 'window_test.obj'), '/Fe' + str(out / 'window_bootstrap_test.exe'), '/link', '/Brepro', '/MACHINE:X86', 'user32.lib'],
        [str(out / 'window_bootstrap_test.exe'), str(out / 'CSessionDefaults.dll'), str(target.parent / 'window_bootstrap')],
    ]
    records = []
    for command in commands:
        process = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, errors='replace')
        print(process.stdout, end='')
        print(process.stderr, end='')
        records.append({'command': command, 'stdout': process.stdout, 'stderr': process.stderr, 'exit_status': process.returncode})
        if process.returncode:
            raise RuntimeError('Native build/test failed')
    dll = out / 'CSessionDefaults.dll'
    raw = dll.read_bytes()
    import struct
    pe = struct.unpack_from('<I', raw, 0x3c)[0]
    assert struct.unpack_from('<H', raw, pe + 4)[0] == 0x14c
    assert b'GetL4NPluginInstance\0' in raw
    profiles = re.findall(r'\{"([a-f0-9]{64})",\s*"([a-f0-9]{64})"\}',
                          (source / 'game_profiles.h').read_text(encoding='utf-8'))
    assert profiles
    engine, client = profiles[-1]
    config = (source / 'defaults_config.h').read_text(encoding='utf-8')
    helper_version, = re.findall(r'kHelperVersion\[\] = "([0-9.]+)";', config)
    flashlight_fov, = re.findall(r'kDefaultFlashlightFov = (\d+);', config)
    flashlight_far, = re.findall(r'kDefaultFlashlightFar = (\d+);', config)
    report = {'scope': 'x86 build + standalone state model, not live game validation',
              'helper_version': helper_version, 'flashlight_fov': int(flashlight_fov),
              'flashlight_far': int(flashlight_far),
              'gameui_profile_sha256': '321ec9b5865582330af61e81eb347da31cc213cc6c95b80d6d98170b8a5fbb40',
              'client_profile_sha256': client,
              'supported_profiles': [{'engine_sha256': e, 'client_sha256': c} for e, c in profiles],
              'vstdlib_profile_sha256': '37d0c98ddfe7fa199d741dfc24526eb435f71f66d2d0e3d0500c4c1be33cb6c5',
              'records': records, 'dll_sha256': hashlib.sha256(raw).hexdigest(),
              'runtime_status': 'NOT_TESTED', 'engine_profile_sha256': engine}
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    assert json.loads(target.read_text(encoding='utf-8')) == report
    print('PASS x86 helper built: ' + str(dll))
    print('DLL SHA256 ' + report['dll_sha256'])


if __name__ == '__main__':
    main()
