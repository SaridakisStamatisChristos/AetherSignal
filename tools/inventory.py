"""Generate distribution inventory from actual installed metadata; not a legal clearance."""
from importlib.metadata import distributions
from pathlib import Path
from datetime import datetime,timezone
import argparse,hashlib,json,re,platform,sys

def main():
    p=argparse.ArgumentParser(); p.add_argument("--out",type=Path,required=True); a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    packages=[]; notices=[]
    for dist in sorted(distributions(),key=lambda d:d.metadata["Name"].lower()):
        name=dist.metadata["Name"]; version=dist.version
        spdxid="SPDXRef-"+re.sub("[^A-Za-z0-9.-]","-",name)
        license=dist.metadata.get("License-Expression") or "NOASSERTION"
        records=[]
        for f in dist.files or []:
            if "license" in str(f).lower() or "copying" in str(f).lower() or "notice" in str(f).lower():
                path=Path(dist.locate_file(f))
                if path.is_file() and path.stat().st_size<=4*2**20:
                    records.append({"path":str(f),"sha256":hashlib.sha256(path.read_bytes()).hexdigest()})
        packages.append({"name":name,"versionInfo":version,"SPDXID":spdxid,"downloadLocation":"NOASSERTION","filesAnalyzed":False,"licenseConcluded":"NOASSERTION","licenseDeclared":license,"copyrightText":"NOASSERTION"})
        notices.append({"name":name,"version":version,"license_expression":license,"license_text":dist.metadata.get("License"),"classifiers":dist.metadata.get_all("Classifier",[]),"license_files":records})
    stamp=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")
    doc={"spdxVersion":"SPDX-2.3","dataLicense":"CC0-1.0","SPDXID":"SPDXRef-DOCUMENT","name":"AetherSignal installed environment","documentNamespace":"https://aethersignal.local/sbom/"+hashlib.sha256(json.dumps(packages).encode()).hexdigest(),"creationInfo":{"created":stamp,"creators":["Tool: AetherSignal-inventory"]},"packages":packages,"relationships":[{"spdxElementId":"SPDXRef-DOCUMENT","relationshipType":"DESCRIBES","relatedSpdxElement":x["SPDXID"]} for x in packages]}
    (a.out/"sbom.spdx.json").write_text(json.dumps(doc,indent=2),encoding="utf-8")
    (a.out/"installed-notices.json").write_text(json.dumps({"platform":platform.platform(),"python":sys.version,"distributions":notices},indent=2),encoding="utf-8")
if __name__=="__main__": main()
