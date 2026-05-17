import uuid
import json
from sqlalchemy.orm import Session

from src import models


def merge_car_identity(
    db: Session,
    old_car_id: str,
    canonical_car_id: str,
    reason: str,
    created_by: str = None,
) -> models.CarIdentityAlias:
    if old_car_id == canonical_car_id:
        raise ValueError("old_car_id and canonical_car_id must be different.")
    if not reason or not reason.strip():
        raise ValueError("reason is required.")

    old_car = db.query(models.HotWheelsCar).filter(models.HotWheelsCar.id == old_car_id).first()
    canonical_car = db.query(models.HotWheelsCar).filter(models.HotWheelsCar.id == canonical_car_id).first()
    if not old_car:
        raise ValueError(f"old_car_id '{old_car_id}' does not exist.")
    if not canonical_car:
        raise ValueError(f"canonical_car_id '{canonical_car_id}' does not exist.")
    if canonical_car.is_archived or canonical_car.is_deprecated:
        raise ValueError(f"canonical_car_id '{canonical_car_id}' is archived or deprecated.")

    existing_old_alias = db.query(models.CarIdentityAlias).filter(
        models.CarIdentityAlias.old_car_id == old_car_id
    ).first()
    if existing_old_alias:
        raise ValueError(f"old_car_id '{old_car_id}' has already been merged.")

    reverse_alias = db.query(models.CarIdentityAlias).filter(
        models.CarIdentityAlias.old_car_id == canonical_car_id,
        models.CarIdentityAlias.canonical_car_id == old_car_id,
    ).first()
    if reverse_alias:
        raise ValueError("Merge would create a car identity alias cycle.")

    canonical_as_old_alias = db.query(models.CarIdentityAlias).filter(
        models.CarIdentityAlias.old_car_id == canonical_car_id
    ).first()
    if canonical_as_old_alias:
        raise ValueError(f"canonical_car_id '{canonical_car_id}' has already been merged.")

    garage_rows = db.query(models.UserGarage).filter(
        models.UserGarage.car_id == old_car_id
    ).update({models.UserGarage.car_id: canonical_car_id}, synchronize_session=False)
    wishlist_rows = db.query(models.UserWishlist).filter(
        models.UserWishlist.car_id == old_car_id
    ).update({models.UserWishlist.car_id: canonical_car_id}, synchronize_session=False)
    car_images = db.query(models.CarImage).filter(
        models.CarImage.car_id == old_car_id
    ).update({models.CarImage.car_id: canonical_car_id}, synchronize_session=False)
    garage_images = db.query(models.GarageImage).filter(
        models.GarageImage.car_id == old_car_id
    ).update({models.GarageImage.car_id: canonical_car_id}, synchronize_session=False)

    old_car.is_deprecated = True
    old_car.is_archived = True
    old_car.status_reason = f"Merged into canonical car {canonical_car_id}: {reason.strip()}"

    alias = models.CarIdentityAlias(
        id=str(uuid.uuid4()),
        old_car_id=old_car_id,
        canonical_car_id=canonical_car_id,
        reason=reason.strip(),
        created_by=created_by,
        garage_rows_migrated=garage_rows,
        wishlist_rows_migrated=wishlist_rows,
        car_images_migrated=car_images,
        garage_images_migrated=garage_images,
    )
    db.add(alias)
    db.add(models.DataSyncAuditLog(
        id=str(uuid.uuid4()),
        action="car_identity_merge",
        status="success",
        actor=created_by,
        cars_affected=2,
        garage_rows_affected=garage_rows,
        wishlist_rows_affected=wishlist_rows,
        car_images_affected=car_images,
        garage_images_affected=garage_images,
        details=json.dumps({
            "old_car_id": old_car_id,
            "canonical_car_id": canonical_car_id,
            "reason": reason.strip(),
        }, sort_keys=True, separators=(",", ":")),
    ))
    db.commit()
    db.refresh(alias)
    return alias
