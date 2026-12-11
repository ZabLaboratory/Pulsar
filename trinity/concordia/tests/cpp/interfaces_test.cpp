// Compile+link proof for include/concordia/interfaces.hpp.
// Asserts the hardware factories refuse explicitly (nullptr + error)
// and the implemented transports are the only ones claiming so.
#include <cassert>
#include <cstdio>
#include <string>

#include "concordia/interfaces.hpp"

int main() {
  using namespace concordia;
  std::string error;
  assert(CreateSdiGateway(error) == nullptr && !error.empty());
  assert(CreateNdiGateway(error) == nullptr && !error.empty());
  assert(CreateSt2110Gateway(error) == nullptr && !error.empty());
  assert(CreatePtpClock(error) == nullptr && !error.empty());
  int implemented = 0;
  for (const auto& d : Descriptors()) {
    if (d.implemented) ++implemented;
    else assert(d.requirements[0] != '\0');
    std::printf("%s implemented=%d clock=%s\n", d.name,
                d.implemented ? 1 : 0, d.clock_domain);
  }
  assert(implemented == 2);  // srt + rtmp only
  MediaSample s;
  s.essence = Essence::Audio;
  FrameCursor c{s.source_id, s.epoch, s.essence, s.media_time_us};
  (void)c;
  std::printf("interfaces_test OK\n");
  return 0;
}
