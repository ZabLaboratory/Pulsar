# Hardware qualification

The gateway boundary owns capture and format admission. Verify SDI
mode, timecode, embedded audio and signal loss on the intended card. For
IP inputs validate source selection, redundant legs, packet loss and
clock state. A time service relates media to show time. A software clock
test does not establish hardware timestamping, PTP lock or genlock.

See [NDI](concordia-ndi.md) and [software timing](concordia-ptp2110-soft.md).
Record hardware, driver, format, load and failover behavior per device.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/concordia-hardware.md)
