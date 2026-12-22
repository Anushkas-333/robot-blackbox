#include <iostream>
#include <fstream>
#include <array>
#include <cmath>
#include "feature_extractor.cpp"

int main() {
    std::ifstream clips(
        "results/replay_clips.f32", std::ios::binary
    );

    std::ifstream reference(
        "results/reference_features.f32", std::ios::binary
    );

    if (!clips || !reference) {
        std::cerr << "Input files missing\n";
        return 1;
    }

    std::array<float, 1024> signal;
    std::array<float, 5> expected;

    int count = 0;
    int mismatches = 0;
    double max_error = 0;

    while (clips.read(
        reinterpret_cast<char*>(signal.data()), sizeof(signal)
    )) {
        if (!reference.read(
            reinterpret_cast<char*>(expected.data()),
            sizeof(expected)
        )) {
            return 1;
        }

        auto actual = extract_features(signal);

        for (int i = 0; i < 5; i++) {
            double error = std::abs(
                double(actual[i]) - expected[i]
            );

            max_error = std::max(max_error, error);

            if (error > 0.0001 * std::max(1.0, std::abs(double(expected[i])))) {
                mismatches++;
            }
        }
        count++;
    }

    std::cout << "Recordings tested: " << count << "\n";
    std::cout << "Feature mismatches: " << mismatches << "\n";
    std::cout << "Maximum absolute error: " << max_error << "\n";
}