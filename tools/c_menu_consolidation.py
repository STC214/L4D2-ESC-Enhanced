"""Latest C menu layer, applied to the pinned session-defaults release.

The earlier build_c_mod.py remains a historical baseline builder. This layer
preserves every unrelated packaged byte and uses the existing helper for
one-shot per-map defaults; resource slider limits never implement that event.
"""

import argparse
from collections import defaultdict
import difflib
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import zipfile

from audit_c import inspect
from c_chat_layout import CHAT, LAYOUT, apply as apply_chat, validate as validate_chat
from inspect_menu import blocks, fields
from kv_audit import parse, scalars, walk
from prepare_menu_patch import set_fields
from release_paths import ROOT, OUTPUT, C_FILENAME
from tumtara_integration import validate as validate_tumtara
from verify_menu import coordinate
from vpk import read, write
from c_flashlight_assets import TEXTURES, SHADER, ADDED, payload as flashlight_payload, validate as validate_flashlight
from c_binary_switches import convert as convert_switch, validate as validate_switches, ordered_settings, layout_changes, bridge_navigation, CONTROL, SWITCHES

BASE = ROOT / "originals/C_before_menu_consolidation.vpk"
BASE_HASH = "b6b4819c711728d5a647ca341f1c93aef480294171bc55b824e3f0bcb58dc650"
OLD_DLL = ROOT / "originals/CSessionDefaults_before_menu_consolidation.dll"
OLD_DLL_HASH = "1de98ccb2c430bb510ac33c1dca70948c1e4eff8c742b6038e93ed6f47dbf857"
DLL = ROOT / "dist/c_session_helper/CSessionDefaults.dll"
MENU = "resource/ui/l4d360ui/ingamemainmenu.res"
CFG = "cfg/l4d2esc_defaults.cfg"
AUDIO = "resource/ui/l4d360ui/audio.res"
SUBMENUS = tuple("resource/ui/l4d360ui/" + n for n in (
    "dropdowncrosshair.res", "dropdownnetgraph.res", "dropdownweathercontrol.res"))
