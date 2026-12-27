from django.core.management.base import BaseCommand, CommandError

from backup.services.backup_service import create_backup


class Command(BaseCommand):
    help = "Создание резервной копии базы данных"

    def add_arguments(self, parser):
        parser.add_argument(
            "--type",
            choices=["MANUAL", "AUTO"],
            default="AUTO",
            help="Тип резервной копии",
        )

    def handle(self, *args, **options):
        backup_type = options["type"]

        try:
            record = create_backup(backup_type)

            self.stdout.write(
                self.style.SUCCESS(
                    f"Резервная копия создана: {record.file_path}"
                )
            )

        except Exception as error:
            raise CommandError(
                f"Ошибка резервного копирования: {error}"
            ) from error
