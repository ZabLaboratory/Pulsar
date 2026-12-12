// One private page-file section per show. Only descriptors travel over the
// control pipes. Each worker writes a distinct output scratch area. The
// controller copies a candidate and verifies its digest before publication.
struct Arena {
    static constexpr size_t max_count = 240 + 2 + 10; // ring, two scratch slots, commit lead
    char* base = nullptr;
    int64_t lead = 0, total = 0;
    size_t stride = 0, count = 0, output_size = 0, slot = 0;
#ifdef _WIN32
    explicit Arena(std::string path) {
        const auto* key = std::getenv("PULSAR_STUDIO_IO");
        if (!key) return;
        std::string name;
        if (std::count(key, key + std::strlen(key), ' ') == 5) {
            fields(key, name, stride, count, output_size, lead, total);
            require(lead >= 1 && lead <= 10 && total > lead && total <= (1LL<<40),
                    "invalid journal pipeline");
        } else fields(key, name, stride, count, output_size);
        require(name.size() == 32 && name.find_first_not_of("0123456789abcdef") == std::string::npos &&
                stride > 4 && stride <= limit && count >= 4 && count <= max_count &&
                output_size > 0 && output_size <= limit, "invalid arena");
        const size_t mapping = stride*count + 2*output_size;
        require(mapping <= size_t(1)<<30, "arena too large");
        const std::string object = "Local\\Pulsar5-" + name;
        auto handle = OpenFileMappingA(FILE_MAP_READ | FILE_MAP_WRITE, FALSE, object.c_str());
        require(handle != nullptr, "missing arena");
        base = static_cast<char*>(MapViewOfFile(handle, FILE_MAP_READ | FILE_MAP_WRITE, 0, 0, mapping));
        CloseHandle(handle);
        require(base != nullptr, "cannot map arena");
        const auto file = path.substr(path.find_last_of("/\\") + 1);
        slot = file.rfind("worker-1-", 0) == 0 ? 1 : 0;
    }
    ~Arena() { if (base) UnmapViewOfFile(base); }
#else
    explicit Arena(const std::string&) {}
#endif
    View input(int64_t index, View packet) const {
        if (!base) return packet;
        size_t offset = 0;
        const auto ticket = "PSM5 " + std::to_string(index);
        if (packet != ticket) {
            require(packet.substr(0, ticket.size()+1) == ticket + " ", "invalid arena tick");
            fields(packet.substr(ticket.size()+1), offset);
            require(offset <= 512 && offset < stride-4, "invalid arena offset");
        }
        const char* data = base + (index % count) * stride + offset;
        uint32_t length;
        std::memcpy(&length, data, 4);
        require(length && length <= stride-4-offset, "invalid arena length");
        return {data+4, length};
    }
    char *result() const { return base + stride*count + slot*output_size; }
};
