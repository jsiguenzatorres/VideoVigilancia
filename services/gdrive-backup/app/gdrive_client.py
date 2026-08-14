"""Cliente de Google Drive vía service account. Sube archivos a una carpeta
estructurada `<GDRIVE_ROOT_FOLDER_NAME>/<camera>/<YYYY-MM-DD>/`, creando las
carpetas si no existen y cacheando sus IDs para no listar en cada subida.

Setup requerido (ver README.md de este servicio):
1. Crear un proyecto en Google Cloud Console y habilitar la Drive API.
2. Crear una service account, descargar el JSON de credenciales.
3. Compartir la carpeta de Drive destino con el email de la service account
   (o dejar que este cliente cree la raíz en el "My Drive" de la cuenta de
   servicio, que luego debes ver montando esa cuenta o usando un Shared Drive).
"""

from __future__ import annotations

import logging
from pathlib import Path

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/drive.file"]


class GoogleDriveClient:
    def __init__(self, service_account_file: str, root_folder_name: str):
        credentials = service_account.Credentials.from_service_account_file(
            service_account_file, scopes=SCOPES
        )
        self._service = build("drive", "v3", credentials=credentials)
        self._root_folder_name = root_folder_name
        self._folder_cache: dict[str, str] = {}

    def _get_or_create_folder(self, name: str, parent_id: str | None) -> str:
        cache_key = f"{parent_id}/{name}"
        if cache_key in self._folder_cache:
            return self._folder_cache[cache_key]

        query = (
            f"name = '{name}' and mimeType = 'application/vnd.google-apps.folder' "
            "and trashed = false"
        )
        if parent_id:
            query += f" and '{parent_id}' in parents"

        results = self._service.files().list(q=query, fields="files(id, name)").execute()
        files = results.get("files", [])
        if files:
            folder_id = files[0]["id"]
        else:
            metadata = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
            if parent_id:
                metadata["parents"] = [parent_id]
            folder = self._service.files().create(body=metadata, fields="id").execute()
            folder_id = folder["id"]
            logger.info("Carpeta de Drive creada: %s (id=%s)", name, folder_id)

        self._folder_cache[cache_key] = folder_id
        return folder_id

    def upload_clip(self, local_path: str, camera: str, date_str: str) -> tuple[str, str, int]:
        """Sube local_path a <root>/<camera>/<date_str>/. Devuelve (file_id, folder_path, size_bytes)."""
        root_id = self._get_or_create_folder(self._root_folder_name, parent_id=None)
        camera_id = self._get_or_create_folder(camera, parent_id=root_id)
        date_id = self._get_or_create_folder(date_str, parent_id=camera_id)

        path = Path(local_path)
        media = MediaFileUpload(str(path), mimetype="video/mp4", resumable=True)
        file = (
            self._service.files()
            .create(body={"name": path.name, "parents": [date_id]}, media_body=media, fields="id, size")
            .execute()
        )
        folder_path = f"{self._root_folder_name}/{camera}/{date_str}/{path.name}"
        size_bytes = int(file.get("size", path.stat().st_size))
        return file["id"], folder_path, size_bytes
