from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import TestCase

from backup.models import BackupRecord
from backup.services import backup_service


class BackupServiceTests(TestCase):

    @patch("backup.services.backup_service.subprocess.run")
    def test_create_backup_success(self, mock_run):
        with TemporaryDirectory() as temp_dir:
            backup_dir = Path(temp_dir)

            def run_command(command, **kwargs):
                if command[0] == "pg_dump":
                    Path(command[-1]).write_bytes(b"test backup")

            mock_run.side_effect = run_command

            with (
                patch.object(backup_service, "BACKUP_DIR", backup_dir),
                patch.object(backup_service, "_create_pgpass", return_value="/tmp/test_pgpass"),
                patch.object(
                    backup_service,
                    "_create_pgpass",
                    side_effect=lambda database: str(
                        Path(temp_dir) / "test_pgpass"
                    ),
                )
            ):
                record = backup_service.create_backup("MANUAL")

            self.assertEqual(record.status, BackupRecord.Status.SUCCESS)
            self.assertTrue(record.file_path.endswith(".dump"))
            self.assertEqual(record.file_size, len(b"test backup"))
            self.assertIsNotNone(record.finished_at)
            self.assertTrue(Path(record.file_path).exists())

    @patch("backup.services.backup_service.subprocess.run")
    def test_create_backup_failure(self, mock_run):
        mock_run.side_effect = Exception("pg_dump error")

        with TemporaryDirectory() as temp_dir:
            with (
                patch.object(backup_service, "BACKUP_DIR", Path(temp_dir)),
                patch.object(backup_service, "_create_pgpass", return_value="/tmp/test_pgpass"),
            ):
                with self.assertRaises(Exception):
                    backup_service.create_backup("AUTO")

        record = BackupRecord.objects.latest("started_at")

        self.assertEqual(record.status, BackupRecord.Status.FAILED)
        self.assertIn("pg_dump error", record.error_message)
        self.assertIsNotNone(record.finished_at)

    def test_backup_rotation(self):
        with TemporaryDirectory() as temp_dir:
            backup_dir = Path(temp_dir)
            records = []

            for index in range(8):
                path = backup_dir / f"backup_{index}.dump"
                path.write_bytes(b"backup")

                record = BackupRecord.objects.create(
                    backup_type="AUTO",
                    status=BackupRecord.Status.SUCCESS,
                    file_path=str(path),
                    file_size=6,
                )

                records.append(record)

            with patch.object(backup_service, "BACKUP_DIR", backup_dir):
                backup_service.rotate_backups()

            active = BackupRecord.objects.filter(
                status=BackupRecord.Status.SUCCESS,
                file_deleted=False,
            )

            deleted = BackupRecord.objects.filter(file_deleted=True)

            self.assertEqual(active.count(), 7)
            self.assertEqual(deleted.count(), 1)
            self.assertFalse(Path(records[0].file_path).exists())