# Preview and Program interaction fixture

Open [consumer.html](consumer.html) to exercise the [local state reducer](consumer.mjs). The default feed is synthetic. Test keyboard operation, focus, pending states, duplicate commits and recovery with `node --test tests/ux-251/consumer.test.mjs`.

The [fixture manifest](fixtures/manifest.json) separates deterministic data from browser DOM, accessibility tree and screenshot observations. Refresh the deterministic file with `node tests/ux-251/consumer.mjs --export tests/ux-251/fixtures/ux-scenarios.mock.json`. These checks cover the fixture UI only. Verify a real host and [engine](../../docs/architecture/switch-authority.md) separately.
