"""Byte-identical re-release of the entire already-exposed expanded set."""
from handoff import *
import shutil


def main():
    v = vault()
    validate(v)
    target = PI / "evidence/repeat100-20261122"
    plan = read(target / "plan.json")
    versions = target / "versions.json"
    lock = digest(versions.read_bytes())
    assert lock == read(target / "lock-digest.json")["sha256"]
    assert lock == plan["reference_versions_sha256"] == digest((OUT / "versions.json").read_bytes())
    assert all(digest((target / "source" / f).read_bytes()) == h for f, h in plan["hashes"].items())
    destination = target / "repeat-public"
    destination.mkdir(exist_ok=True)
    for name in ("tasks", "cases"):
        source = OUT / "expanded-public" / (name + ".json")
        assert digest(source.read_bytes()) == plan["reference_" + name + "_sha256"]
        assert read(source) == v["public"][name]
        dest = destination / source.name
        if not dest.exists():
            shutil.copyfile(source, dest)
        assert dest.read_bytes() == source.read_bytes()
    put(PACK / "custodian/repeat-lock-pin.json", {"versions_sha256": lock,
        "plan_sha256": digest((target / "plan.json").read_bytes())})
    put(target / "handoff.json", {"lock_sha256": lock, "commitment_sha256": digest(canon(v["public"])),
        "tasks": 20, "cases": 40, "physical_sources": 20, "new_physical_sources": 0,
        "expected_deliveries": 40, "expected_judgments": 80})
    print("Released the complete original input bytes to the locked repeat batch.")


if __name__ == "__main__":
    main()
