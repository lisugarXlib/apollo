import pytest

from src import models
from src.utils.identity_merge import merge_car_identity


def test_merge_car_identity_migrates_user_assets(db):
    db.add(models.HotWheelsCar(id="old", name="Old Car"))
    db.add(models.HotWheelsCar(id="canonical", name="Canonical Car"))
    db.add(models.UserGarage(id="garage-1", user_id="user-1", car_id="old", quantity=1))
    db.add(models.UserWishlist(id="wish-1", user_id="user-1", car_id="old"))
    db.add(models.CarImage(id="image-1", car_id="old", source="crawler"))
    db.add(models.GarageImage(id="garage-image-1", garage_item_id="garage-1", car_id="old", user_id="user-1", image_path="x.jpg"))
    db.commit()

    alias = merge_car_identity(db, "old", "canonical", "Parsed identity correction", "admin@example.com")

    assert alias.old_car_id == "old"
    assert alias.canonical_car_id == "canonical"
    assert alias.garage_rows_migrated == 1
    assert alias.wishlist_rows_migrated == 1
    assert alias.car_images_migrated == 1
    assert alias.garage_images_migrated == 1
    assert db.query(models.UserGarage).filter_by(id="garage-1").one().car_id == "canonical"
    assert db.query(models.UserWishlist).filter_by(id="wish-1").one().car_id == "canonical"
    assert db.query(models.HotWheelsCar).filter_by(id="old").one().is_archived is True
    audit = db.query(models.DataSyncAuditLog).filter_by(action="car_identity_merge").one()
    assert audit.status == "success"
    assert audit.actor == "admin@example.com"
    assert audit.garage_rows_affected == 1
    assert audit.wishlist_rows_affected == 1


def test_merge_car_identity_rejects_missing_canonical_without_changes(db):
    db.add(models.HotWheelsCar(id="old", name="Old Car"))
    db.add(models.UserGarage(id="garage-1", user_id="user-1", car_id="old", quantity=1))
    db.flush()

    with pytest.raises(ValueError, match="canonical_car_id 'missing' does not exist"):
        merge_car_identity(db, "old", "missing", "Bad merge", "admin@example.com")

    assert db.query(models.UserGarage).filter_by(id="garage-1").one().car_id == "old"
    assert db.query(models.CarIdentityAlias).count() == 0


def test_merge_car_identity_rejects_archived_canonical(db):
    db.add(models.HotWheelsCar(id="old", name="Old Car"))
    db.add(models.HotWheelsCar(id="canonical", name="Canonical Car", is_archived=True))
    db.commit()

    with pytest.raises(ValueError, match="canonical_car_id 'canonical' is archived or deprecated"):
        merge_car_identity(db, "old", "canonical", "Bad merge", "admin@example.com")

    assert db.query(models.CarIdentityAlias).count() == 0


def test_merge_car_identity_rejects_deprecated_canonical(db):
    db.add(models.HotWheelsCar(id="old", name="Old Car"))
    db.add(models.HotWheelsCar(id="canonical", name="Canonical Car", is_deprecated=True))
    db.commit()

    with pytest.raises(ValueError, match="canonical_car_id 'canonical' is archived or deprecated"):
        merge_car_identity(db, "old", "canonical", "Bad merge", "admin@example.com")

    assert db.query(models.CarIdentityAlias).count() == 0


def test_merge_car_identity_rejects_old_car_that_is_already_an_alias(db):
    db.add(models.HotWheelsCar(id="old", name="Old Car"))
    db.add(models.HotWheelsCar(id="middle", name="Middle Car"))
    db.add(models.HotWheelsCar(id="canonical", name="Canonical Car"))
    db.add(models.CarIdentityAlias(id="alias-1", old_car_id="old", canonical_car_id="middle", reason="First merge"))
    db.commit()

    with pytest.raises(ValueError, match="old_car_id 'old' has already been merged"):
        merge_car_identity(db, "old", "canonical", "Second merge", "admin@example.com")

    assert db.query(models.CarIdentityAlias).count() == 1


def test_merge_car_identity_rejects_canonical_that_is_already_an_alias(db):
    db.add(models.HotWheelsCar(id="old", name="Old Car"))
    db.add(models.HotWheelsCar(id="canonical", name="Canonical Car"))
    db.add(models.HotWheelsCar(id="new-canonical", name="New Canonical Car"))
    db.add(models.CarIdentityAlias(
        id="alias-1",
        old_car_id="canonical",
        canonical_car_id="new-canonical",
        reason="Canonical was already merged",
    ))
    db.commit()

    with pytest.raises(ValueError, match="canonical_car_id 'canonical' has already been merged"):
        merge_car_identity(db, "old", "canonical", "Chain merge", "admin@example.com")

    assert db.query(models.CarIdentityAlias).count() == 1


def test_merge_car_identity_rejects_reverse_alias_cycle(db):
    db.add(models.HotWheelsCar(id="old", name="Old Car"))
    db.add(models.HotWheelsCar(id="canonical", name="Canonical Car"))
    db.add(models.CarIdentityAlias(
        id="alias-1",
        old_car_id="canonical",
        canonical_car_id="old",
        reason="Reverse merge",
    ))
    db.commit()

    with pytest.raises(ValueError, match="Merge would create a car identity alias cycle"):
        merge_car_identity(db, "old", "canonical", "Cycle merge", "admin@example.com")

    assert db.query(models.CarIdentityAlias).count() == 1
