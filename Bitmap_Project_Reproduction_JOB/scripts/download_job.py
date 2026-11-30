from pathlib import Path
import tarfile
import urllib.request

URL = "https://event.cwi.nl/da/job/imdb.tgz"
PROJECT = Path(__file__).resolve().parents[1]
DATA = PROJECT / "data"
ARCHIVE = DATA / "imdb.tgz"
DEST = DATA / "job-data"

def main():
    DATA.mkdir(parents=True, exist_ok=True)
    if not ARCHIVE.exists():
        print("Downloading JOB IMDb archive...")
        urllib.request.urlretrieve(URL, ARCHIVE)
    DEST.mkdir(parents=True, exist_ok=True)
    with tarfile.open(ARCHIVE, "r:gz") as archive:
        archive.extractall(DEST)
    candidates = list(DEST.rglob("title.csv"))
    if not candidates:
        raise FileNotFoundError("title.csv was not found after extraction.")
    print("title.csv:", candidates[0])

if __name__ == "__main__":
    main()
