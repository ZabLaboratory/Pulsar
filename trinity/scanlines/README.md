# Lossless Studio scanlines

The Go package in [plane.go](plane.go) packs and validates one independent BGRA
picture. A local gateway can use it with the [Studio](../studio/README.md)
source setting `"LiveRows":true` and the `--rows` driver option. No
negotiation occurs on the socket. Both peers must select this layout.

For each picture, send the little-endian uint64 show tick, one plane
and the usual stereo S16LE block. A plane contains the following fields.

| Field | Bytes | Rule |
| --- | ---: | --- |
| Total length | 4 | Unsigned little-endian, includes the prefix and bitmap |
| Bitmap | ceil(height / 8) | Bit y mod 8 of byte y / 8, least significant bit first |
| Literal rows | width × 4 each | Top down BGRA, one complete row per set bit |

Bit zero must be set. A clear bit repeats the preceding row of this
picture. Unused high bits must be zero. A plane with no equal adjacent
rows costs one bitmap and four bytes above raw size. The format does
not predict across time, reduce resolution or change channel values.

```go
plane, err := scanlines.New(width, height)
if err != nil {
    return err
}
buf := make([]byte, plane.Capacity())
if _, err := io.ReadFull(video, buf[plane.Overhead():]); err != nil {
    return err
}
n := plane.Pack(buf)
// Write the tick, buf[:n], then the corresponding PCM block.
```

Receivers call `Length` on untrusted data before using `Expand`. Keep the
validated bytes immutable. Studio and both C++ workers validate the map.
The [mixer](../mixer/README.md) consumes literals directly. Program and
multiview use the same structure. A plane may contain two consecutive
identical literals. Media digests commit to the transmitted representation.

Run `go test ./scanlines ./studio` from `trinity/`. The
[Windows probe](../windows_e2e.py) builds the [gateway fixture](testdata/gateways.go)
only when requested. It packs eight graphics inputs,
updates a stripe and colors at every tick and sends audio over eight private
TCP connections. This traffic is easier to compress than camera footage.
Use the separate raw TCP probe and representative content before selecting
an input profile.
