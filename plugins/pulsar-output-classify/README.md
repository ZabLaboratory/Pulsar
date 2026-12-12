# Classify an output failure

[The classifier](pulsar-output-classify.h) is a header-only CMake interface
shared by the [frontend](../pulsar-frontend-stub/README.md) and
[destination registry](../pulsar-multi-stream/README.md). Both call
`pulsar::classify_output_failure` with the local-output flag, libobs stop code
and last error. Consumers use `reason_class` on `OutputFailed`.

Apply these rules in order. A successful stop returns a null pointer.
A failed local-only output maps to `disconnected_local`. For network
outputs, a recognized authentication error in the text takes precedence
over the numeric code and maps to `auth_rejected`.

| Remaining stop codes | Class |
|---|---|
| −1, −6, −9 | `config_rejected` |
| −2 | `ingest_unreachable` |
| −3, −5 | `ingest_dropped` |
| −8 | `encoder_failed` |
| Any other nonzero value | `unknown` |

The class guides [diagnosis](../../docs/OPERATIONS.md). Keep `unknown` when
the evidence is ambiguous. A settled start and a later failure can both
occur for the same output. See the [event contract](../../docs/PROTOCOL.md)
and [classification tests](../../tests/output-classify-probe/).
