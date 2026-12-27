
import logging
import os
import subprocess
import tempfile
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from backup.models import BackupRecord


logger = logging.getLogger(__name__)

BACKUP_DIR = Path(settings.BASE_DIR) / "backups"
KEEP_BACKUPS = 7


def _escape_pgpass(value):
    return str(value).replace("\\", "\\\\").replace(":", "\\:")


def _create_pgpass(database):
    content = ":".join([
        _escape_pgpass(database["HOST"] or "localhost"),
        str(database["PORT"] or 5432),
        _escape_pgpass(database["NAME"]),
        _escape_pgpass(database["USER"]),
        _escape_pgpass(database["PASSWORD"]),
    ])

    fd, path = tempfile.mkstemp(prefix="pgpass_")

    try:
        os.chmod(path, 0o600)
        with os.fdopen(fd, "w") as file:
            file.write(content + "\n")
    except Exception:
        os.close(fd)
        Path(path).unlink(missing_ok=True)
        raise

    return path


def _upload_sftp(local_path):
    import paramiko

    host = os.getenv("BACKUP_SFTP_HOST")
    port = int(os.getenv("BACKUP_SFTP_PORT", "22"))
    username = os.getenv("BACKUP_SFTP_USER")
    remote_dir = os.getenv("BACKUP_SFTP_DIR", "/backups")
    key_path = os.getenv("BACKUP_SFTP_KEY")

    if not all([host, username, key_path]):
        raise ValueError("Не настроены параметры подключения SFTP")

    client = paramiko.SSHClient()
    client.load_system_host_keys()
    client.set_missing_host_key_policy(paramiko.RejectPolicy())

    try:
        client.connect(
            hostname=host,
            port=port,
            username=username,
            key_filename=key_path,
            timeout=15,
        )

        sftp = client.open_sftp()

        try:
            current = ""

            for part in remote_dir.strip("/").split("/"):
                if not part:
                    continue

                current += "/" + part

                try:
                    sftp.stat(current)
                except FileNotFoundError:
                    sftp.mkdir(current)

            remote_path = f"{remote_dir.rstrip('/')}/{local_path.name}"
            sftp.put(str(local_path), remote_path)

            return remote_path

        finally:
            sftp.close()

    finally:
        client.close()


def rotate_backups():
    records = BackupRecord.objects.filter(
        status=BackupRecord.Status.SUCCESS,
        file_deleted=False,
    ).order_by("-started_at")

    for record in records[KEEP_BACKUPS:]:
        path = Path(record.file_path).resolve()

        if path.parent != BACKUP_DIR.resolve():
            logger.warning(
                "Пропущено удаление файла вне каталога резервных копий: %s",
                path,
            )
            continue

        try:
            path.unlink(missing_ok=True)
            record.file_deleted = True
            record.save(update_fields=["file_deleted"])

            logger.info("Старая резервная копия удалена: %s", path)

        except OSError:
            logger.exception(
                "Не удалось удалить старую резервную копию: %s",
                path,
            )


def create_backup(backup_type="MANUAL"):
    record = BackupRecord.objects.create(
        backup_type=backup_type,
        status=BackupRecord.Status.RUNNING,
    )

    backup_path = None
    pgpass_path = None

    try:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)

        timestamp = timezone.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"game_platform_{backup_type.lower()}_{timestamp}.dump"
        backup_path = BACKUP_DIR / filename

        database = settings.DATABASES["default"]
        pgpass_path = _create_pgpass(database)

        env = os.environ.copy()
        env["PGPASSFILE"] = pgpass_path

        command = [
            "pg_dump",
            "--format=custom",
            "--compress=6",
            "--host", database["HOST"] or "localhost",
            "--port", str(database["PORT"] or 5432),
            "--username", database["USER"],
            "--dbname", database["NAME"],
            "--file", str(backup_path),
        ]

        subprocess.run(
            command,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )

        subprocess.run(
            ["pg_restore", "--list", str(backup_path)],
            check=True,
            capture_output=True,
            text=True,
        )

        record.status = BackupRecord.Status.SUCCESS
        record.file_path = str(backup_path)
        record.file_size = backup_path.stat().st_size
        record.finished_at = timezone.now()
        record.save()

        logger.info("Резервная копия создана: %s", backup_path)

        if os.getenv("BACKUP_SFTP_ENABLED", "false").lower() == "true":
            try:
                remote_path = _upload_sftp(backup_path)

                record.remote_uploaded = True
                record.remote_path = remote_path
                record.save(update_fields=[
                    "remote_uploaded",
                    "remote_path",
                ])

                logger.info("Копия отправлена на SFTP: %s", remote_path)

            except Exception as error:
                record.remote_error = str(error)[:10000]
                record.save(update_fields=["remote_error"])

                logger.exception("Ошибка отправки резервной копии по SFTP")

        rotate_backups()

        return record

    except Exception as error:
        if backup_path and backup_path.exists():
            backup_path.unlink(missing_ok=True)

        record.status = BackupRecord.Status.FAILED
        record.error_message = str(error)[:10000]
        record.finished_at = timezone.now()
        record.save()

        logger.exception("Ошибка создания резервной копии")
        raise

    finally:
        if pgpass_path:
            Path(pgpass_path).unlink(missing_ok=True)
