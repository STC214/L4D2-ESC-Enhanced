"""Drive the portable manager's native controls in a disposable release fixture."""

import argparse
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import subprocess
import time

from c_session_release import save
from package_portable_refresh import EXE, binary, sha

HWND, WP, LP = w.HWND, w.WPARAM, w.LPARAM
CALLBACK = c.WINFUNCTYPE(w.BOOL, HWND, LP)
user = c.WinDLL('user32', use_last_error=True)


def native(name, result, *args):
    fn = getattr(user, name)
    fn.restype, fn.argtypes = result, args
    return fn


enum_windows = native('EnumWindows', w.BOOL, CALLBACK, LP)
pid_of = native('GetWindowThreadProcessId', w.DWORD, HWND, c.POINTER(w.DWORD))
class_of = native('GetClassNameW', c.c_int, HWND, w.LPWSTR, c.c_int)
dlg = native('GetDlgItem', HWND, HWND, c.c_int)
enabled = native('IsWindowEnabled', w.BOOL, HWND)
post = native('PostMessageW', w.BOOL, HWND, w.UINT, WP, LP)
send = native('SendMessageTimeoutW', LP, HWND, w.UINT, WP, LP,
              w.UINT, w.UINT, c.POINTER(c.c_size_t))


def message(hwnd, code, wp=0, lp=0):
    result = c.c_size_t()
    if not send(hwnd, code, wp, lp, 2, 3000, c.byref(result)):
        raise OSError(c.get_last_error(), f'Window message 0x{code:x} failed')
    return result.value


def text(hwnd):
    buffer = c.create_unicode_buffer(1 + message(hwnd, 0x0e))
    message(hwnd, 0x0d, len(buffer), c.addressof(buffer))
    return buffer.value


def find(pid, window_class):
    result = []

    @CALLBACK
    def visit(hwnd, _):
        owner, name = w.DWORD(), c.create_unicode_buffer(256)
        pid_of(hwnd, c.byref(owner))
        if owner.value == pid and class_of(hwnd, name, len(name)) and name.value == window_class:
            result.append(hwnd)
        return True

    enum_windows(visit, 0)
    return next(iter(result), None)


def wait_for(check, reason, seconds=25):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        result = check()
        if result:
            return result
        time.sleep(.05)
    raise RuntimeError(reason)


def tree(root):
    return {p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in root.rglob('*') if p.is_file()}


def answer(pid, box, button_id):
    if button_id is None:
        assert post(box, 0x10, 0, 0)  # Dismiss an informational error.
    else:
        button = wait_for(lambda: dlg(box, button_id), f'dialog button {button_id}')
        message(box, 0x111, button_id, button)  # WM_COMMAND: BN_CLICKED
    wait_for(lambda: find(pid, '#32770') != box, 'dialog should close')


def workflow(root):
    # The exe copy owns this catalog and its settings; the test never targets
    # the real game or a user's existing directory.
    game = root / 'isolated-game'
    assert not (root / 'CSP_Spray_Data').exists() and not game.exists(), 'Use a fresh fixture'
    binary(game / 'left4dead2.exe', b'Never executed: path-validation sentinel')
    binary(game / 'left4dead2/gameinfo.txt', b'SearchPaths { Game update }')
    binary(game / 'bin/neko/source_nekomimi.exe', b'Never executed: loader presence sentinel')
    baseline = tree(game)
    report = []
    with subprocess.Popen([str(root / EXE)], cwd=root) as proc:
        try:
            hwnd = wait_for(lambda: find(proc.pid, 'CSPSprayManagerWin32'), 'manager window')
            status = dlg(hwnd, 117)
            listing = dlg(hwnd, 100)
            build = dlg(hwnd, 102)
            assert status and listing and build
            path = c.create_unicode_buffer(str(game))
            assert message(dlg(hwnd, 110), 0x0c, 0, c.addressof(path))
            wait_for(lambda: '已自动保存' in text(status), 'fixture root should be saved')
            assert post(build, 0xf5, 0, 0)
            box = wait_for(lambda: find(proc.pid, '#32770'), 'empty catalog error dialog')
            error = text(dlg(box, 0xffff))
            assert '请先导入图片' in error, error
            answer(proc.pid, box, None)
            assert tree(game) == baseline and enabled(build)
            report.append({'scenario': 'build with empty catalog', 'expected': 'import prompt and no game writes',
                           'actual': error})
            assert post(dlg(hwnd, 108), 0xf5, 0, 0)
            box = wait_for(lambda: find(proc.pid, '#32770'), 'reset confirmation')
            assert '默认编号喷漆' in text(dlg(box, 0xffff))
            answer(proc.pid, box, 6)
            reset = wait_for(lambda: (v if '已恢复全部' in (v := text(status)) and enabled(build) else None),
                             'local defaults should be ready to build')
            assert tree(game) == baseline
            report.append({'scenario': 'confirm reset to numbered defaults',
                           'expected': 'local slots reset with no game writes', 'actual': reset})
            assert post(build, 0xf5, 0, 0)  # BM_CLICK
            built = wait_for(lambda: (v if '构建完成' in (v := text(status)) and enabled(build) else None),
                             'build action should complete')
            assert tree(game) == baseline
            report.append({'scenario': 'click Build', 'expected': 'success and no game writes', 'actual': built})
            assert message(listing, 0x186, 16) == 16
            message(hwnd, 0x111, 100 | (1 << 16), listing)
            assert message(listing, 0x188) == 16 and text(status) == built
            report.append({'scenario': 'switch to slot 17', 'expected': 'build result remains', 'actual': text(status)})

            for action, caption, cancelled in ((108, '默认编号喷漆', '已取消重置'),
                                                (103, '仅更新喷漆', '已取消更新'),
                                                (104, '回退最近一次', '已取消回退')):
                assert post(dlg(hwnd, action), 0xf5, 0, 0)
                box = wait_for(lambda: find(proc.pid, '#32770'), 'confirmation dialog')
                # Standard MessageBox uses ID 0xffff for its message static.
                content = text(dlg(box, 0xffff))
                assert caption in content, content
                answer(proc.pid, box, 7)  # IDNO
                got = wait_for(lambda: (v if cancelled in (v := text(status)) else None), cancelled)
                assert tree(game) == baseline and enabled(build)
                report.append({'scenario': f'cancel {action}', 'expected': cancelled, 'dialog': content, 'actual': got})

            # Full deployment is deliberately given no portable game payload.
            assert post(dlg(hwnd, 109), 0xf5, 0, 0)
            box = wait_for(lambda: find(proc.pid, '#32770'), 'missing payload should show a failure')
            error = text(dlg(box, 0xffff))
            assert '便携包 C 文件缺失' in error, error
            answer(proc.pid, box, None)
            got = wait_for(lambda: (v if '操作未完成' in (v := text(status)) and enabled(build) else None),
                           'preflight failure should restore controls')
            assert tree(game) == baseline
            report.append({'scenario': 'full deploy without payload', 'expected': 'failure, unlock, no writes', 'actual': got})
            assert post(hwnd, 0x10, 0, 0)
            assert proc.wait(timeout=10) == 0
        finally:
            if proc.poll() is None:
                # Only terminate this isolated child on a failed/hung review.
                proc.kill()
                proc.wait(timeout=10)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('report', type=Path)
    args = parser.parse_args()
    proof = workflow(args.root.resolve(strict=True))
    save(args.report, {'status': 'PASS', 'scenarios': proof})
    print(f'PASS {len(proof)} independent native user workflows')
