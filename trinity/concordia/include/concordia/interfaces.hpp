// Concordia hardware-gateway contract (C++17 mirror of
// interfaces.json). Header-only, no POSIX, no Windows API:
// compiles with MSVC, g++ and clang on either OS. There is NO
// implementation behind the hardware factories: they return nullptr
// with an explicit requirement string. Hardware media is never
// simulated. See trinity/concordia/README.md.
#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace concordia {

enum class AdmissionState { Pending, Admitted, Rejected, Lost };
enum class Health { Unknown, Ok, Degraded, Lost };
enum class Discontinuity {
  None, FormatChange, TimestampRegression, TimestampJump,
  TransportLoss, Resync
};
enum class Essence { Video, Audio };

struct SourceRef {
  std::string source_id;      // durable identity, registry-assigned
  std::string logical_name;   // operator name, e.g. "cam-07"
  std::int64_t epoch = 0;     // bumps on non-reconcilable discontinuity
  std::string clock_domain;   // "srt-mpegts-pts-90k", "ptp:<domain>", ...
  std::string format_hash;
  std::string transport;
  std::vector<std::string> redundant_legs;
  AdmissionState admission_state = AdmissionState::Pending;
  Health health = Health::Unknown;
};

struct MediaSample {
  std::string source_id;
  std::int64_t epoch = 0;
  Essence essence = Essence::Video;
  std::int64_t media_time_us = 0;  // PTS on the epoch timeline
  std::int64_t dts_us = -1;        // -1 = unknown / equal to PTS
  std::int64_t sequence = 0;       // per (source, epoch, essence)
  std::int64_t duration_us = 0;
  Discontinuity discontinuity = Discontinuity::None;
  std::string payload_locator;
  std::string payload_sha256;
};

struct FrameCursor {
  std::string source_id;
  std::int64_t epoch = 0;
  Essence essence = Essence::Video;
  std::int64_t media_time_us = 0;
};

struct Gap {
  std::string source_id;
  std::int64_t epoch = 0;
  Essence essence = Essence::Video;
  std::int64_t after_sequence = -1;
  std::int64_t missing_count = -1;  // -1 = unknown (transport loss)
  std::int64_t media_time_us = 0;
  std::string reason;
};

// A hardware gateway feeds Concordia through this sink: register the
// identity once, then push measured samples. It must never synthesize
// timestamps: media_time comes from the signal (SDI timecode/genlock,
// NDI sender clock, ST 2110 RTP+PTP).
struct ISampleSink {
  virtual ~ISampleSink() = default;
  virtual SourceRef RegisterSource(const std::string& logical_name,
                                   const std::string& clock_domain,
                                   const std::string& essence_set_json,
                                   const std::string& transport) = 0;
  virtual bool PutSample(const MediaSample& sample,
                         const std::uint8_t* payload,
                         std::size_t payload_bytes) = 0;
  virtual void RecordGap(const Gap& gap) = 0;
};

struct GatewayDescriptor {
  const char* name;
  const char* transport;
  const char* clock_domain;
  bool implemented;
  const char* requirements;  // exact hardware/SDK needed, or ""
};

inline const std::vector<GatewayDescriptor>& Descriptors() {
  static const std::vector<GatewayDescriptor> kDescriptors = {
      {"srt", "SRT/MPEG-TS (UDP)", "srt-mpegts-pts-90k", true, ""},
      {"rtmp", "RTMP/FLV->MPEG-TS (TCP)", "rtmp-mpegts-pts-90k", true, ""},
      {"sdi", "SD/HD/3G/12G-SDI", "genlock:<reference>", false,
       "DeckLink or AJA capture card + vendor SDK (DeckLink SDK / AJA "
       "NTV2) + genlock reference input + known SDI signal format"},
      {"ndi", "NDI (mDNS discovery)", "ndi:<sender-clock>", false,
       "NDI SDK (Vizrt, licence terms apply) + gigabit LAN with mDNS "
       "+ a real NDI sender"},
      {"st2110", "SMPTE ST 2110-20/-30/-40", "ptp:<domain>", false,
       "25/100 GbE PTP-timestamping NIC + ST 2059-2 grandmaster on "
       "A/B media networks + NMOS IS-04/IS-05 control"},
      {"ptp", "IEEE 1588 / ST 2059-2 clock", "ptp:<domain>", false,
       "PTP grandmaster + PHC-capable NIC/driver (ptp4l/phc2sys or "
       "vendor) + continuous offset/delay measurement"},
  };
  return kDescriptors;
}

struct PtpClockReading {
  int domain = 0;
  std::int64_t offset_ns = 0;            // measured, never assumed
  std::int64_t mean_path_delay_ns = 0;
  std::string grandmaster_id;
  bool locked = false;
};

// Hardware gateway interfaces. Implementations require the real SDK
// and hardware named in Descriptors(); the factories below therefore
// return nullptr and fill `error` -- explicit refusal, no fake frames.
struct ISdiGateway {
  virtual ~ISdiGateway() = default;
  virtual bool Start(ISampleSink& sink, std::string& error) = 0;
  virtual void Stop() = 0;
};
struct INdiGateway {
  virtual ~INdiGateway() = default;
  virtual bool Start(ISampleSink& sink, std::string& error) = 0;
  virtual void Stop() = 0;
};
struct ISt2110Gateway {
  virtual ~ISt2110Gateway() = default;
  virtual bool Start(ISampleSink& sink, std::string& error) = 0;
  virtual void Stop() = 0;
};
struct IPtpClock {
  virtual ~IPtpClock() = default;
  virtual bool Read(PtpClockReading& reading, std::string& error) = 0;
};

inline ISdiGateway* CreateSdiGateway(std::string& error) {
  error = "SDI gateway not implemented: requires DeckLink/AJA card + "
          "vendor SDK + genlock reference (see trinity/concordia/README.md)";
  return nullptr;
}
inline INdiGateway* CreateNdiGateway(std::string& error) {
  error = "NDI gateway not implemented: requires NDI SDK + gigabit LAN "
          "+ real NDI sender (see trinity/concordia/README.md)";
  return nullptr;
}
inline ISt2110Gateway* CreateSt2110Gateway(std::string& error) {
  error = "ST 2110 gateway not implemented: requires PTP NIC + ST 2059-2 "
          "grandmaster + NMOS control (see trinity/concordia/README.md)";
  return nullptr;
}
inline IPtpClock* CreatePtpClock(std::string& error) {
  error = "PTP clock not implemented: requires grandmaster + PHC NIC/"
          "driver + offset measurement (see trinity/concordia/README.md)";
  return nullptr;
}

}  // namespace concordia
