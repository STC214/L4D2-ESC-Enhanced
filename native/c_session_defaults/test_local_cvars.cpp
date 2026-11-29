#include "local_cvars.h"
#include "session_state.h"
#include "defaults_config.h"
#include <cassert>
#include <cstdio>
#include <initializer_list>

class FakeBase {
public:
    virtual ~FakeBase() = default;
    void* next = nullptr;
    bool registered = true;
    const char* name = "fog_enable";
    const char* help = "fixture";
    int flags = 1 << 14;
};
static_assert(sizeof(FakeBase) == sizeof(CommandPrefix));

class Fake final : public FakeBase, public LocalIConVar {
public:
    Fake* parent = this;
    const char* default_value = "1";
    char* string_value = nullptr;
    int string_length = 0;
    float float_value = 1;
    int int_value = 1;
    void SetColor(unsigned int) override { assert(false && "integer must not dispatch to color"); }
    void SetInteger(int value) override { int_value = value; }
    void SetFloat(float) override { assert(false && "integer must not dispatch to float"); }
    void SetString(const char*) override { assert(false && "integer must not dispatch to string"); }
    const char* GetName() const override { return name; }
    const char* GetBaseName() const override { return name; }
    bool IsFlagSet(int flag) const override { return (flags & flag) != 0; }
    int GetSplitScreenPlayerSlot() const override { return 0; }
};

