// Only this worker accesses the journal in pipelined mode. A receipt can
// describe a prepared mix before it is durable. The cumulative release
// index in PGQ5 is the *only* permission to publish those prepared bytes.
class CommitQueue {
    continuum::Journal& journal;
    const int64_t lead, total;
    int64_t confirmed;
    std::mutex mutex;
    std::condition_variable changed;
    std::deque<std::pair<int64_t, continuum::EventInput>> pending;
    std::exception_ptr error;
    bool stop = false;
    std::thread writer;

    void persist(int64_t index, const continuum::EventInput& event) {
        journal.append(event); // includes FlushFileBuffers / fsync
        if ((index & 255) == 255) journal.forget_prefix();
    }
    void run() noexcept {
        try {
            std::unique_lock<std::mutex> lock(mutex);
            for (;;) {
                changed.wait(lock, [&]{ return stop || !pending.empty(); });
                if (pending.empty()) return;
                // One durable barrier covers all jobs accumulated while
                // the previous flush was in flight. Never wait to form a batch.
                decltype(pending) batch;
                batch.swap(pending);
                lock.unlock();
                for (const auto& job : batch) journal.append(job.second);
                journal.flush();
                if (batch.front().first / 256 != (batch.back().first + 1) / 256)
                    journal.forget_prefix();
                lock.lock();
                confirmed = batch.back().first;
                changed.notify_all();
            }
        } catch (...) {
            std::lock_guard<std::mutex> guard(mutex);
            error = std::current_exception();
            changed.notify_all();
        }
    }

public:
    CommitQueue(continuum::Journal& j, const Arena& a, int64_t start)
        : journal(j), lead(a.lead), total(a.total), confirmed(start - 1) {
        if (lead) writer = std::thread(&CommitQueue::run, this);
    }
    ~CommitQueue() {
        if (!writer.joinable()) return;
        {
            std::lock_guard<std::mutex> guard(mutex);
            stop = true;
        }
        changed.notify_all();
        writer.join();
    }
    void wait_for(int64_t index) {
        std::unique_lock<std::mutex> lock(mutex);
        changed.wait(lock, [&]{ return error || confirmed >= index; });
        if (error) std::rethrow_exception(error);
    }
    int64_t append(int64_t index, const continuum::EventInput& event) {
        if (!lead) {
            persist(index, event);
            return index;
        }
        require(index < total, "excess pipelined frame");
        std::unique_lock<std::mutex> lock(mutex);
        if (error) std::rethrow_exception(error);
        pending.emplace_back(index, event);
        changed.notify_one();
        // Keep at most lead+1 events including the current submission.
        // Match across workers even if one disk completes early. On the
        // final frames Studio issues a distinct drain ticket per release.
        const auto through = std::max<int64_t>(-1, index - lead);
        changed.wait(lock, [&]{ return error || confirmed >= through; });
        if (error) std::rethrow_exception(error);
        return through;
    }
};
