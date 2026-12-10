// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

// CPU policy shared by the D3D11 adapter and its hardware-free tests.
// Completion can be observed out of order, publication is strictly FIFO.
class ReadyTextureOrder {
public:
	static constexpr size_t capacity = 8;
	static constexpr size_t desired = 4;
	static constexpr uint64_t prime_timeout_ns = 250000000;
	struct Entry {
		uint64_t ordinal = 0;
		uint64_t arrival_ns = 0;
		uint64_t ready_ns = 0;
	};

	bool full() const { return count_ == capacity; }
	size_t count() const { return count_; }
	size_t head() const { return head_; }
	size_t tail() const { return (head_ + count_) % capacity; }
	const Entry &entry(size_t index) const { return entries_[index]; }
	void push(uint64_t ordinal, uint64_t now)
	{
		entries_[tail()] = {ordinal, now, 0};
		++count_;
	}
	void complete(size_t index, uint64_t now) { entries_[index].ready_ns = now; }
	size_t ready() const
	{
		size_t result = 0;
		while (result < count_ && entries_[(head_ + result) % capacity].ready_ns)
			++result;
		return result;
	}
	bool can_publish(uint64_t now)
	{
		const auto ready_count = ready();
		if (!ready_count)
			return false;
		if (!primed_ && (ready_count >= desired || now - entries_[head_].arrival_ns >= prime_timeout_ns))
			primed_ = true;
		return primed_;
	}
	Entry pop()
	{
		const auto result = entries_[head_];
		entries_[head_] = {};
		head_ = (head_ + 1) % capacity;
		--count_;
		return result;
	}
	void clear()
	{
		entries_ = {};
		head_ = count_ = 0;
		primed_ = false;
	}

private:
	std::array<Entry, capacity> entries_{};
	size_t head_ = 0;
	size_t count_ = 0;
	bool primed_ = false;
};
