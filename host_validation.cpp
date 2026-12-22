// Host-only deterministic replay and queue-overload validation.
// Inputs use measured raw torque and actual INT8 model scores generated on host.
// Ground truth is confined to the test harness; it is never used by Recorder.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>
#include "feature_extractor.cpp"
#include "results/trial_validation/board_fixture/model_config.h"

#include "recorder_core.hpp"
std::array<std::int8_t,5> encode(const Clip& clip) {
    auto f = extract_features(clip);
    std::array<std::int8_t,5> quantized{};
    for (std::size_t i = 0; i < f.size(); ++i) {
        f[i] = static_cast<float>(double(f[i]) - feature_mean[i]);
        f[i] = static_cast<float>(double(f[i]) / feature_scale[i]);
        const float rounded = std::nearbyint(f[i] / input_scale + float(input_zero));
        quantized[i] = static_cast<std::int8_t>(std::clamp(rounded, -128.f, 127.f));
    }
    return quantized;
}

struct ReplayItem { int batch, id, priority, collision; };
struct Stats {
    int clips = 0, collisions = 0, accepted = 0, dropped = 0;
    int collision_dropped = 0, retained = 0, retained_collisions = 0;
    int peak_depth = 0, max_wait_ticks = 0, input_mismatches = 0;
};

Stats simulate(const std::vector<ReplayItem>& items, std::ifstream& raw,
               std::ifstream& reference, int pause, const std::filesystem::path& out) {
    Stats stats;
    std::ofstream manifest, payload;
    if (pause == 0) {
        manifest.open(out / "clean_saved.csv");
        payload.open(out / "clean_saved.f32", std::ios::binary);
        if (!manifest || !payload) throw std::runtime_error("Cannot create evidence files");
        manifest << "batch,id,int8_score\n";
    }
    std::size_t start = 0;
    while (start < items.size()) {
        std::size_t end = start + 1;
        while (end < items.size() && items[end].batch == items[start].batch) ++end;
        Recorder recorder;
        PendingQueue queue;
        std::array<int,20> truth{};
        int tick = 0;
        auto consume = [&] {
            Record record;
            if (queue.pop(record)) {
                stats.max_wait_ticks = std::max(stats.max_wait_ticks, tick - record.arrival);
                recorder.offer(record);
            }
        };
        for (std::size_t i = start; i < end; ++i, ++tick) {
            if (tick >= int(truth.size())) throw std::runtime_error("Replay batch too large");
            const auto& item = items[i];
            if (item.id < 0 || item.priority < -128 || item.priority > 127 ||
                (item.collision != 0 && item.collision != 1))
                throw std::runtime_error("Invalid replay record");
            truth[tick] = item.collision;
            ++stats.clips;
            stats.collisions += item.collision;
            Record incoming;
            incoming.id = item.id;
            incoming.arrival = tick;
            incoming.score = static_cast<std::int8_t>(item.priority);
            raw.seekg(std::streamoff(item.id) * sizeof(Clip));
            raw.read(reinterpret_cast<char*>(incoming.samples.data()), sizeof(Clip));
            std::array<std::int8_t,5> expected{};
            reference.seekg(std::streamoff(item.id) * expected.size());
            reference.read(reinterpret_cast<char*>(expected.data()), expected.size());
            if (!raw || !reference) throw std::runtime_error("Truncated fixture");
            const auto actual = encode(incoming.samples);
            for (std::size_t j = 0; j < actual.size(); ++j)
                if (actual[j] != expected[j]) ++stats.input_mismatches;
            if (queue.push(incoming)) {
                ++stats.accepted;
            } else {
                ++stats.dropped;
                stats.collision_dropped += item.collision;
            }
            stats.peak_depth = std::max(stats.peak_depth, int(queue.size()));
            if (tick < 3 || tick >= 3 + pause) consume();
        }
        while (queue.size() != 0) {
            consume();
            ++tick;
        }
        for (std::size_t r = 0; r < recorder.size(); ++r) {
            const auto& record = recorder.get(r);
            ++stats.retained;
            stats.retained_collisions += truth.at(record.arrival);
            if (pause == 0) {
                manifest << items[start].batch << "," << record.id << "," << int(record.score) << "\n";
                payload.write(reinterpret_cast<const char*>(record.samples.data()), sizeof(Clip));
            }
        }
        start = end;
    }
    if (stats.clips != stats.accepted + stats.dropped || stats.retained > stats.accepted)
        throw std::runtime_error("Accounting mismatch");
    return stats;
}

int main() {
    try {
        const std::filesystem::path fixture = "results/trial_validation/board_fixture";
        const auto out = fixture.parent_path();
        std::ifstream index(fixture / "replay.txt");
        std::ifstream raw(fixture / "raw_clips.f32",std::ios::binary);
        std::ifstream ref(fixture / "reference_inputs.i8",std::ios::binary);
        std::ofstream csv(out / "queue_stress.csv");
        if (!index || !raw || !ref || !csv) throw std::runtime_error("Missing fixture");
        std::vector<ReplayItem> items;
        ReplayItem item{};
        while (index >> item.batch >> item.id >> item.priority >> item.collision) items.push_back(item);
        if (items.empty() || !index.eof()) throw std::runtime_error("Invalid replay file");
        csv << "pause_ticks,clips,collisions,accepted,dropped,collision_dropped,retained,retained_collisions,peak_depth,max_wait_ticks,input_mismatches,recorder_bytes,queue_bytes\n";
        for (int pause : {0,4,8,12}) {
            const Stats s = simulate(items,raw,ref,pause,out);
            csv << pause << "," << s.clips << "," << s.collisions << "," << s.accepted << "," << s.dropped
                << "," << s.collision_dropped << "," << s.retained << "," << s.retained_collisions
                << "," << s.peak_depth << "," << s.max_wait_ticks << "," << s.input_mismatches
                << "," << sizeof(Recorder) << "," << sizeof(PendingQueue) << "\n";
            std::cout << "Pause=" << pause << " ticks: lost inputs=" << s.dropped
                      << ", collision records retained=" << s.retained_collisions << "/" << s.collisions
                      << ", INT8 input mismatches=" << s.input_mismatches << "\n";
            if (s.input_mismatches) return 2;
        }
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << "\n";
        return 1;
    }
}

