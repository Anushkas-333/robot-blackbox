#include <array>
#include <cmath>
#include <algorithm>

std::array<float, 5> extract_features(
    const std::array<float, 1024>& signal
) {
    double sum = 0;
    double squared_sum = 0;
    float max_change = 0;

    for (int i = 0; i < 1024; i++) {
        sum += signal[i];
        squared_sum += double(signal[i]) * signal[i];

        if (i > 0) {
            max_change = std::max(
                max_change,
                std::abs(signal[i] - signal[i - 1])
            );
        }
    }

    double mean = sum / 1024;
    double variance = 0;

    for (float value : signal) {
        variance += (value - mean) * (value - mean);
    }

    auto limits = std::minmax_element(
        signal.begin(), signal.end()
    );

    return {
        float(mean),
        float(std::sqrt(variance / 1024)),
        float(std::sqrt(squared_sum / 1024)),
        *limits.second - *limits.first,
        max_change
    };
}