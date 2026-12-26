#include "state.hpp"
#include <assert.h>

int main() {
    State state = {3200, false};
    state.update(2, false);
    assert(state.rpm == 3400 && !state.stop);
    state.update(INT32_MAX, false);
    assert(state.rpm == 7000);
    state.update(INT32_MIN, true);
    assert(state.rpm == 0 && state.stop);
    state.update(1, false);
    assert(state.stop);
}
