#include "frames.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <exception>
#include <future>
#include <iostream>
#include <limits>
#include <optional>
#include <random>
#include <stdexcept>
#include <thread>
#include <utility>

namespace {

using namespace concordia::frames;

#define CHECK(test) do { if (!(test)) throw std::runtime_error( \
    std::string("check failed on line ") + std::to_string(__LINE__) + ": " #test); } while (false)

template<class Error, class Fn> void rejects(Fn fn)
{
    try {
        fn();
    } catch (const Error&) {
        return;
    }
    throw std::runtime_error("expected rejection");
}

Sample pixel(std::string name, std::uint64_t number, std::int64_t time, std::uint64_t epoch = 0)
{
    return {std::move(name), epoch, number, time, time,
            {static_cast<std::uint8_t>(number), 2, 3, 255}, {}};
}

void contract()
{
    constexpr auto end = std::numeric_limits<std::int64_t>::max();
    constexpr auto last = std::numeric_limits<std::uint64_t>::max();
    constexpr auto rate = std::numeric_limits<std::uint32_t>::max();
    CHECK((ClockMap{123, 900, 2, 3}.to_show(128) == 903));
    CHECK((ClockMap{0, 0, rate, rate}.to_show(end) == end));
    CHECK((ClockMap{end, end}.to_show(end) == end));
    rejects<std::invalid_argument>([] { ClockMap{1, 0}.to_show(0); });
    rejects<std::invalid_argument>([] { ClockMap{0, -1}.to_show(0); });
    rejects<std::invalid_argument>([] { ClockMap{0, 0, 1, 0}.to_show(0); });
    rejects<std::invalid_argument>([] { ClockMap{0, 0, 0, 1}.to_show(0); });
    rejects<std::overflow_error>([=] { ClockMap{0, 0, 2, 1}.to_show(end); });
    rejects<std::overflow_error>([=] { ClockMap{0, end, 3, 2}.to_show(1); });

    rejects<std::invalid_argument>([] { Registry bad(0, 1); });
    rejects<std::invalid_argument>([] { Registry bad(1, 0); });
    rejects<std::invalid_argument>([] { Registry bad(65537, 100); });
    Registry r(2, 16);
    CHECK(!r.select("x", 0, 0).sample);
    CHECK(r.stats().sources == 0);
    rejects<std::invalid_argument>([&] { r.push(pixel("", 0, 0)); });
    rejects<std::invalid_argument>([&] { r.push(pixel(std::string(256, 'x'), 0, 0)); });
    rejects<std::invalid_argument>([&] { r.push(pixel(std::string("x\0y", 3), 0, 0)); });
    rejects<std::invalid_argument>([&] { r.push(pixel("x", 0, -1)); });
    rejects<std::invalid_argument>([&] { r.push({"x", 0, 0, 0, 0, {}, {}}); });
    rejects<std::invalid_argument>([&] { r.push({"x", 0, 0, 0, 0, {0, 1}, {}}); });
    rejects<std::invalid_argument>([&] { r.select("x", -1, 0); });
    rejects<std::invalid_argument>([&] { r.seek("x", 0, 0, -1); });

    r.push(pixel("x", 0, 10));
    CHECK(!r.select("x", 9, 100).sample);
    const auto first = r.select("x", 10, 0);
    CHECK(first.sample && first.sample->sequence == 0 && !first.repeated && first.skipped == 0);
    CHECK(r.select("x", 10, 0).repeated);
    CHECK(r.select("x", 13, 3).repeated);
    CHECK(!r.select("x", 13, 2).sample);
    rejects<std::invalid_argument>([&] { r.select("x", 12, 100); });
    rejects<std::invalid_argument>([&] { r.push(pixel("x", 0, 10)); });
    rejects<std::invalid_argument>([&] { r.push({"x", 0, 1, 9, 11, {}, {1}}); });
    rejects<std::invalid_argument>([&] { r.push({"x", 0, 1, 11, 9, {}, {1}}); });

    r.push(pixel("x", 1, 20));
    r.push(pixel("x", 4, 20));
    CHECK(!r.select("x", 19, 100).sample);
    const auto tie = r.select("x", 20, 0);
    CHECK(tie.sample && tie.sample->sequence == 4 && tie.skipped == 3 && !tie.repeated);
    CHECK(!r.seek("x", 0, 10, 0));
    CHECK(!r.seek("x", 1, 20, 0));
    CHECK(r.seek("x", 0, 20, 0) == tie.sample);
    CHECK(r.stats().repeated == 2 && r.stats().skipped == 3);
    CHECK(r.stats().unavailable == 3 && r.stats().stale == 1);
    r.push(pixel("x", 0, 0, 9));
    rejects<std::invalid_argument>([&] { r.push(pixel("x", 1, 42, 8)); });
    CHECK(!r.seek("x", 0, 20, 50));
    const auto reset = r.select("x", 0, 0);
    CHECK(reset.sample && reset.sample->epoch == 9 && !reset.repeated && reset.skipped == 0);
    CHECK(r.stats().evicted == 3 && r.stats().epoch_changes == 1);
    CHECK(first.sample->bgra[0] == 0 && tie.sample->bgra[0] == 4);
    r.push(pixel("x", last, end, 9));
    CHECK(r.select("x", end, 0).skipped == last - 1);
    CHECK(r.stats().skipped == last); // saturation, never wrap
    rejects<std::invalid_argument>([&] { r.push(pixel("x", 0, end, 9)); });

    std::shared_ptr<const Sample> pinned;
    {
        Registry budget(6, 16);
        budget.push(pixel("a", 0, 0));
        pinned = budget.select("a", 0, 0).sample;
        budget.push(pixel("a", 1, 1));
        budget.push(pixel("a", 2, 2));
        budget.push({"b", 0, 0, 0, 0, {}, {-42, 7}});
        CHECK(budget.stats().payload_bytes == 16);
        rejects<std::length_error>([&] { budget.push(pixel("c", 1, 1)); });
        rejects<std::length_error>([&] { budget.push({"b", 1, 0, 0, 0, {}, {1, 2, 3}}); });
        auto oversized = pixel("a", 0, 0, 1);
        oversized.pcm.reserve(1000);
        rejects<std::length_error>([&] { budget.push(std::move(oversized)); });
        CHECK(budget.stats().sources == 2 && budget.stats().epoch_changes == 0);
        CHECK(budget.stats().samples == 4 && budget.stats().evicted == 0);
        CHECK(budget.seek("a", 0, 0, 0) == pinned);
        budget.push({"a", 0, 5, 5, 5, {1, 2, 3, 255}, {1, 2, 3, 4}});
        CHECK(budget.stats().payload_bytes == 16 && budget.stats().evicted == 3);
        CHECK(budget.select("a", 5, 0).skipped == 4);
        const auto audio = budget.select("b", 0, 0);
        CHECK(audio.sample && audio.sample->pcm.at(0) == -42);
    }
    CHECK(pinned && pinned->bgra.at(3) == 255);
    Registry many(1, 2048);
    for (int i = 0; i < 256; ++i)
        many.push(pixel(std::to_string(i), 0, 0));
    rejects<std::length_error>([&] { many.push(pixel("extra", 0, 0)); });
    many.push(pixel("0", 1, 1));
    CHECK(many.stats().sources == 256 && many.stats().samples == 256);
}

void properties()
{
    std::mt19937 rng(42138);
    for (const std::size_t capacity : {1U, 2U, 7U, 32U}) {
        Registry r(capacity, capacity * 4);
        std::vector<Sample> history;
        std::optional<std::uint64_t> previous;
        std::int64_t requested = 0, time = 0;
        std::uint64_t epoch = 0, sequence = 0;
        for (int i = 0; i < 30000; ++i) {
            if (i % 997 == 0) {
                history.clear();
                previous.reset();
                requested = time = 0;
                sequence = 0;
                ++epoch;
            }
            if (history.empty() || rng() % 3 != 0) {
                time += rng() % 6;
                sequence += 1 + rng() % 3;
                history.push_back(pixel("cam", sequence, time, epoch));
                r.push(history.back());
                if (history.size() > capacity)
                    history.erase(history.begin());
            }
            requested += rng() % 4;
            const auto age = static_cast<std::int64_t>(rng() % 12);
            const auto reference = [&](std::int64_t t) -> const Sample* {
                const Sample* best = nullptr;
                for (const auto& frame : history)
                    if (frame.show_ns <= t && t - frame.show_ns <= age)
                        best = &frame;
                return best;
            };
            const auto target = static_cast<std::int64_t>(rng() % (time + 10));
            const auto probe = r.seek("cam", epoch, target, age);
            const auto* expected = reference(target);
            CHECK(bool(probe) == bool(expected));
            if (probe)
                CHECK(probe->sequence == expected->sequence);
            const auto got = r.select("cam", requested, age);
            expected = reference(requested);
            CHECK(bool(got.sample) == bool(expected));
            if (expected) {
                CHECK(got.sample->sequence == expected->sequence);
                CHECK(got.repeated == (previous == expected->sequence));
                const auto skipped = previous && *previous < expected->sequence
                    ? expected->sequence - *previous - 1 : 0;
                CHECK(got.skipped == skipped);
                previous = expected->sequence;
            } else {
                CHECK(!got.repeated && got.skipped == 0);
            }
            CHECK(r.stats().samples == history.size());
            CHECK(r.stats().payload_bytes == history.size() * 4);
        }
    }
}

void concurrent()
{
    constexpr int count = 8;
    constexpr int iterations = 4096;
    Registry r(4, count * 4 * 4);
    // A finite std::async pool can fill with readers before their writers
    // are scheduled. Give every participant its own thread and pin each
    // initial sample before releasing the entire group.
    std::promise<void> start;
    const auto gate = start.get_future().share();
    std::vector<std::thread> workers;
    workers.reserve(count * 2);
    std::atomic<bool> failed{false};
    std::exception_ptr error;
    auto launch = [&](auto work) {
        workers.emplace_back([&, work = std::move(work)]() mutable {
            gate.wait();
            try {
                work();
            } catch (...) {
                if (!failed.exchange(true))
                    error = std::current_exception();
            }
        });
    };
    try {
        for (int i = 0; i < count; ++i) {
            const auto source = std::to_string(i);
            r.push(pixel(source, 0, 0));
            auto initial = r.select(source, iterations, iterations);
            CHECK(initial.sample && initial.sample->sequence == 0);
            launch([&, source] {
                for (int n = 1; n <= iterations && !failed.load(); ++n)
                    r.push(pixel(source, n, n));
            });
            launch([&, source, pick = std::move(initial)]() mutable {
                const auto pinned = pick.sample;
                std::uint64_t sum = 0;
                while (pick.sample->sequence < iterations && !failed.load()) {
                    const auto prior = pick.sample->sequence;
                    pick = r.select(source, iterations, iterations);
                    CHECK(pick.sample && pick.sample->source == source);
                    CHECK(pick.sample->sequence >= prior);
                    CHECK(pick.sample->bgra.at(0) == static_cast<std::uint8_t>(pick.sample->sequence));
                    CHECK(pick.repeated == (prior == pick.sample->sequence));
                    if (!pick.repeated)
                        sum += 1 + pick.skipped;
                    else
                        std::this_thread::yield();
                }
                CHECK(sum == iterations && pinned->bgra.at(0) == 0);
            });
        }
    } catch (...) {
        failed = true;
        error = std::current_exception();
    }
    start.set_value();
    for (auto& worker : workers)
        worker.join();
    if (error)
        std::rethrow_exception(error);
    CHECK(r.stats().samples == count * 4);
    CHECK(r.stats().evicted == count * (iterations + 1 - 4));
}

void cadence(int count)
{
    struct Feed {
        std::int64_t numerator;
        std::int64_t denominator = 1;
        std::int64_t next = 0;
        std::int64_t last = -1;
    };
    Feed feeds[] = {{60}, {30}, {120}, {60000, 1001}, {25}, {50}, {90}, {24}};
    Registry r(4, 4 * 4 * count);
    std::uint64_t repeats = 0, skips = 0;
    for (std::int64_t t = 0; t < 36000; ++t) {
        const auto now = t * 1000000000 / 60;
        for (int i = 0; i < count; ++i) {
            auto& feed = feeds[i];
            const auto period = 1000000000 * feed.denominator;
            const auto name = std::to_string(i);
            // The producer can run two milliseconds ahead of the live cursor.
            while (feed.next * period / feed.numerator <= now + 2000000) {
                r.push(pixel(name, feed.next, feed.next * period / feed.numerator));
                ++feed.next;
            }
            // Invert the floor used by the producer to find the last eligible sample.
            const auto expected = ((now + 1) * feed.numerator - 1) / period;
            const auto pick = r.select(name, now, 42000000);
            CHECK(pick.sample && pick.sample->sequence == static_cast<std::uint64_t>(expected));
            CHECK(pick.repeated == (expected == feed.last));
            const auto gap = expected > feed.last ? expected - feed.last - 1 : 0;
            CHECK(pick.skipped == static_cast<std::uint64_t>(gap));
            repeats += pick.repeated ? 1 : 0;
            skips += pick.skipped;
            feed.last = expected;
        }
    }
    const auto stats = r.stats();
    CHECK(stats.repeated == repeats && stats.skipped == skips);
    CHECK(stats.stale == 0 && stats.unavailable == 0);
    std::cout << "sources=" << count << " ticks=36000 repeats=" << repeats
              << " skips=" << skips << '\n';
}

void load(int count, std::size_t width, std::size_t height)
{
    using Clock = std::chrono::steady_clock;
    constexpr int ticks = 240;
    const auto pixels = width * height * 4;
    constexpr std::size_t audio = 800 * 2;
    const auto limit = (pixels + audio * 2) * 4 * count;
    Registry r(4, limit);
    std::vector<std::string> names;
    for (int i = 0; i < count; ++i)
        names.push_back("camera-" + std::to_string(i));

    std::vector<double> timings;
    timings.reserve(ticks);
    const auto start = Clock::now();
    for (int t = 0; t < ticks; ++t) {
        const auto show_ns = t * 1000000000LL / 60;
        for (int i = 0; i < count; ++i) {
            const ClockMap mapping{i * 1000000LL, 0, 1000000U + static_cast<unsigned>(i), 1000000};
            const auto pts = mapping.pts_origin_ns + show_ns;
            Sample s{names[i], 0, static_cast<std::uint64_t>(t), pts, mapping.to_show(pts), {}, {}};
            s.bgra.resize(pixels, static_cast<std::uint8_t>(t + i));
            s.pcm.resize(audio, static_cast<std::int16_t>(i - t));
            r.push(std::move(s));
        }
        const auto before = Clock::now();
        for (int i = 0; i < count; ++i) {
            const auto pick = r.select(names[i], show_ns, 17000000);
            const int expected = (i == 0 || t == 0) ? t : t - 1;
            CHECK(pick.sample && pick.sample->show_ns <= show_ns);
            CHECK(pick.sample->sequence == static_cast<std::uint64_t>(expected));
            CHECK(pick.sample->bgra.back() == static_cast<std::uint8_t>(expected + i));
            CHECK(pick.sample->pcm.back() == i - expected);
            CHECK(pick.skipped == 0 && pick.repeated == (i > 0 && t == 1));
        }
        timings.push_back(std::chrono::duration<double, std::micro>(Clock::now() - before).count());
    }
    const auto seconds = std::chrono::duration<double>(Clock::now() - start).count();
    std::sort(timings.begin(), timings.end());
    const auto stats = r.stats();
    CHECK(stats.payload_bytes == limit && stats.stale == 0 && stats.unavailable == 0);
    CHECK(stats.repeated == static_cast<std::uint64_t>(count - 1));
    std::cout << width << "x" << height << " sources=" << count << " ticks=" << ticks
              << " elapsed_s=" << seconds << " payload_bytes=" << stats.payload_bytes
              << " selected=" << ticks * count << " repeats=" << stats.repeated
              << " batch_us_p50=" << timings[ticks / 2 - 1]
              << " p99=" << timings[(ticks * 99 + 99) / 100 - 1]
              << " max=" << timings.back() << '\n';
}

} // namespace

int main(int argc, char** argv)
{
    try {
        const std::string suite = argc == 2 ? argv[1] : "";
        if (suite == "contract") contract();
        else if (suite == "properties") properties();
        else if (suite == "concurrent") concurrent();
        else if (suite == "cadence") { cadence(4); cadence(8); }
        else if (suite == "load") { load(4, 640, 360); load(8, 640, 360); }
        else if (suite == "hd") { load(4, 1920, 1080); load(8, 1920, 1080); }
        else throw std::invalid_argument("specify contract, properties, concurrent, cadence, load or hd");
        std::cout << "passed " << suite << '\n';
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
