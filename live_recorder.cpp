#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include "feature_extractor.cpp"
#include "recorder_core.hpp"
#include "results/trial_validation/board_fixture/model_config.h"

// Sends quantized feature requests to the host INT8 runtime.
std::array<std::int8_t,5> encode_clip(const Clip& clip) {
    auto features = extract_features(clip);
    std::array<std::int8_t,5> encoded{};
    for (std::size_t i=0; i<features.size(); ++i) {
        features[i] = static_cast<float>(double(features[i]) - feature_mean[i]);
        features[i] = static_cast<float>(double(features[i]) / feature_scale[i]);
        const float rounded = std::nearbyint(features[i]/input_scale + float(input_zero));
        encoded[i] = static_cast<std::int8_t>(std::clamp(rounded,-128.f,127.f));
    }
    return encoded;
}

int main() {
    try {
        const std::filesystem::path base = "results/trial_validation";
        std::ifstream order(base / "live_order.txt");
        std::ifstream raw(base / "board_fixture/raw_clips.f32", std::ios::binary);
        std::ofstream evidence(base / "live_saved.f32", std::ios::binary);
        if (!order || !raw || !evidence) throw std::runtime_error("Missing live fixture");
        Recorder recorder;
        int batch = -1, next_batch, id, arrival = 0, request_count = 0;
        auto flush = [&] {
            for (std::size_t i=0; i<recorder.size(); ++i) {
                const Record& entry = recorder.get(i);
                std::cout << "SAVED " << batch << " " << entry.id << " " << int(entry.score) << "\n";
                evidence.write(reinterpret_cast<const char*>(entry.samples.data()), sizeof(Clip));
                if (!evidence) throw std::runtime_error("Failed to save clip");
            }
            recorder.clear();
        };
        while (order >> next_batch >> id) {
            if (id < 0) throw std::runtime_error("Invalid clip ID");
            if (next_batch != batch) {
                flush();
                batch = next_batch;
                arrival = 0;
            }
            Record incoming;
            incoming.id = id;
            incoming.arrival = arrival++;
            raw.seekg(std::streamoff(id) * sizeof(Clip));
            raw.read(reinterpret_cast<char*>(incoming.samples.data()), sizeof(Clip));
            if (!raw) throw std::runtime_error("Truncated recording");
            const auto input = encode_clip(incoming.samples);
            std::cout << "INFER " << id;
            for (auto v : input) std::cout << " " << int(v);
            std::cout << std::endl;
            int result;
            if (!(std::cin >> result) || result < -128 || result > 127)
                throw std::runtime_error("Invalid inference response");
            incoming.score = static_cast<std::int8_t>(result);
            recorder.offer(incoming);
            ++request_count;
        }
        if (!order.eof() || request_count == 0) throw std::runtime_error("Invalid replay order");
        flush();
        std::cout << "DONE " << request_count << std::endl;
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << "\n";
        return 1;
    }
}

