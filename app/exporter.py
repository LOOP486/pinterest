import csv
import shutil
import zipfile
from pathlib import Path

from .config import CATEGORY_LABELS, EXPORT_DIR
from .db import connect


def export_search(search_id: int, only_favorites: bool = True) -> Path:
    out_dir = EXPORT_DIR / f"search_{search_id}"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    with connect() as con:
        s = con.execute("SELECT * FROM searches WHERE id=?", (search_id,)).fetchone()
        if not s:
            raise ValueError(f"search {search_id} not found")
        description = s["description"]

        cond = "AND favorited=1" if only_favorites else "AND discarded=0"
        rows = con.execute(
            f"SELECT * FROM images WHERE search_id=? {cond} ORDER BY category, id",
            (search_id,),
        ).fetchall()

    csv_path = out_dir / "manifest.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "category",
                "category_label",
                "filename",
                "source",
                "title",
                "query",
                "page_url",
                "image_url",
            ]
        )
        for r in rows:
            local = Path(r["local_path"]) if r["local_path"] else None
            filename = ""
            if local and local.exists():
                cat_dir = out_dir / r["category"]
                cat_dir.mkdir(exist_ok=True)
                dst = cat_dir / local.name
                if not dst.exists():
                    shutil.copy2(local, dst)
                filename = f"{r['category']}/{local.name}"
            w.writerow(
                [
                    r["category"],
                    CATEGORY_LABELS.get(r["category"], r["category"]),
                    filename,
                    r["source"],
                    r["title"] or "",
                    r["query"] or "",
                    r["page_url"] or "",
                    r["image_url"] or "",
                ]
            )

    (out_dir / "description.txt").write_text(description, encoding="utf-8")

    zip_path = EXPORT_DIR / f"search_{search_id}.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in out_dir.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(out_dir))

    return zip_path
