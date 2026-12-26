#include "state.hpp"
#include <stdio.h>
#include <unistd.h>
#include <GLES2/gl2.h>
#include "nbt/app/clock.hpp"
#include "nbt/app/lifecycle.hpp"
#include "nbt/app/log.hpp"
#include "nbt/app/video.hpp"
#include "nbt/controller/input.hpp"
#include "nbt/frontend/overlay.hpp"

namespace {
void control(void* context, const nbt_controller_wire_state&, const nbt::controller::Event& e) {
    State& state = *static_cast<State*>(context);
    state.update(e.rotation, (e.pressed & NBT_CONTROLLER_BACK) != 0);
}

void render(nbt::frontend::Overlay& ui, int w, int h, int rpm) {
    glViewport(0, 0, w, h);
    glClearColor(0.025f, 0.045f, 0.075f, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    const unsigned white = 0xf3f6faff, teal = 0x4be3c2ff, muted = 0x9caec2ff;
    const int scale = w >= 1100 && h >= 420 ? 3 : 2;
    const int margin = w / 20;
    char value[16];
    snprintf(value, sizeof(value), "%d", rpm);
    ui.begin(w, h);
    ui.text(margin, h / 10, scale, "PULSE   /   DEMO", teal);
    ui.text(margin, h / 4, 4 * scale, value, white);
    ui.text(w / 2, h / 3, scale, "RPM", muted);
    const int step = (w - 2 * margin) / 70;
    for (int i = 0; i < 70; ++i) {
        const unsigned lit = i >= 60 ? 0xff614aff : teal;
        ui.box(margin + i * step, h * 3 / 5, step - 2, h / 10,
               i * 100 < rpm ? lit : 0x243447ff);
    }
    ui.text(margin, h * 5 / 6, scale - 1, "TURN: +/- 100 RPM     BACK: EXIT", muted);
    ui.end();
}
}  // namespace

int main(int argc, char** argv) {
    nbt::app::log_init("pulse");
    nbt::app::Lifecycle lifecycle;
    const int result = lifecycle.init(argc, argv);
    if (result) return result;
    const bool show = lifecycle.is_user_mode();
    nbt::app::VideoEgl video;
    nbt::frontend::Overlay ui;
    const nbt::app::VideoConfig config = {"Pulse", 1280, 480};
    if (show && (!video.init(lifecycle.surface_id(), &config) || !ui.init())) return 1;
    State state = {3200, false};
    nbt::controller::Input controller;
    if (!lifecycle.send_ready()) return 1;
    while (!lifecycle.stopping() && !state.stop) {
        const uint64_t now = nbt::app::monotonic_ms();
        if (lifecycle.controller_fd() >= 0)
            controller.poll(lifecycle.controller_fd(), control, &state);
        bool changed = false;
        lifecycle.tick(now, "DEMO", &changed);
        if (show) {
            nbt::app::HostEvent event;
            while (video.poll_event(&event))
                if (event.type == nbt::app::HostEvent::kClose) state.stop = true;
            render(ui, video.window_width(), video.window_height(), state.rpm);
#ifdef PULSE_HOST
            static bool captured = false;
            if (!captured) {
                static unsigned char pixels[1280 * 480 * 4];
                if (video.window_width() != 1280 || video.window_height() != 480) return 2;
                glReadPixels(0, 0, 1280, 480, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
                FILE* frame = fopen("/tmp/pulse.rgba", "wb");
                if (!frame || fwrite(pixels, 1, sizeof(pixels), frame) != sizeof(pixels)) return 3;
                fclose(frame);
                captured = true;
            }
#endif
            video.swap();
        }
        const uint64_t spent = nbt::app::monotonic_ms() - now;
        usleep((spent < 33 ? 33 - spent : 1) * 1000);
    }
    ui.shutdown();
    video.shutdown();
    lifecycle.close_fds();
    return 0;
}
