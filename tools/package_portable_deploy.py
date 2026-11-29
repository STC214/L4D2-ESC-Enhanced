"""Build and verify the v1.15.6 portable installer/UI update without changing game assets."""

import json
import os
import re
import tempfile

from c_session_release import save
from package_portable_refresh import DLL, EXE, ROOT, VPK, binary, open_bundle, run, sha, sums
from release_all_v140 import archive

TAG = 'v1.15.6'
BASE = ROOT / 'dist/release_v1.15.5/L4D2_Tools_Portable_v1.15.5.zip'
BASE_SHA = '39ec0a2df43991924fd1e2fcb83c017cc8c2e7fd5be505949915f15d262f9b3f'
WORK = ROOT / 'reports' / ('release_' + TAG)
OUT = ROOT / 'dist' / ('release_' + TAG) / f'L4D2_Tools_Portable_{TAG}.zip'
TITLE = 'CSP Spray Studio · 便携版 ' + TAG
CAPTIONS = {'spray_only_button': '仅更新喷漆…', 'full_deploy_button': '一键部署 ESC＋喷漆…'}


def main():
    assert sha(BASE.read_bytes()) == BASE_SHA
    old = open_bundle(BASE)
    files = dict(old)
    records = []
    game = [name for name in files if name.startswith('game/')]
    assert len(game) == 84
    go = ROOT / 'native/spray_importer'
    WORK.mkdir(parents=True, exist_ok=True)
    for name in game:
        binary(WORK / 'fixture' / name, files[name])
    env = os.environ | {'GOOS': 'windows', 'GOARCH': 'amd64', 'CGO_ENABLED': '0',
                        'CSP_PORTABLE_TEST_PAYLOAD': str(WORK / 'fixture/game'),
                        'GOCACHE': str(ROOT / 'reports/go_cache')}
    records.append(run(['go', 'vet', '-unsafeptr=false', './...'], go, env))
    exe = WORK / EXE
    records.append(run(['go', 'build', '-trimpath',
                        '-ldflags=-H=windowsgui -s -w -buildid= -X main.portableReleaseVersion=' + TAG,
                        '-o', str(exe), '.'], go, env))
    files[EXE] = exe.read_bytes()
    assert files[EXE] != old[EXE]
    assert all(sha(files['game/' + p]).encode() in files[EXE] for p in (VPK, DLL))
    # Each smoke test runs in its own scratch path; never load a user's catalog.
    with tempfile.TemporaryDirectory(dir=WORK, prefix='assert-ui-') as sandbox:
        for option, args, output in (('--verify-icon', [str(go / 'assets/app.ico')], 'icon.json'),
                                     ('--smoke', [], 'win32-smoke.json')):
            dest = WORK / output
            row = run([str(exe), option, *args, str(dest)], sandbox)
            row['report'] = json.loads(dest.read_text(encoding='utf-8'))
            assert row['report']['status'] == 'PASS'
            if option == '--smoke':
                assert row['report']['window_title_verified'] and row['report']['window_title'] == TITLE
                assert row['report']['portable_release_version'] == TAG and row['report']['deploy_plan_completion_routed']
                assert all(row['report'][key] == value for key, value in CAPTIONS.items())
            records.append(row)
    print('PASS native Win32 title and both deploy button captions:', TITLE, flush=True)
    test = run(['go', 'test', '-count=1', '-v', './...'], go, env)
    cases = re.findall(r'^--- PASS: (Test[^ /\s]+) \(', test['stdout'], re.MULTILINE)
    assert len(cases) == len(set(cases)) == 118 and '--- SKIP:' not in test['stdout']
    assert {'TestOneClickUsesCurrentSpraysAndRollsBackCPair', 'TestOneClickRejectsMissingOrMixedCPairBeforeMutation',
            'TestStudioWindowTitle'} <= set(cases)
    records.append(test)
    print('PASS 118 Go tests, including transactional rollback of C and personalized sprays', flush=True)
    assemble(old, files, records, len(cases))


def assemble(old, files, records, case_count):
    assert case_count == 118 and all(row['exit_status'] == 0 for row in records)
    guides = ('docs/便携整合包使用说明.md', 'docs/喷漆工具使用说明.md', 'docs/C使用说明.md', 'docs/INDEX.md')
    for doc in (*guides, f'docs/releases/{TAG}.md'):
        files[doc] = (ROOT / doc).read_text(encoding='utf-8').encode()
    files['PORTABLE_README.md'] = files['docs/便携整合包使用说明.md']
    files['使用说明.md'] = (files['docs/喷漆工具使用说明.md']
                          .replace('(便携整合包使用说明.md)'.encode(), b'(PORTABLE_README.md)')
                          .replace('(喷漆导入工具.md)'.encode(), '(docs/喷漆导入工具.md)'.encode()))
    for doc in ('INSTALL.md', 'README.md'):
        files[doc] = (f'# {TAG} 便携版\n\n'
                      '完整解压后，运行 `Spray_Manager.cmd` 打开喷漆工具。\n\n'
                      '- **一键部署 ESC＋喷漆…**：安装／更新 ESC 配套文件、选择器和当前槽位。\n'
                      '- **仅更新喷漆…**：选择器已安装时，仅更新最近构建的喷漆，不动 ESC。\n'
                      '- `Deploy.cmd`：安装 ESC 和原始编号喷漆。不要用它覆盖需要保留的自定义喷漆。\n\n'
                      f'详见 [发布说明](docs/releases/{TAG}.md)。\n').encode()
    files['evidence/portable-deploy-ui.json'] = json.dumps({
        'window_title': TITLE, 'buttons': CAPTIONS, 'game_payload_files': 84, 'go_tests': case_count,
        'real_game_deployed': False, 'game_payload_unchanged_from': 'v1.15.5',
    }, ensure_ascii=False, indent=2).encode()
    assert all(files[k] == old[k] for k in old if k not in (EXE, 'INSTALL.md', 'README.md', 'PORTABLE_README.md',
                                                            '使用说明.md', *guides))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    candidate = OUT.with_suffix('.candidate.zip')
    archive(candidate, files | {'SHA256SUMS.txt': sums(files)})
    assert open_bundle(candidate) == files
    if OUT.exists():
        assert OUT.read_bytes() == candidate.read_bytes(), 'Existing portable build differs'
        candidate.unlink()
    else:
        candidate.replace(OUT)
    assert open_bundle(OUT) == files and sha(BASE.read_bytes()) == BASE_SHA
    save(WORK / 'verification.json', {'status': 'PASS', 'old_zip_sha256': BASE_SHA,
        'new_zip_sha256': sha(OUT.read_bytes()), 'changes': sorted(k for k in files if old.get(k) != files[k]),
        'commands': records, 'game_payload_unchanged': True})
    print('PASS portable archive and hashes:', OUT)


if __name__ == '__main__':
    main()
