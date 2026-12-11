"""Download Cook County State's Attorney case-level datasets (Cook County Open Data portal)."""
import datetime
import json
import pathlib
import urllib.request

RAW = pathlib.Path(__file__).resolve().parent.parent / "data" / "raw"
DATASETS = {
    "sentencing.csv": "tg8v-tm6u",
    "dispositions.csv": "apwk-dzx8",
}

def main():
    RAW.mkdir(parents=True, exist_ok=True)
    for name, ident in DATASETS.items():
        url = f"https://datacatalog.cookcountyil.gov/api/views/{ident}/rows.csv?accessType=DOWNLOAD"
        print(f"downloading {name} <- {url}")
        urllib.request.urlretrieve(url, RAW / name)
    # Record when each file was downloaded, so pages can cite the exact snapshot they're built from.
    stamp = datetime.date.today().isoformat()
    (RAW / "fetched.json").write_text(json.dumps({n: stamp for n in DATASETS}, indent=1))

if __name__ == "__main__":
    main()
