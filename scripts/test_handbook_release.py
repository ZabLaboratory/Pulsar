"""Versioned builds must keep the previous download verifiable until promotion."""
import json
from unittest.mock import patch

import pytest

import handbook


def check_with(overrides):
    read = handbook.read
    with patch.object(handbook, "read", lambda path: overrides[path] if path in overrides else read(path)):
        handbook.check_release()


def test_checked_in_release():
    check_with({})


@pytest.mark.parametrize("release", ["", "5.0.0-rc", "0.0.0", "999.0.0"])
def test_malformed_or_distant_inventory(release):
    with pytest.raises(ValueError):
        check_with({"docs/RELEASE_VERSION": release})


def test_mixed_checksums():
    with pytest.raises(ValueError, match="inventory"):
        check_with({"docs/SHA256SUMS": handbook.read("docs/SHA256SUMS").replace("-full-v", "-full-v0.")})


@pytest.mark.parametrize("name", ["pulsar-bundle", "pulsar-bundle-full"])
@pytest.mark.parametrize("locked", [False, True])
def test_stale_client_pin(name, locked):
    key = f"packages/{name}"
    path = "package-lock.json" if locked else f"{key}/package.json"
    data = json.loads(handbook.read(path))
    entry = data["packages"][key] if locked else data
    entry["dependencies"]["@clodocapeo/pulsar-client"] = "0.0.0"
    with pytest.raises(ValueError, match="matching client"):
        check_with({path: json.dumps(data)})
