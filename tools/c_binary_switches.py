"""Scoped native checkboxes with companion immediate-commit bridge, grouped first."""

import math

from inspect_menu import blocks, fields
from prepare_menu_patch import set_fields

# 1 means the written effect is active. The companion 1.3.1 bridge completes
# this exact GameUI control's otherwise deferred ApplyChanges event path.
CONTROL = "CvarToggleCheckButton_GameUI"
LABEL_PREFIX = "C_ESC_LABEL_"
LABEL_COLOR = "230 230 230 255"
LABEL_INSET = 20
SWITCHES = {
    "mat_monitorgamma_tv_enabled": "电视亮度模式",
    "closecaption": "显示字幕",
    "gameinstructor_enable": "显示游戏提示",
    "sv_disable_glow_survivors": "关闭角色轮廓",
    "sv_disable_glow_faritems": "关闭远处物品轮廓",
    "director_show_intensity": "显示导演强度信息",
    "mat_fullbright": "地图全亮",
    "nav_edit": "导航网格编辑",
    "fog_override": "覆盖地图雾参数",
    "fog_enable": "显示雾气",
    "cam_collision": "第三人称镜头碰撞",
    "z_gun_vertical_punch": "开枪抖屏",
    "r_flashlightmuzzleflash": "开枪闪光",
    "r_flashlight_attach_to_viewmodel": "动态手电",
    "cl_crosshair_dynamic": "动态准星",
    "net_graphproportionalfont": "网络图比例字体",
    "net_graphshowinterp": "显示网络图插值条",
}

# Legacy menu fixed some real booleans to zero and used 2 as true for others.
# Ranges alone do not identify booleans: e.g. rain and light are quantities.
LEGACY_BINARY_RANGES = {
    "cam_collision": ("0", "0", "1"),
    "z_gun_vertical_punch": ("0", "0", "1"),
    "r_flashlightmuzzleflash": ("0", "0", "1"),
    "r_flashlight_attach_to_viewmodel": ("0", "0", "0"),
    "cl_crosshair_dynamic": ("0", "2", "2"),
    "net_graphproportionalfont": ("0", "2", "2"),
    "net_graphshowinterp": ("0", "2", "2"),
}


def convert(name, block):
    props = fields(block)
    command = props.get("concommand", "").lower()
    if command not in SWITCHES:
        return block
    legal = LEGACY_BINARY_RANGES.get(command)
    if legal:
        assert tuple(props.get(k) for k in ("minvalue", "maxvalue", "stepsize")) == legal, command
    else:
        assert props["minvalue"] == "0" and props["maxvalue"] == "1"
    assert props["controlname"] == "SliderControl", "Convert only the pinned slider baseline"
    unique = "C_ESC_BOOL_" + command
    props.update(controlname=CONTROL, fieldname=unique, cvar_name=props["concommand"],
                 minvalue="0", maxvalue="1", stepsize="1",
                 labeltext=" ", font="DefaultVerySmall", paintbackground="0",
                 tooltiptext="勾选即提交：" + SWITCHES[command] + "；取消即关闭此项")
    # Keep the native indicator/focus/commit and entire row hitbox. A passive
    # sibling draws the caption once, independent of Button foreground states.
    label = label_fields(command, props)
    return block_text(unique, props) + "\n" + block_text(label["fieldname"], label)


def block_text(name, props):
    return "\n".join([f'"{name}"', "{"] + [f'\t"{key}" "{value}"' for key, value in props.items()] + ["}"])


def label_fields(command, checkbox):
    side, offset = checkbox["xpos"][0], int(checkbox["xpos"][1:])
    assert side in ("c", "r")
    xpos = f"c{offset + LABEL_INSET:+d}" if side == "c" else f"r{offset - LABEL_INSET}"
    return dict(controlname="Label", fieldname=LABEL_PREFIX + command,
                xpos=xpos, ypos=checkbox["ypos"], wide=str(int(checkbox["wide"]) - LABEL_INSET),
                tall=checkbox["tall"], zpos=str(int(checkbox["zpos"]) + 1),
                visible=checkbox["visible"], enabled="1", mouseinputenabled="0", keyboardinputenabled="0",
                tabposition="0", paintbackground="0", textalignment="west", textinsetx="0",
                font=checkbox["font"], labeltext=SWITCHES[command], fgcolor_override=LABEL_COLOR)


def bridge_navigation(text, original):
    mapping = {name: "C_ESC_BOOL_" + props["concommand"].lower() for name, props in original.items()
               if props.get("concommand", "").lower() in SWITCHES}
    for _, start, end, block in reversed(blocks(text)):
        changes = {key: mapping[value] for key, value in fields(block).items()
                   if key.startswith("nav") and value in mapping}
        if changes:
            text = text[:start] + set_fields(block, changes) + text[end:]
    return text


def ordered_settings(names, properties):
    """Stable partition: boolean settings first, remaining relative order intact."""
    binary = [name for name in names if properties[name].get("concommand", "").lower() in SWITCHES]
    remaining = [name for name in names if name not in binary]
    return binary + remaining


def layout_changes(name, names):
    rows = math.ceil(len(names) / 2)
    column, row = divmod(names.index(name), rows)
    own = names[column * rows:(column + 1) * rows]
    other = names[(1 - column) * rows:(2 - column) * rows]
    peer = other[min(row, len(other) - 1)]
    return {"xpos": "c-92" if column == 0 else "r196", "ypos": str(14 + row * 19),
            "navup": own[(row - 1) % len(own)], "navdown": own[(row + 1) % len(own)],
            "navleft": peer, "navright": peer}


def validate(text):
    seen = set()
    items = {name: (fields(block), block) for name, _, _, block in blocks(text)}
    assert {name for name in items if name.startswith(LABEL_PREFIX)} == {LABEL_PREFIX + cmd for cmd in SWITCHES}
    for name, (props, block) in items.items():
        command = props.get("concommand", "").lower()
        if command in SWITCHES:
            assert props["controlname"] == CONTROL
            assert props["fieldname"] == name == "C_ESC_BOOL_" + command
            assert props["cvar_name"].lower() == command
            assert '"BtnDropButton"' not in block
            assert (props["minvalue"], props["maxvalue"], props["stepsize"]) == ("0", "1", "1")
            assert props["labeltext"] == " "
            assert items[LABEL_PREFIX + command][0] == label_fields(command, props)
            assert not any(v.startswith(LABEL_PREFIX) for key, v in props.items() if key.startswith("nav"))
            seen.add(command)
        elif props.get("controlname") in ("CvarToggleCheckButton", CONTROL):
            raise AssertionError("Numeric setting accidentally converted to checkbox: " + name)
    assert seen == set(SWITCHES)


def main():
    from c_menu_consolidation import baseline, MENU
    for name, _, _, block in blocks(baseline()[MENU].decode("utf-8-sig")):
        props = fields(block)
        command = props.get("concommand", "").lower()
        if props.get("controlname") == "SliderControl" and command:
            print("checkbox" if command in SWITCHES else "numeric/mode slider",
                  command, name, props.get("minvalue"), props.get("maxvalue"), props.get("stepsize"))


if __name__ == "__main__":
    main()
