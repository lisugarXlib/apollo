import os
import shutil
import uuid
from abc import ABC, abstractmethod
from fastapi import UploadFile
from typing import Optional

class StorageBackend(ABC):
    """Abstract base class for file storage backends."""
    @abstractmethod
    def save_file(self, file: UploadFile, sub_dir: str) -> str:
        """
        Saves the file to the storage backend.
        Returns the relative path to the saved file.
        """
        pass

    @abstractmethod
    def delete_file(self, rel_path: str):
        """Deletes the file from the storage backend."""
        pass

    @abstractmethod
    def get_file_url(self, rel_path: str, is_private: bool = False) -> str:
        """
        Returns a URL to access the file.
        For private files on cloud storage, this should generate a presigned URL.
        """
        pass

class LocalStorageBackend(StorageBackend):
    """Implementation of StorageBackend using the local filesystem."""
    def __init__(self, base_path: str = "uploads"):
        self.base_path = base_path
        if not os.path.exists(self.base_path):
            os.makedirs(self.base_path)

    def save_file(self, file: UploadFile, sub_dir: str) -> str:
        # 1. Ensure target directory exists
        target_dir = os.path.join(self.base_path, sub_dir)
        if not os.path.exists(target_dir):
            os.makedirs(target_dir)
        
        # 2. Generate a secure, unique filename to prevent collisions and directory traversal
        ext = os.path.splitext(file.filename or "")[1].lower()
        if ext not in [".jpg", ".jpeg", ".png", ".webp"]:
            # Default to .bin if extension is missing or weird, but we should validate in router
            pass
        
        filename = f"{uuid.uuid4()}{ext}"
        rel_path = os.path.join(sub_dir, filename)
        abs_path = os.path.join(self.base_path, rel_path)
        
        # 3. Save the file stream
        with open(abs_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
            
        return rel_path

    def delete_file(self, rel_path: str):
        abs_path = os.path.join(self.base_path, rel_path)
        if os.path.exists(abs_path):
            try:
                os.remove(abs_path)
            except Exception as e:
                print(f"ERROR: Failed to delete file {abs_path}: {e}")

    def get_file_url(self, rel_path: str, is_private: bool = False) -> str:
        base_url = os.getenv("BASE_URL", "http://localhost:8000")
        # Ensure path uses forward slashes for URLs
        url_path = rel_path.replace(os.sep, "/")
        return f"{base_url}/images/{url_path}"

def get_storage_backend() -> StorageBackend:
    """Factory function to get the configured storage backend."""
    # This could be extended to support S3 based on environment variables
    # For now, we use LocalStorageBackend
    upload_dir = os.getenv("UPLOAD_DIR", "uploads")
    return LocalStorageBackend(upload_dir)