int main() {
    Fake fog;
    auto raw = reinterpret_cast<CvarPrefix*>(&fog);
    assert(raw->int_value == 1 && raw->parent == raw);
    auto iface = static_cast<LocalIConVar*>(&fog);
    auto table = *reinterpret_cast<void***>(iface);
    reinterpret_cast<void(__thiscall*)(void*, int)>(table[kIntegerSetterSlot])(iface, 17);
    assert(fog.int_value == 17);
    assert(std::strcmp(reinterpret_cast<const char*(__thiscall*)(void*)>(table[kConVarNameSlot])(iface),
                       fog.name) == 0);
    assert(SetCheckedLocalInt(raw, "fog_enable", 0));
    assert(fog.int_value == 0 && fog.flags == (1 << 14));
    assert(!SetCheckedLocalInt(raw, "different_name", 1));
    assert(fog.int_value == 0);
    fog.flags |= 1 << 13;
    assert(!SetCheckedLocalInt(raw, "fog_enable", 1));
    assert(fog.int_value == 0);
    assert(!SetCheckedLocalInt(nullptr, "fog_enable", 0));
    for (const auto name : {"sv_disable_glow_survivors", "sv_disable_glow_faritems"}) {
        Fake outline;
        outline.name = name;
        outline.flags = 1 << 13;
        auto object = reinterpret_cast<CvarPrefix*>(&outline);
        assert(!SetCheckedLocalInt(object, name, 0));
        assert(SetCheckedLocalInt(object, name, 0, ReplicatedDefault::Outline));
        assert(outline.int_value == 0 && outline.flags == (1 << 13));
        assert(!SetCheckedLocalInt(object, name, 1, ReplicatedDefault::Outline));
        FirstEscState outline_map;
        assert(outline_map.Update(true, true, 1, 0, "map1", true));
        assert(SetCheckedLocalInt(object, name, 0, ReplicatedDefault::Outline));
        outline.SetInteger(1);
        for (int tick = 1; tick <= 100; ++tick) {
            if (outline_map.Update(true, true, 1, static_cast<float>(tick), "map1", true))
                SetCheckedLocalInt(object, name, 0, ReplicatedDefault::Outline);
        }
        assert(outline.int_value == 1);
        assert(outline_map.Update(true, true, 1, 101, "map2", true));
        assert(SetCheckedLocalInt(object, name, 0, ReplicatedDefault::Outline));
        outline.name = "unrelated_replicated";
        assert(!SetCheckedLocalInt(object, outline.name, 0, ReplicatedDefault::Outline));
    }
    std::puts("PASS replicated outline allowlist: only two exact names and value 0; flags unchanged");
    for (const auto name : {"r_flashlightconstant", "r_flashlightfar"}) {
        Fake light;
        light.name = name;
        const int value = std::strcmp(name, "r_flashlightfar") == 0 ? kDefaultFlashlightFar : 1;
        assert(SetCheckedLocalInt(reinterpret_cast<CvarPrefix*>(&light), name, value));
        assert(light.int_value == value && light.flags == (1 << 14));
    }
    std::printf("PASS flashlight brightness 1 and reach %d use named setter with exact readback\n",
                kDefaultFlashlightFar);
    FirstEscState once_per_map;
    Fake reach;
    reach.name = "r_flashlightfar";
    auto reach_raw = reinterpret_cast<CvarPrefix*>(&reach);
    assert(once_per_map.Update(true, true, 1, 0, "map1", true));
    assert(SetCheckedLocalInt(reach_raw, reach.name, kDefaultFlashlightFar));
    reach.SetInteger(1200); // User adjustment after initial defaults.
    for (int tick = 1; tick <= 100; ++tick) {
        if (once_per_map.Update(true, true, 1, static_cast<float>(tick), "map1", true))
            SetCheckedLocalInt(reach_raw, reach.name, kDefaultFlashlightFar);
    }
    assert(reach.int_value == 1200);
    assert(once_per_map.Update(true, true, 1, 101, "map2", true));
    assert(SetCheckedLocalInt(reach_raw, reach.name, kDefaultFlashlightFar));
    assert(reach.int_value == kDefaultFlashlightFar);
    std::printf("PASS map defaults preserve manual reach 1200 for 100 ticks/ESC; next map resets %d\n",
                kDefaultFlashlightFar);
    FirstEscState fov_per_map;
    Fake cone;
    cone.name = "r_flashlightfov";
    auto cone_raw = reinterpret_cast<CvarPrefix*>(&cone);
    assert(!fov_per_map.Update(true, false, 1, 0, "map1", true));
    assert(fov_per_map.Update(true, true, 1, 1, "map1", true));
    assert(SetCheckedLocalInt(cone_raw, cone.name, kDefaultFlashlightFov));
    assert(cone.int_value == kDefaultFlashlightFov); // No ESC event required for map defaults.
    cone.SetInteger(80);
    for (int tick = 2; tick <= 101; ++tick) {
        if (fov_per_map.Update(true, true, 1, static_cast<float>(tick), "map1", true))
            SetCheckedLocalInt(cone_raw, cone.name, kDefaultFlashlightFov);
    }
    assert(cone.int_value == 80);
    assert(fov_per_map.Update(true, true, 1, 102, "map2", true));
    assert(SetCheckedLocalInt(cone_raw, cone.name, kDefaultFlashlightFov));
    assert(cone.int_value == kDefaultFlashlightFov);
    cone.SetInteger(80);
    assert(!fov_per_map.Update(true, true, 0, -1, "", true));
    assert(!fov_per_map.Update(true, true, 1, 103, "map2", true));
    assert(cone.int_value == 80); // Active metadata gap is not a map reload.
    assert(!fov_per_map.Update(true, false, 0, -1, "", true));
    assert(fov_per_map.Update(true, true, 1, 104, "map2", true));
    assert(SetCheckedLocalInt(cone_raw, cone.name, kDefaultFlashlightFov));
    assert(cone.int_value == kDefaultFlashlightFov);
    assert(!fov_per_map.Update(true, true, 1, 105, "map2", true));
    std::puts("PASS inactive/null-channel reload resets same map once; active metadata gap preserves manual value");
    std::printf("PASS map entry FOV %d without ESC; manual 80 preserved for 100 ticks; next map resets %d\n",
                kDefaultFlashlightFov, kDefaultFlashlightFov);
    FirstEscState muzzle_map;
    Fake muzzle;
    muzzle.name = "r_flashlightmuzzleflash";
    auto muzzle_raw = reinterpret_cast<CvarPrefix*>(&muzzle);
    const auto apply_muzzle = [&](const char* level) {
        if (muzzle_map.Update(true, true, 1, 1, level, true))
            assert(SetCheckedLocalInt(muzzle_raw, muzzle.name, kDefaultMuzzleFlash));
    };
    apply_muzzle("map1");
    assert(muzzle.int_value == 0);
    muzzle.SetInteger(1);
    for (int repeat = 0; repeat < 100; ++repeat) apply_muzzle("map1");
    assert(muzzle.int_value == 1);
    apply_muzzle("map2");
    assert(muzzle.int_value == 0 && muzzle.flags == (1 << 14));
    std::puts("PASS muzzle flash off on map entry without ESC, manual toggle preserved, next map restores 0");
    FirstEscState switch_map;
    Fake dynamic, punch;
    dynamic.name = "r_flashlight_attach_to_viewmodel";
    punch.name = "z_gun_vertical_punch";
    punch.flags |= 1 << 13;
    auto dynamic_raw = reinterpret_cast<CvarPrefix*>(&dynamic);
    auto punch_raw = reinterpret_cast<CvarPrefix*>(&punch);
    assert(!SetCheckedLocalInt(punch_raw, punch.name, 0));
    assert(!SetCheckedLocalInt(punch_raw, punch.name, 0, ReplicatedDefault::Outline));
    assert(!SetCheckedLocalInt(punch_raw, punch.name, 1, ReplicatedDefault::GunPunch));
    assert(!SetCheckedLocalInt(dynamic_raw, dynamic.name, 0, ReplicatedDefault::GunPunch));
    const auto apply_switches = [&](const char* level) {
        if (!switch_map.Update(true, true, 1, 1, level, true)) return;
        assert(SetCheckedLocalInt(dynamic_raw, dynamic.name, kDefaultDynamicFlashlight));
        assert(SetCheckedLocalInt(punch_raw, punch.name, kDefaultGunPunch, ReplicatedDefault::GunPunch));
    };
    apply_switches("map1");
    assert(dynamic.int_value == 0 && punch.int_value == 0);
    dynamic.SetInteger(1);
    punch.SetInteger(1);
    for (int tick = 0; tick < 100; ++tick) apply_switches("map1");
    assert(dynamic.int_value == 1 && punch.int_value == 1);
    apply_switches("map2");
    assert(dynamic.int_value == 0 && punch.int_value == 0 && punch.flags == ((1 << 14) | (1 << 13)));
    std::puts("PASS dynamic flashlight and gun punch default 0 once per map; manual values survive until next map");
    std::puts("PASS pinned x86 ConVar prefix, named local setter/readback, unchanged flags, replicated/name/null rejection");
    return 0;
}
