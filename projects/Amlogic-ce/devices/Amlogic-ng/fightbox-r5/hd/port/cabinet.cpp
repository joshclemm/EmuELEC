// EmuELEC frontend for the existing Offroad HD 1.1 player.
#include "machine/leland/offroad_machine.h"
#include "recomp/runtime.h"
#include "core/sha1.h"
#include "present/presenter.h"
#include <SDL3/SDL.h>
#include <minizip/unzip.h>
#include <linux/input.h>
#include <fcntl.h>
#include <unistd.h>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <thread>
#include <stdexcept>
#include <map>

namespace fs = std::filesystem;
using namespace offroad;
using namespace offroad::leland;
using Clock = std::chrono::steady_clock;
namespace offroad {
bool ShaderChain::loaded() const { return false; }
SDL_Texture *ShaderChain::run(SDL_Texture *, int, int, int, int, std::uint64_t) { return nullptr; }
} // namespace offroad
static void check(bool ok, const std::string &message) {
    if (!ok)
        throw std::runtime_error(message);
}
static Romset readGame(GameVersion version, const fs::path &path) {
    const auto &set = game_set(version);
    auto file = unzOpen64(path.c_str());
    check(file != nullptr, "Cannot read " + path.string());
    std::unique_ptr<void, decltype(&unzClose)> owner(file, unzClose);
    std::map<std::string, std::vector<uint8_t>> chips;
    int pos = unzGoToFirstFile(file);
    for (int j = 0; j < 100 && pos == UNZ_OK; ++j, pos = unzGoToNextFile(file)) {
        unz_file_info64 info{};
        check(unzGetCurrentFileInfo64(file, &info, nullptr, 0, nullptr, 0, nullptr, 0) == UNZ_OK,
              "ZIP member error");
        if (!info.uncompressed_size || info.uncompressed_size > 65536)
            continue;
        std::vector<uint8_t> data(info.uncompressed_size);
        check(unzOpenCurrentFile(file) == UNZ_OK, "Cannot open ZIP member");
        size_t i = 0;
        while (i < data.size()) {
            int n = unzReadCurrentFile(file, data.data() + i, data.size() - i);
            check(n > 0, "Truncated ZIP member");
            i += n;
        }
        check(unzCloseCurrentFile(file) == UNZ_OK, "Bad CRC");
        auto key = Sha1::hex(data.data(), data.size());
        chips.emplace(key, std::move(data));
    }
    auto r = Romset::blank(version);
    for (const auto &entry : *set.entries) {
        auto &region = r.region(entry.region);
        auto match = chips.find(entry.sha1);
        if (match == chips.end() && entry.region == Region::Eeprom) {
            std::fill(region.begin(), region.end(), 0xff);
            continue;
        }
        check(match != chips.end() && match->second.size() == entry.size,
              std::string("Missing chip ") + entry.name);
        for (size_t i = 0; i < entry.size; i++)
            region.at(entry.offset + i * (entry.kind == LoadKind::Plain ? 1 : 2)) =
                match->second[i];
    }
    return r;
}
struct Engines {
    recomp::Compiler compiler;
    std::unique_ptr<recomp::Runtime> cpu[2];
    void start(OffroadMachine &board, const fs::path &root) {
        if (!compiler.load(root.string() + "/"))
            throw std::runtime_error(compiler.error());
        for (int n = 0; n < 2; n++) {
            cpu[n] = std::make_unique<recomp::Runtime>(board.code_layout(n));
            std::string error;
            if (!cpu[n]->build(compiler, {}, &error))
                throw std::runtime_error(error);
            SDL_Log("CPU %d: %zu instructions translated", n, cpu[n]->instruction_count());
        }
        for (int n = 0; n < 2; n++)
            board.set_runtime(n, cpu[n].get());
    }
};
struct Display {
    SDL_Surface *target = nullptr;
    SDL_Window *window = nullptr;
    SDL_Renderer *r = nullptr;
    SDL_AudioDeviceID audio = 0;
    int w = 1280, h = 1024;
    bool primed = false;
    void open(bool headless) {
        if (headless) {
            if (SDL_Init(SDL_INIT_TIMER) != 0)
                throw std::runtime_error(SDL_GetError());
            target = SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, SDL_PIXELFORMAT_ARGB8888);
            if (!target)
                throw std::runtime_error(SDL_GetError());
            r = SDL_CreateSoftwareRenderer(target);
        } else {
            if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_EVENTS | SDL_INIT_TIMER) != 0)
                throw std::runtime_error(SDL_GetError());
            SDL_DisplayMode dm{};
            if (SDL_GetCurrentDisplayMode(0, &dm) == 0 && dm.w > 0 && dm.h > 0) {
                w = dm.w;
                h = dm.h;
            }
            window = SDL_CreateWindow("Offroad HD", 0, 0, w, h, SDL_WINDOW_FULLSCREEN_DESKTOP);
            if (!window)
                throw std::runtime_error(SDL_GetError());
            SDL_ShowCursor(SDL_DISABLE);
            r = SDL_CreateRenderer(window, -1, SDL_RENDERER_ACCELERATED);
        }
        if (!r)
            throw std::runtime_error(SDL_GetError());
        SDL_RendererInfo ri{};
        SDL_GetRendererInfo(r, &ri);
        SDL_GetRendererOutputSize(r, &w, &h);
        SDL_Log("Video %s %s %d x %d", headless ? "memory" : SDL_GetCurrentVideoDriver(), ri.name,
                w, h);
        SDL_SetRenderDrawColor(r, 0, 0, 0, 255);
        SDL_RenderClear(r);
        SDL_RenderPresent(r);
        if (!headless && SDL_InitSubSystem(SDL_INIT_AUDIO) == 0) {
            SDL_AudioSpec spec{};
            spec.freq = 48000;
            spec.format = AUDIO_S16SYS;
            spec.channels = 2;
            spec.samples = 1024;
            audio = SDL_OpenAudioDevice(nullptr, 0, &spec, nullptr, 0);
        }
        if (!headless)
            SDL_Log("Audio %s", audio ? SDL_GetCurrentAudioDriver() : SDL_GetError());
    }
    void mute() {
        if (audio) {
            SDL_PauseAudioDevice(audio, 1);
            SDL_ClearQueuedAudio(audio);
            primed = false;
        }
    }
    void queue(const std::vector<float> &samples) {
        if (!audio || samples.empty())
            return;
        auto bytes = SDL_GetQueuedAudioSize(audio);
        if (bytes > 4800 * 4)
            return;
        if (primed && !bytes) {
            SDL_PauseAudioDevice(audio, 1);
            primed = false;
        }
        std::vector<short> out(samples.size() * 2);
        for (size_t i = 0; i < samples.size(); ++i)
            out[i * 2] = out[i * 2 + 1] = short(std::clamp(samples[i] * 0.6f, -1.f, 1.f) * 32767);
        SDL_QueueAudio(audio, out.data(), out.size() * 2);
        if (!primed && SDL_GetQueuedAudioSize(audio) > 2048 * 4) {
            primed = true;
            SDL_PauseAudioDevice(audio, 0);
        }
    }
    ~Display() {
        if (audio)
            SDL_CloseAudioDevice(audio);
        if (r)
            SDL_DestroyRenderer(r);
        if (window)
            SDL_DestroyWindow(window);
        if (target)
            SDL_FreeSurface(target);
    }
};
struct Device {
    const char *path;
    int fd = -1;
    bool held[KEY_CNT]{};
    Uint32 retry = 0;
    template <class Fn> void readEvents(Fn apply) {
        if (fd < 0) {
            auto now = SDL_GetTicks();
            if (retry && SDL_TICKS_PASSED(retry, now))
                return;
            fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
            retry = now + 900;
            if (fd < 0)
                return;
            SDL_Log("Input connected: %s", path);
        }
        input_event events[64];
        for (int batch = 0; batch < 16; ++batch) {
            auto bytes = read(fd, events, sizeof(events));
            if (bytes < 0 && (errno == EAGAIN || errno == EINTR))
                break;
            if (bytes <= 0) {
                close(fd);
                fd = -1;
                std::fill_n(held, KEY_CNT, false);
                break;
            }
            for (size_t i = 0; i < size_t(bytes) / sizeof(input_event); i++) {
                auto e = events[i];
                if (e.type == EV_KEY && e.code < KEY_CNT)
                    held[e.code] = e.value != 0;
                apply(e);
            }
        }
    }
    ~Device() {
        if (fd >= 0)
            close(fd);
    }
};
struct Controls {
    Device wheel{"/dev/input/by-id/usb-Arduino_LLC_Arduino_Leonardo_HIDGDHIDLD-if02-event-mouse"};
    Device pad{"/dev/input/by-id/usb-Arduino_LLC_Arduino_Leonardo_HIDGDHIDLD-if03-event-joystick"};
    Device pedals{"/dev/input/by-id/usb-055a_0998-event-kbd"};
    bool hd = true, quit = false, paused = false;
    float clicks = 0;
    int coin = 0, tap = 0;
    void poll() {
        SDL_Event e;
        while (SDL_PollEvent(&e)) {
            if (e.type == SDL_QUIT)
                quit = true;
            if (e.type == SDL_KEYDOWN && !e.key.repeat) {
                switch (e.key.keysym.scancode) {
                case SDL_SCANCODE_ESCAPE:
                    quit = true;
                    break;
                case SDL_SCANCODE_P:
                    paused = !paused;
                    break;
                case SDL_SCANCODE_H:
                    hd = !hd;
                    break;
                case SDL_SCANCODE_5:
                    coin = 6;
                    break;
                case SDL_SCANCODE_RETURN:
                case SDL_SCANCODE_SPACE:
                    tap = 4;
                    break;
                default:
                    break;
                }
            }
        }
        wheel.readEvents([&](const input_event &e) {
            if (e.type == EV_REL && e.code == REL_X)
                clicks += e.value;
        });
        pad.readEvents([&](const input_event &e) {
            if (e.type != EV_KEY || e.value != 1)
                return;
            if (pad.held[BTN_C] && pad.held[BTN_NORTH]) {
                quit = true;
                return;
            }
            if (e.code == BTN_NORTH)
                coin = 6;
            if (e.code == BTN_EAST || e.code == BTN_C)
                tap = 4;
            if (e.code == BTN_TL2)
                paused = !paused;
            if (e.code == BTN_TR2)
                hd = !hd;
        });
        pedals.readEvents([&](const input_event &e) {
            if (e.type == EV_KEY && e.code == KEY_X && e.value == 1)
                tap = 4;
        });
        if (paused) {
            clicks = 0;
            coin = tap = 0;
        }
    }
    MachineInputs get() {
        auto key = SDL_GetKeyboardState(nullptr);
        MachineInputs in{};
        in.coin[0] = coin > 0;
        if (coin)
            --coin;
        auto &p = in.player[0];
        p.nitro = tap > 0 || pad.held[BTN_EAST] || pedals.held[KEY_X] || key[SDL_SCANCODE_SPACE];
        if (tap)
            --tap;
        p.pedal = pad.held[BTN_SOUTH] || pedals.held[KEY_M] || key[SDL_SCANCODE_W] ? 255 : 0;
        int dir = int(key[SDL_SCANCODE_RIGHT]) - int(key[SDL_SCANCODE_LEFT]);
        p.dial_counts = std::clamp(0.07f * clicks + 6.f * dir, -24.f, 24.f);
        clicks = 0;
        return in;
    }
};
static void preload(OffroadMachine &board, HdScenes &art) {
    auto m = board.master_ram();
    const auto next = coming_layouts(m, board.master_rom(), *board.map());
    const bool pak = board.version() == GameVersion::TrackPak;
    art.expect(
        {track_view(m[ram::kLayout], pak), track_view(next[0], pak), track_view(next[1], pak)});
}
static void draw(Display &d, Presenter &presenter, bool hd) {
    auto s = PresentSettings::original();
    s.scale = ScaleMode::Fit;
    s.hd_tiles = hd;
    SDL_SetRenderDrawColor(d.r, 0, 0, 0, 255);
    SDL_RenderClear(d.r);
    presenter.draw(s, 1.);
}
static std::vector<Uint32> capture(Display &d, const fs::path &file = {}) {
    std::vector<Uint32> pixels(d.w * d.h);
    check(SDL_RenderReadPixels(d.r, nullptr, SDL_PIXELFORMAT_ARGB8888, pixels.data(), 4 * d.w) == 0,
          "Cannot read back frame");
    if (!file.empty()) {
        SDL_Surface *shot = SDL_CreateRGBSurfaceWithFormatFrom(pixels.data(), d.w, d.h, 32, 4 * d.w,
                                                               SDL_PIXELFORMAT_ARGB8888);
        check(shot && IMG_SavePNG(shot, file.c_str()) == 0, "Cannot save preview");
        SDL_FreeSurface(shot);
    }
    return pixels;
}
static void verify(OffroadMachine &board, HdScenes &art, Display &d, Presenter &pres,
                   const fs::path &shot, bool live) {
    bool pak = board.version() == GameVersion::TrackPak;
    int start = -1;
    std::vector<float> samples;
    float peak = 0;
    auto begun = Clock::now();
    for (int i = 0; i < 6800; i++) {
        MachineInputs in{};
        in.coin[0] = i >= 120 && i < 126;
        in.player[0].nitro = i >= 220 && i < 224;
        in.player[0].pedal = start >= 0 ? 255 : 0;
        board.run_frame(in);
        samples.clear();
        board.drain_audio(samples);
        for (auto v : samples)
            peak = std::max(peak, std::abs(v));
        preload(board, art);
        pres.submit(board.frame());
        auto m = board.master_ram();
        auto race = GameView::read(m, *board.map());
        if (start < 0 && race.racing && race.truck[0].human && m[pak ? 0x518 : 0x515] == 4)
            start = i;
        if (start >= 0 && i == start + 90) {
            check(peak > 0 && m[0x13d] > 0, "No sound or acceleration in test");
            const auto &fb = board.frame();
            auto id = track_view(pak ? 2 : 4, pak);
            check(fb.has_sprites && scene_view(view_hash(*fb.tiles, fb.spans)) == id &&
                      art.wait(id),
                  "Missing HD scene");
            auto before = board.sync_hash();
            draw(d, pres, true);
            auto a = capture(d, shot);
            draw(d, pres, false);
            auto b = capture(d);
            size_t diff = 0;
            for (size_t j = 0; j < a.size(); j++)
                if ((a[j] & 0xffffff) != (b[j] & 0xffffff))
                    diff++;
            check(diff > a.size() / 2 && before == board.sync_hash(), "HD image validation failed");
            SDL_Log("HD OK. Race at frame %d. %zu sprites. %zu of %zu pixels changed. Sound peak "
                    "%.3f. Test %.3fs",
                    start, fb.sprites.size(), diff, a.size(), peak,
                    std::chrono::duration<double>(Clock::now() - begun).count());
            if (live) {
                Controls ctl;
                ctl.poll();
                auto t = Clock::now();
                for (int frame = 0; frame < 180; frame++) {
                    ctl.poll();
                    if (ctl.quit)
                        break;
                    in.player[0].dial_counts = frame >= 96 && frame < 116 ? 6 : 0;
                    board.run_frame(in);
                    samples.clear();
                    board.drain_audio(samples);
                    preload(board, art);
                    pres.submit(board.frame());
                    draw(d, pres, true);
                    SDL_RenderPresent(d.r);
                }
                SDL_Log("Race benchmark: %.2f fps",
                        180 / std::chrono::duration<double>(Clock::now() - t).count());
            }
            return;
        }
    }
    throw std::runtime_error("Test race did not start");
}
static int play(int argc, char **argv) {
    check(argc >= 3,
          "Usage: offroad-hd offroad|offroadt ROM-directory [--check|--screen-test preview.png]");
    std::string id = argv[1];
    check(id == "offroad" || id == "offroadt", "Unknown edition");
    const bool pak = id == "offroadt";
    const bool test = argc >= 4;
    const bool live = test && std::string(argv[3]) == "--screen-test";
    auto root = fs::canonical("/proc/self/exe").parent_path();
    auto game = readGame(pak ? GameVersion::TrackPak : GameVersion::Rev4,
                         fs::path(argv[2]) / (id + ".zip"));
    Display d;
    d.open(test && !live);
    Engines engines;
    auto machine = std::make_unique<OffroadMachine>(game);
    auto &board = *machine;
    auto save = root / "saves" / id;
    if (!test) {
        fs::create_directories(save);
        board.load_nvram(save);
    }
    HdScenes art;
    art.load(root / "art");
    for (int i = 0; i < 2 * kLayoutCount; i++)
        check(art.has(track_view(i, pak)), "Missing HD track");
    int first = coming_layouts(board.master_ram(), board.master_rom(), *board.map())[1];
    art.expect({track_view(first, pak), 0, 0});
    Presenter pres(d.r);
    pres.set_hd_scenes(&art);
    engines.start(board, root);
    board.record_tiles(true);
    if (test) {
        verify(board, art, d, pres, argc >= 5 ? argv[4] : "", live);
        return 0;
    }
    Controls input;
    std::vector<float> samples;
    for (int i = 0; i < 100; i++)
        board.run_frame({});
    board.drain_audio(samples);
    pres.submit(board.frame());
    auto period = std::chrono::duration_cast<Clock::duration>(
        std::chrono::duration<double>(1. / timing::kFrameRateHz));
    auto next = Clock::now();
    bool paused = false;
    SDL_Log("Playing %s at %.3f Hz", id.c_str(), timing::kFrameRateHz);
    while (true) {
        input.poll();
        if (input.quit)
            break;
        if (input.paused) {
            if (!paused)
                d.mute();
            paused = true;
            SDL_Delay(20);
            continue;
        }
        if (paused) {
            next = Clock::now();
            paused = false;
        }
        int count = 0;
        do {
            board.run_frame(input.get());
            samples.clear();
            board.drain_audio(samples);
            d.queue(samples);
            preload(board, art);
            pres.submit(board.frame());
            next += period;
        } while (++count < 3 && Clock::now() >= next);
        draw(d, pres, input.hd);
        SDL_RenderPresent(d.r);
        if (next + period * 2 < Clock::now())
            next = Clock::now() + period;
        std::this_thread::sleep_until(next);
    }
    d.mute();
    check(board.save_nvram(save), "Failed to save HD scores");
    return 0;
}
int main(int argc, char **argv) {
    int status = 1;
    try {
        status = play(argc, argv);
    } catch (const std::exception &e) {
        SDL_Log("Offroad HD error: %s", e.what());
    }
    SDL_Quit();
    return status;
}
