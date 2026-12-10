// SPDX-License-Identifier: GPL-2.0-or-later
#include "../ready-texture-order.hpp"
#include <cstdio>

#define CHECK(condition) do { if (!(condition)) { std::fprintf(stderr, "line %d: %s\n", __LINE__, #condition); return 1; } } while (false)

int main()
{
	ReadyTextureOrder queue;
	CHECK(!queue.can_publish(1));
	queue.push(1, 100);
	CHECK(queue.ready() == 0);
	CHECK(!queue.can_publish(ReadyTextureOrder::prime_timeout_ns + 100));
	queue.complete(queue.head(), 200);
	CHECK(!queue.can_publish(ReadyTextureOrder::prime_timeout_ns + 99));
	CHECK(queue.can_publish(ReadyTextureOrder::prime_timeout_ns + 100));
	CHECK(queue.pop().ordinal == 1);
	CHECK(!queue.can_publish(1000000000)); // stable output repeats externally
	queue.push(2, 1000000001);
	queue.complete(queue.head(), 1000000002);
	CHECK(queue.can_publish(1000000002)); // isolated updates need no second prefill
	CHECK(queue.pop().ordinal == 2);
	queue.clear();
	for (uint64_t id = 1; id <= ReadyTextureOrder::capacity; ++id)
		queue.push(id, id);
	CHECK(queue.full());
	queue.complete(1, 11); // later completion cannot overtake the first capture
	CHECK(queue.ready() == 0);
	CHECK(!queue.can_publish(1000000000));
	for (size_t i = 0; i < ReadyTextureOrder::desired; ++i)
		queue.complete(i, 100 + i);
	CHECK(queue.ready() == 4);
	CHECK(queue.can_publish(200)); // four ready captures prime without a 250ms wait
	for (uint64_t id = 1; id <= 4; ++id)
		CHECK(queue.pop().ordinal == id);
	CHECK(!queue.can_publish(500));
	for (uint64_t id = 9; id <= 12; ++id) {
		queue.complete(queue.tail(), 500 + id);
		// push initializes readiness; the GPU adapter completes after submitting.
		queue.push(id, id);
	}
	CHECK(queue.full());
	for (size_t i = 0; i < ReadyTextureOrder::capacity; ++i)
		queue.complete(i, 1000 + i);
	for (uint64_t id = 5; id <= 12; ++id) {
		CHECK(queue.can_publish(2000));
		CHECK(queue.pop().ordinal == id); // ring wrap preserves all admitted captures
	}
	queue.push(13, 3000);
	queue.clear();
	CHECK(queue.count() == 0 && queue.ready() == 0);
	queue.push(14, 3001);
	queue.complete(queue.head(), 3002);
	CHECK(!queue.can_publish(3002)); // resize/recreate resets priming
	std::puts("ready-texture-order: passed");
	return 0;
}
