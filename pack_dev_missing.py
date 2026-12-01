"""One separate operational recovery for an input with no usable baseline response."""
import sys
from pathlib import Path
from engineering_study import BASE, read, sha
from pack_dev_stage import Driver, ROOT, deliver, once


def recover(offline=False):
    label="missing-C4X01"
    prefix=ROOT/"calls"
    before=[f for f in prefix.glob("*.request.json") if not f.name.startswith(label)]
    absent=[f.stem for f in (ROOT/"events").glob("base-*.json") if read(f)["raw"] is None]
    assert len(before)==18 and absent==["base-C4X01"] and (ROOT/"deployment.json").exists()
    once(ROOT/"missing-protocol.json",dict(prior=91+len(before),limit=1,sample="C4X01",
         payload_sha=sha(prefix/"base-C4X01.request.json"),policy=BASE,source=sha(Path(__file__)),
         purpose="Single unchanged request for the sole missing baseline artifact after all decisions. Excluded from official scores and version selection."))
    driver=Driver(offline)
    driver.request=driver.one
    try:
        deliver(driver,label,"C4X01",BASE)
    finally:
        driver.close()
    assert read(prefix/(label+".request.json"))==read(prefix/"base-C4X01.request.json")


if __name__=="__main__":
    recover(sys.argv[1:]==["audit"])
