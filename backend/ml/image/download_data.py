"""Downloads the public datasets used to train the red-cell CNN and lays them out the way build_dataset.py expects.

Usage:  python ml/image/download_data.py <data_dir>      (about 1.6 GB; needs git and curl)

  <data_dir>/chula/{Dataset,Label}   Chula RBC-12 (GitHub, 20,697 labelled red cells in 738 smear photos)
  <data_dir>/rbcdataset/...          RBCdataset, Tyas et al. 2022 (Mendeley Data, 7,108 single red cells)
  <data_dir>/mll23/<cell type>/...   MLL23 (Zenodo 14277609, CC BY 4.0): only the 8 classes the model uses

Then:  python ml/image/build_dataset.py <data_dir> <work>/cells.npz <data_dir>/mll23
       DEVICE=mps python ml/image/train_cnn.py <work>/cells.npz <work>/out      (DEVICE=cpu if you have no GPU)
"""
import json, pathlib, subprocess, sys, urllib.request, zipfile

D = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "ml_data").resolve()
UA = "Mozilla/5.0 (research download)"
MLL_CLASSES = ["normoblast", "basophil", "lymphocyte_neoplastic", "lymphocyte_reactive", "metamyelocyte", "myelocyte", "neutrophil_band", "smudge_cell"]


def fetch(url, dest):
    if dest.exists() and dest.stat().st_size > 0:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print("downloading", url, flush=True)
    subprocess.run(["curl", "-L", "-s", "-S", "-A", UA, "--retry", "3", "-o", str(dest), url], check=True)


def main():
    D.mkdir(parents=True, exist_ok=True)
    repo = D / "chula" / "_repo"
    if not repo.exists():
        subprocess.run(["git", "clone", "--depth", "1", "https://github.com/Chula-PIC-Lab/Chula-RBC-12-Dataset.git", str(repo)], check=True)
    for name in ("Dataset", "Label"):
        link = D / "chula" / name
        if not link.exists():
            link.symlink_to(pathlib.Path("_repo") / name)
    # RBCdataset: Mendeley's per-file links sit behind a bot check; the whole-dataset zip does not
    whole = D / "_zips" / "rbcdataset_all.zip"
    fetch("https://data.mendeley.com/public-api/zip/rfdz6wfzn4/download/1", whole)
    stage = D / "_rbc_stage"
    if not stage.exists():
        zipfile.ZipFile(whole).extractall(stage)
    for z in sorted(stage.rglob("*.zip")):
        out = D / "rbcdataset" / z.stem
        if not out.exists():
            zipfile.ZipFile(z).extractall(out)
    for name in MLL_CLASSES:
        z = D / "_zips" / f"{name}.zip"
        fetch(f"https://zenodo.org/api/records/14277609/files/{name}.zip/content", z)
        out = D / "mll23" / name
        if not out.exists():
            zipfile.ZipFile(z).extractall(out)
    print("done:", D)


if __name__ == "__main__":
    main()