CHANGED = {MENU, CFG, CHAT, LAYOUT, *SUBMENUS, *TEXTURES}
PATCH = ROOT / "reports/c_menu_consolidation/patch.zip"
DIFF = ROOT / "reports/c_menu_consolidation/menus.patch"
BUNDLE = ROOT / "dist/C_session_release.zip"
DEFAULTS = (ROOT / "native/c_session_defaults/defaults_config.h").read_text(encoding="utf-8")
FLASHLIGHT_FOV, = re.findall(r"kDefaultFlashlightFov = (\d+);", DEFAULTS)
FLASHLIGHT_FAR, = re.findall(r"kDefaultFlashlightFar = (\d+);", DEFAULTS)
MUZZLE_FLASH, = re.findall(r"kDefaultMuzzleFlash = ([01]);", DEFAULTS)
DYNAMIC_FLASHLIGHT, = re.findall(r"kDefaultDynamicFlashlight = ([01]);", DEFAULTS)
GUN_PUNCH, = re.findall(r"kDefaultGunPunch = ([01]);", DEFAULTS)
LEFT_COLUMN_ORDER = (
    "BtnReturnToGame", "BtnGoIdle", "BtnCallAVote", "BtnInviteFriends",
    "BtnLeaderboard", "BtnStatsAndAchievements", "BtnAddons", "BtnAudio1",
    "BtnOptions", "BtnExitToMainMenu", "DrpSplitScreenMode", "QuickKickPlayer",
    "DrpTvGammaHint", "DrpCaptionsHint", "DrpGameInstructorHint",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def baseline():
    assert sha(BASE.read_bytes()) == BASE_HASH
    assert sha(OLD_DLL.read_bytes()) == OLD_DLL_HASH
    return read(BASE)


def bindings(files):
    result = defaultdict(list)
    for path, data in files.items():
        if not path.endswith(".res"):
            continue
        for location, node in walk(parse(data.decode("utf-8-sig"))):
            if isinstance(node.value, list):
                props = scalars(node.value)
                command = props.get("concommand", "").strip().lower()
                if command:
                    result[command].append((path, node.key, props))
    return result


def labels(block, text):
    return re.sub(r'("labeltext"\s+")[^"\n]*(")',
                  lambda m: m[1] + text + m[2], block, flags=re.I)


def order_left_column(text):
    """Rotate existing rows: native menu first; preserve the circular nav links."""
    found = set()
    for name, start, end, block in reversed(blocks(text)):
        if name in LEFT_COLUMN_ORDER:
            found.add(name)
            block = set_fields(block, {"ypos": str(93 + 25 * LEFT_COLUMN_ORDER.index(name))})
            text = text[:start] + block + text[end:]
    assert found == set(LEFT_COLUMN_ORDER)
    return text


def transform(files, width=1280, height=720):
    result = dict(files)
    duplicates = {c: refs for c, refs in bindings(files).items() if len(refs) > 1}
    assert len(duplicates) == 18, "Unexpected baseline menu bindings"
    removed = {"SldGameVolume", "SldMusicVolume", "GuangSheJiao",
               "thirdpersonshoulderoffset+", "DrpCrosshair", "DrpNetGraph",
               "FlmCrosshair", "FlmNetGraph", "WeatherControl"}
    text = files[MENU].decode("utf-8-sig")
    old = {n: fields(b) for n, _, _, b in blocks(text)}
    assert removed <= old.keys()
    sliders = [n for n, _, _, b in blocks(text)
               if fields(b).get("controlname") == "SliderControl" and n not in removed]
    sliders = ordered_settings(sliders, old)
    rows = math.ceil(len(sliders) / 2)
    assert rows <= 24

    def target(name, direction):
        seen = set()
        while name in removed and name not in seen:
            seen.add(name)
            name = old[name].get(direction, "")
        return name if name in old and name not in removed else sliders[0]

    for name, start, end, block in reversed(blocks(text)):
        if name in removed:
            text = text[:start] + text[end:]
            continue
        props = fields(block)
        changes = {k: target(v, k) for k, v in props.items()
                   if k.startswith("nav") and v and (v in removed or v not in old)}
        if name in sliders:
            changes.update(layout_changes(name, sliders))
        if name == "Flashlightfov":
            changes.update(minvalue="50", maxvalue="200", stepsize="1")
            block = labels(block, "手电光圈")
            block = block.replace("//光射角锁100", "// Adjustable; map-entry default is handled by the companion helper.")
            block = block.replace("与“修复黑块”共用参数，保持一致的上限", "Merged flashlight cone range; no fixed initialization bound")
        if name == "c_thirdpersonshoulderheight-":
            changes.update(minvalue="-1000", maxvalue="1000")
            block = labels(block, "第三人称左右偏移")
        if name == "Expanded_SldHeight":
            changes["maxvalue"] = str(height - 100)
        if name == "PnlBackground_tweaks1":
            # Type 0 fills the full panel; type 1 uses nonuniform Texture1 alpha.
            changes.update(bgcolor_override="0 0 0 232", paintbackground="1", paintbackgroundtype="0")
        if changes:
            block = set_fields(block, changes)
        block = convert_switch(name, block)
        text = text[:start] + block + text[end:]
    result[MENU] = order_left_column(bridge_navigation(text, old)).encode("utf-8")
    for path in SUBMENUS:
        text = files[path].decode("utf-8-sig")
        for _, start, end, block in reversed(blocks(text)):
            if fields(block).get("concommand", "").lower() in duplicates:
                text = text[:start] + text[end:]
        result[path] = text.encode("utf-8")
    # Match the native map-entry value so queued connection CFG execution
    # cannot overwrite the new map default with the historical 53.
    cfg = files[CFG].decode("utf-8")
    cfg = re.sub(r"(?m)^r_flashlightfov \d+$", "r_flashlightfov " + FLASHLIGHT_FOV, cfg)
    cfg = re.sub(r"(?m)^r_flashlightfar \d+$", "r_flashlightfar " + FLASHLIGHT_FAR, cfg)
    cfg += "\nr_flashlightmuzzleflash " + MUZZLE_FLASH + "\n"
    cfg += "r_flashlight_attach_to_viewmodel " + DYNAMIC_FLASHLIGHT + "\n"
    cfg = cfg.replace("1280x720", f"{width}x{height}")
    cfg = re.sub(r"(?m)^net_graphheight \d+$", "net_graphheight " + str(height - 100), cfg)
    cfg += "\n// Weather defaults; apply once on a new connection, never every ESC.\n"
    cfg += "r_RainParticleDensity 0\nr_SnowParticles 0\nfog_override 0\n"
    result[CFG] = cfg.encode("utf-8")
    result.update(flashlight_payload())
    return apply_chat(result)


def validate(files, width=None, height=None):
    before = baseline()
    assert set(files) == set(before) | ADDED, "Unexpected integrated inventory"
    assert {p for p in before if before[p] != files[p]} == CHANGED
    profile = re.search(r"Profile: (\d+)x(\d+)\.", files[CFG].decode("utf-8"))
    assert profile, "Missing resolution profile"
    actual_width, actual_height = map(int, profile.groups())
    if width is not None or height is not None:
        assert (width, height) == (actual_width, actual_height)
    from build_c_mod import validate_resolution
    validate_resolution(actual_width, actual_height)
    expected = transform(before, actual_width, actual_height)
    assert files == expected, "Unexpected payload or missing consolidation change"
    validate_flashlight(files)
    validate_switches(files[MENU].decode("utf-8-sig"))
    validate_chat(files)
    duplicates = {c: refs for c, refs in bindings(files).items() if len(refs) > 1}
    assert not duplicates, duplicates
    assert set(bindings(before)) == set(bindings(files)), "A distinct setting was lost"
    nodes = {n: (fields(b), b) for n, _, _, b in blocks(files[MENU].decode("utf-8-sig"))}
    fov, block = nodes["Flashlightfov"]
    assert "手电光圈" in block and "修复黑块" not in files[MENU].decode("utf-8-sig")
    assert fov["minvalue"] == "50" and fov["maxvalue"] == "200"
    assert not any(n.startswith("Init_") for n in nodes)
    offset = nodes["c_thirdpersonshoulderheight-"][0]
    assert (offset["minvalue"], offset["maxvalue"]) == ("-1000", "1000")
    cfg = dict(line.split() for line in files[CFG].decode("utf-8").splitlines()
               if line.strip() and not line.lstrip().startswith("//"))
    assert cfg["r_flashlightfov"] == FLASHLIGHT_FOV
    assert cfg["r_flashlightfar"] == FLASHLIGHT_FAR
    assert cfg["r_flashlightmuzzleflash"] == MUZZLE_FLASH
    assert cfg["r_flashlight_attach_to_viewmodel"] == DYNAMIC_FLASHLIGHT
    assert "z_gun_vertical_punch" not in cfg, "Replicated gun punch uses the verified map-entry setter, not exec"
    for command in ("r_RainParticleDensity", "r_SnowParticles", "fog_override", "fog_enable"):
        assert cfg[command] == "0"
    for command in ("r_rainparticledensity", "r_snowparticles", "fog_override", "fog_enable"):
        props = bindings(files)[command][0][2]
        assert float(props["minvalue"]) == 0
    assert files[AUDIO] == before[AUDIO], "Keep audio menu usable before joining a map"
    for width in (640, 768, 480 * 16 / 9, 1120):
        rectangles = []
        for name, (props, _) in nodes.items():
            if props.get("controlname") not in ("SliderControl", CONTROL, "L4D360HybridButton", "DropDownMenu"):
                continue
            w, h = float(props["wide"]), float(props["tall"])
            x, y = coordinate(props["xpos"], width, w), float(props["ypos"])
            assert 0 <= x <= width - w and 0 <= y <= 480 - h, name
            for ox, oy, ow, oh in rectangles:
                assert not (x < ox + ow and ox < x + w and y < oy + oh and oy < y + h), name
            rectangles.append((x, y, w, h))
    # Removed controls must not leave a keyboard/controller navigation target.
    removed_names = {"SldGameVolume", "SldMusicVolume", "GuangSheJiao", "thirdpersonshoulderoffset+",
                     "DrpCrosshair", "DrpNetGraph", "FlmCrosshair", "FlmNetGraph", "WeatherControl"}
    for _, node in walk(parse(files[MENU].decode("utf-8-sig"))):
        if isinstance(node.value, str) and node.key.lower().startswith("nav"):
            assert node.value not in removed_names
            assert not node.value or node.value in nodes, (node.key, node.value)
    validate_tumtara(files)
    audit = inspect(None, files)
    assert not audit["errors"], audit["errors"]
    print(f"PASS {len(files)} CRC members; {len(bindings(files))} distinct bindings; zero duplicate writers")
    print("PASS unified FOV 50..200; camera offset -1000..1000; weather minima/defaults all 0")
    print("PASS pinned mean-190 LED + round-two no-fade shader integrated; unrelated HUD/TUMTaRA unchanged")
    return audit


def package(output=OUTPUT, dll=DLL, bundle=BUNDLE, build_report=None):
    validate(read(output))
    if build_report is None:
        build_report = ROOT / "reports/c_session_plugin_build.json"
    build = json.loads(build_report.read_text(encoding="utf-8"))
    assert sha(dll.read_bytes()) == build["dll_sha256"]
    payload = {"left4dead2/addons/" + C_FILENAME: output.read_bytes(),
               "bin/neko/plugins/CSessionDefaults.dll": dll.read_bytes()}
    manifest = {"runtime_status": "NOT_TESTED", "helper_version": build["helper_version"],
                "checkbox_commit": f"{len(SWITCHES)} C_ESC_BOOL controls; native ApplyChanges; deferred render readback; pinned GameUI runtime bridge",
                "muzzle_flash": f"{MUZZLE_FLASH} once per playable map entry; manual toggle preserved until the next map",
                "dynamic_flashlight": f"{DYNAMIC_FLASHLIGHT} once per playable map entry",
                "gun_punch": f"{GUN_PUNCH} once per playable map; native readback, no enforcement",
                "chat_layout": "center of speed/weapon gap; input bottom aligned to player HealthBorder",
                "local_defaults": "weather and client ragdoll count 0 once per map, named setter/readback, flags unchanged",
                "engine_sha256": build["engine_profile_sha256"],
                "flashlight_cone": f"{FLASHLIGHT_FOV} once per playable map entry, no ESC dependency or subsequent enforcement",
                "flashlight_far": int(FLASHLIGHT_FAR),
                "flashlight_rendering": "mean-190 DXT5, round-two no-end-fade PS30, local projection leaf recovery via DLL",
                "outline_defaults": "two named replicated outline controls -> 0 once per map; server may override",
                "files": {p: sha(b) for p, b in payload.items()}}
    payload["manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, data in sorted(payload.items()):
            info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    with zipfile.ZipFile(bundle) as archive:
        assert archive.testzip() is None
        assert {p: archive.read(p) for p in archive.namelist()} == payload
    print("PASS two-part install bundle reopened: " + str(bundle))


def build(width=1280, height=720, *, output=OUTPUT, dll=DLL, bundle=BUNDLE, patch=PATCH,
          diff_path=DIFF, build_report=None):
    from build_c_mod import validate_resolution
    validate_resolution(width, height)
    before = baseline()
    files = transform(before, width, height)
    validate(files)
    write(output, files)
    assert read(output) == files
    patch.parent.mkdir(parents=True, exist_ok=True)
    diff = "".join("".join(difflib.unified_diff(
        before[p].decode("utf-8-sig").splitlines(keepends=True),
        files[p].decode("utf-8-sig").splitlines(keepends=True),
        fromfile="a/" + p, tofile="b/" + p)) for p in sorted(CHANGED) if p.endswith((".res", ".cfg")))
    diff_path.write_text(diff, encoding="utf-8", newline="\n")
    manifest = {"base_sha256": BASE_HASH, "result_sha256": sha(output.read_bytes()),
                "width": width, "height": height,
                "helper_before": OLD_DLL_HASH, "helper_after": sha(dll.read_bytes()),
                "changes": {p: {"before": sha(before[p]) if p in before else None, "after": sha(files[p])} for p in sorted(CHANGED | ADDED)}}
    with zipfile.ZipFile(patch, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        archive.writestr("menus.patch", diff_path.read_bytes())
        archive.writestr("CSessionDefaults.dll", dll.read_bytes())
        for path in sorted(CHANGED | ADDED):
            archive.writestr("payload/" + path, files[path])
    package(output, dll, bundle, build_report)
    print("RESULT SHA256 " + sha(output.read_bytes()))


def replay():
    files = baseline()
    with zipfile.ZipFile(PATCH) as archive:
        assert archive.testzip() is None
        meta = json.loads(archive.read("manifest.json"))
        assert meta["base_sha256"] == BASE_HASH
        assert sha(archive.read("CSessionDefaults.dll")) == meta["helper_after"] == sha(DLL.read_bytes())
        assert archive.read("menus.patch") == DIFF.read_bytes()
        for path, hashes in meta["changes"].items():
            if hashes["before"] is None:
                assert path not in files
            else:
                assert sha(files[path]) == hashes["before"]
            files[path] = archive.read("payload/" + path)
            assert sha(files[path]) == hashes["after"]
    validate(files)
    target = ROOT / "reports/c_menu_consolidation/replayed.vpk"
    write(target, files)
    assert sha(target.read_bytes()) == meta["result_sha256"]
    assert target.read_bytes() == OUTPUT.read_bytes()
    print("PASS patch replay equals published VPK; helper payload equals published DLL")


def rollback_copy():
    baseline()
    directory = ROOT / "dist/rollback_menu_consolidation"
    directory.mkdir(parents=True, exist_ok=True)
    for source, name in ((BASE, C_FILENAME), (OLD_DLL, "CSessionDefaults.dll")):
        target = directory / name
        shutil.copyfile(source, target)
        assert target.read_bytes() == source.read_bytes()
    assert read(directory / C_FILENAME) == baseline()
    print("PASS original VPK/DLL restored to verified rollback copies: " + str(directory))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("baseline", "build", "verify", "replay", "rollback-copy"))
    args = parser.parse_args()
    if args.action == "baseline":
        old = bindings(baseline())
        print("BASELINE duplicate groups=" + str(sum(len(v) > 1 for v in old.values())))
        print("BASELINE FOV default 53; no first-ESC handler in helper 1.0.1")
        print("BASE SHA256 " + BASE_HASH)
    elif args.action == "build":
        build()
    elif args.action == "verify":
        validate(read(OUTPUT))
    elif args.action == "replay":
        replay()
    else:
        rollback_copy()


if __name__ == "__main__":
    main()
