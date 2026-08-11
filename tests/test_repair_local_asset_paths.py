
from scripts import repair_local_asset_paths


def test_replacement_preserves_data_relative_suffix(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    target = data_dir / "uploads" / "book.pdf"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"pdf")
    monkeypatch.setattr(repair_local_asset_paths, "DATA_DIR", data_dir)

    replacement = repair_local_asset_paths.replacement_for(
        "/old/checkout/data/uploads/book.pdf"
    )

    assert replacement == str(target)


def test_repair_value_leaves_ambiguous_basename_unchanged(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    for folder in ("a", "b"):
        path = data_dir / folder / "book.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"pdf")
    monkeypatch.setattr(repair_local_asset_paths, "DATA_DIR", data_dir)

    original = {"file_path": "/old/location/book.pdf"}

    assert repair_local_asset_paths.repair_value(original) == (original, 0)
