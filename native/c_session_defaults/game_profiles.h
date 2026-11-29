#pragma once

// Each pair was reviewed against the same x86 engine slots and ConVar layout.
// Never combine an engine with the client from another profile.
struct GameProfile {
    const char* engine_sha256;
    const char* client_sha256;
};
inline constexpr GameProfile kGameProfiles[] = {
    {"8a6d468059394bf4cfce32f11dcba12ef45de88da1373084d5a2916d0bf7ba86",
     "c0a8e1e88f7312db11bcfd4b0ec574d224a34b2d9a615d6088b28335eeb4af1f"},
    {"d451800729322f25bfc65d58a408edb4f4243a8ea8c26fabccbba4bc7ecc1db3",
     "4d01ed9fb856d57ce549b8587c386f361083ee581b001295fac0eff4c835d52d"},
};
