# NDI qualification boundary

The [Go CLI](../../trinity/concordia/README.md) provides `ndi-list` and `ndi-probe`. LAN discovery needs explicit `--allow-remote`. Supply a separate approved 64-bit runtime and check interoperability on the target network.

The earlier sender and receiver work reported 29 checks against a
test backend. The actual NDI runtime remained untested. Provision only
an approved SDK/runtime through the license holder. Do not bundle headers
or runtime binaries implicitly. Test exact source-name selection, library
identity, geometry, stride, frame lifetime and sender loss before declaring
a usable device path. Consult the current Go implementation for availability.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/concordia-ndi.md)
