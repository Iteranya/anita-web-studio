# services/config_service.py

from sqlalchemy.orm import Session
from fastapi import HTTPException, status
from typing import Dict, Any, Optional

from data import crud

class ConfigService:
    def __init__(self, db: Session):
        self.db = db

    def get_all_settings(self) -> Dict[str, Any]:
        """Retrieves all stored settings from the database."""
        return crud.get_all_settings(self.db)

    def get_setting_value(self, key: str, default: Any = None) -> Optional[Any]:
        """Retrieves a single setting by key, falling back to the given default."""
        value = crud.get_setting(self.db, key=key)
        if value is not None:
            return value
        return default


    def _validate_setting(self, key: str, value: Any):
        """
        A private method for running business logic validation on specific settings.
        This ensures data integrity before saving to the database.
        """
        if key in ["theme", "pb_url", "pb_public_url"]:
            if not isinstance(value, str):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Setting '{key}' must be a string."
                )

        if key == "favicon":
            if not isinstance(value, str):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Setting 'favicon' must be a string."
                )
            v = value.strip()
            is_root_path = v.startswith("/") and not v.startswith("//") and not any(c.isspace() or c in "<>" for c in v)
            is_http_url = v.startswith("http://") or v.startswith("https://")
            if v and not (is_root_path or is_http_url):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Setting 'favicon' must be empty, a root-relative path (e.g. /media/…), or an http(s) URL."
                )

        if key == "pb_mode":
            if value not in ("managed", "external"):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Setting 'pb_mode' must be 'managed' or 'external'."
                )

        if key == "pb_port":
            if isinstance(value, bool) or not isinstance(value, int) or not (1024 <= value <= 65535):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Setting 'pb_port' must be an integer between 1024 and 65535."
                )

        if key == "pb_public_proxy":
            if not isinstance(value, bool):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Setting 'pb_public_proxy' must be a boolean."
                )

        if key == "pb_allowed_collections":
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Setting 'pb_allowed_collections' must be a list of strings."
                )

    def save_settings(self, settings_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Saves a dictionary of settings to the database.
        Each key-value pair in the dictionary will be validated and saved as a
        separate setting row.
        """
        for key, value in settings_data.items():
            self._validate_setting(key, value)
            if key == "favicon":
                value = value.strip()
            crud.save_setting(self.db, key=key, value=value)
        
        return self.get_all_settings()

    def seed_initial_settings(self):
        """Calls the data layer to seed settings from default_config.json when the table is empty."""
        crud.seed_initial_settings(self.db)