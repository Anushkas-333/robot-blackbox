#include <iostream>
#include <fstream>
#include <array>
#include <iomanip>

struct Record {
    int id;
    double score;
    int arrival;
};

int main() {
    std::ifstream file("results/replay.txt");

    if (!file) {
        std::cerr << "Replay file not found\n";
        return 1;
    }

    constexpr int CAPACITY = 4;

    std::array<Record, CAPACITY> buffer{};
    std::array<int, 20> labels{};

    int used = 0;
    int arrival = 0;
    int current_batch = -1;
    int total = 0;
    int retained = 0;

    auto finish_batch = [&]() {
        for (int i = 0; i < used; i++) {
            retained += labels[buffer[i].arrival];
        }
        used = 0;
        arrival = 0;
    };

    int batch, id, label;
    double score;

    while (file >> batch >> id >> score >> label) {
        if (batch != current_batch) {
            finish_batch();
            current_batch = batch;
        }

        if (arrival >= 20) {
            std::cerr << "Invalid replay batch\n";
            return 1;
        }

        labels[arrival] = label;
        total += label;

        Record incoming{id, score, arrival++};

        if (used < CAPACITY) {
            buffer[used++] = incoming;
        } else {
            int worst = 0;

            for (int i = 1; i < CAPACITY; i++) {
                if (buffer[i].score < buffer[worst].score ||
                    (buffer[i].score == buffer[worst].score &&
                     buffer[i].arrival > buffer[worst].arrival)) {
                    worst = i;
                }
            }

            if (incoming.score > buffer[worst].score) {
                buffer[worst] = incoming;
            }
        }
    }

    finish_batch();

    std::cout << "Collisions retained: " << retained << "\n";
    std::cout << "Total collisions: " << total << "\n";

    if (total > 0) {
        std::cout << std::fixed << std::setprecision(2)
                  << "Retention: " << 100.0 * retained / total
                  << "%\n";
    }

    std::cout << "Recorder metadata memory: "
              << sizeof(buffer) << " bytes\n";
}