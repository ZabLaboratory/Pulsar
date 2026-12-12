// Camera frames normally travel inline. Short loops may use immutable
// content references instead. The operator supplies a local catalog by
// environment, never by a path from the incoming media stream.
class Clips {
    std::unordered_map<std::string, Bytes> frames;
    std::unordered_set<const uint8_t*> addresses;
public:
    bool owns(const uint8_t* p) const { return addresses.count(p) != 0; }
    const Bytes& get(const std::string& id, size_t picture) {
        if (frames.empty()) {
#ifdef _WIN32
            const auto* path = _wgetenv(L"PULSAR_STUDIO_CLIPS");
#else
            const auto* path = std::getenv("PULSAR_STUDIO_CLIPS");
#endif
            require(path && *path, "missing video catalog");
            std::ifstream file(std::filesystem::path(path), std::ios::binary | std::ios::ate);
            const auto size = static_cast<std::streamoff>(file.tellg());
            require(size > 0 && size <= (256LL << 20) && size % picture == 0 &&
                    size / picture <= 4096, "invalid video catalog");
            file.seekg(0);
            for (size_t i = 0; i < size_t(size)/picture; ++i) {
                Bytes bytes(picture);
                require(bool(file.read(reinterpret_cast<char*>(bytes.data()), picture)),
                        "incomplete video catalog");
                auto hash = digest(View(reinterpret_cast<const char*>(bytes.data()), picture));
                addresses.insert(bytes.data());
                require(frames.emplace(std::move(hash), std::move(bytes)).second,
                        "duplicate video catalog entry");
            }
        }
        const auto it = frames.find(id);
        require(it != frames.end(), "unknown or modified video catalog entry");
        return it->second;
    }
};
