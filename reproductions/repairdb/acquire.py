"""Acquire original deposit files, never execute them. Save provenance and errors."""
import hashlib,json,urllib.request,datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parent
ENDPOINT="https://data.mendeley.com/public-api/datasets/8wjx8yb55n/files?version=1"
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"CARE-RePairDB research","Accept":"application/json, */*"}),timeout=45)
def main():
    out=ROOT/"upstream";out.mkdir(exist_ok=True)
    report={"doi":"10.17632/8wjx8yb55n.1","timestamp":datetime.datetime.now(datetime.timezone.utc).isoformat(),"endpoint":ENDPOINT,"files":[],"status":"incomplete"}
    try:
        with get(ENDPOINT) as r: raw=r.read(8*1024*1024)
        (out/"file_listing.json").write_bytes(raw)
        listing=json.loads(raw)
        if not isinstance(listing,list) or not listing: raise ValueError("No usable file listing")
        for item in listing:
            name=item["filename"]
            if Path(name).name!=name or name in (".","..","file_listing.json"): raise ValueError("Unexpected filename")
            meta=item.get("content_details") or {}
            url=meta.get("download_url") or item.get("download_url")
            if not url or not url.startswith("https://"): raise ValueError("Missing HTTPS download URL for "+name)
            h=hashlib.sha256(); size=0
            tmp=out/(name+".part")
            with get(url) as r,tmp.open("wb") as f:
                while chunk:=r.read(1024*1024):
                    size+=len(chunk)
                    if size>1024*1024*1024: raise ValueError("File exceeds 1 GiB safety limit")
                    h.update(chunk);f.write(chunk)
            tmp.replace(out/name)
            report["files"].append({"name":name,"bytes":size,"sha256":h.hexdigest(),"file_id":item.get("id")})
        report["status"]="downloaded_unreviewed"
    except Exception as e:
        report["error"]=str(e)
        raise
    finally:
        (ROOT/"acquisition_report.json").write_text(json.dumps(report,indent=2)+"\n")
if __name__=="__main__":main()
