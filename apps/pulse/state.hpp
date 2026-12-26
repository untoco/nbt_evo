#pragma once
#include <stdint.h>

struct State {
    int rpm;
    bool stop;

    void update(int32_t rotation, bool back) {
        stop = stop || back;
        const int64_t next = rpm + 100LL * rotation;
        rpm = next < 0 ? 0 : next > 7000 ? 7000 : static_cast<int>(next);
    }
};
