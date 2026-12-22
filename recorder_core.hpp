#pragma once
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>

constexpr std::size_t Samples = 1024;
constexpr std::size_t Capacity = 4;
constexpr std::size_t QueueCapacity = 4;
using Clip = std::array<float, Samples>;
struct Record {
    int id = -1;
    int arrival = 0;
    std::int8_t score = 0;
    Clip samples{};
};

// Fixed-capacity recording policy. Equal scores favor the earlier arrival.
class Recorder {
public:
    void offer(const Record& incoming) {
        if (used_ < records_.size()) {
            records_[used_++] = incoming;
            return;
        }
        auto worst = std::min_element(records_.begin(), records_.end(),
            [](const Record& a, const Record& b) {
                if (a.score != b.score) return a.score < b.score;
                return a.arrival > b.arrival;
            });
        if (incoming.score > worst->score) *worst = incoming;
    }
    const Record& get(std::size_t index) const { return records_.at(index); }
    std::size_t size() const { return used_; }
    void clear() { used_ = 0; }
private:
    std::array<Record, Capacity> records_{};
    std::size_t used_ = 0;
};

// Bounded FIFO. A hardware pipeline must provide synchronization externally.
class PendingQueue {
public:
    bool push(const Record& record) {
        if (size_ == records_.size()) return false;
        records_[(head_ + size_) % records_.size()] = record;
        ++size_;
        return true;
    }
    bool pop(Record& record) {
        if (size_ == 0) return false;
        record = records_[head_];
        head_ = (head_ + 1) % records_.size();
        --size_;
        return true;
    }
    std::size_t size() const { return size_; }
private:
    std::array<Record, QueueCapacity> records_{};
    std::size_t head_ = 0, size_ = 0;
};

