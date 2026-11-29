"""Keep the database (and, optionally, MongoDB) from being paused for inactivity.

Inserts a row and deletes it again, which is what the Streamlit-era
``ping_dbs.py`` did. Schedule it once a day, e.g. on Heroku Scheduler:

    python manage.py ping_db

Exits with a non-zero status on failure so the scheduler log shows it.
If MONGO_URI and MONGO_DB are set (and pymongo is installed), MongoDB is
pinged the same way; pass --skip-mongo to disable that.
"""

import os

from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

from core.models import Heartbeat


class Command(BaseCommand):
    help = "Insere e apaga um registro para evitar que o banco seja pausado por inatividade."

    def add_arguments(self, parser):
        parser.add_argument("--skip-mongo", action="store_true", help="Não faz o ping no MongoDB.")

    def handle(self, *args, **opts):
        failures = []

        try:
            beat = Heartbeat.objects.create()
            Heartbeat.objects.filter(pk=beat.pk).delete()
            # Clean up rows left behind by a run that died between the two steps.
            Heartbeat.objects.filter(created_at__lt=timezone.now() - timezone.timedelta(hours=1)).delete()
        except Exception as exc:  # report every failure, don't stop at the first
            failures.append(f"banco ({connection.vendor}): {exc}")
        else:
            self.stdout.write(f"Banco ({connection.vendor}): OK")
            if connection.vendor == "sqlite":
                self.stdout.write(self.style.WARNING(
                    "Aviso: o banco atual é SQLite; defina DATABASE_URL para pingar o Supabase."
                ))

        if not opts["skip_mongo"] and os.getenv("MONGO_URI") and os.getenv("MONGO_DB"):
            try:
                from pymongo import MongoClient

                client = MongoClient(os.environ["MONGO_URI"], serverSelectionTimeoutMS=10000)
                try:
                    collection = client[os.environ["MONGO_DB"]].ping_collection
                    result = collection.insert_one({"status": "alive", "at": timezone.now()})
                    collection.delete_one({"_id": result.inserted_id})
                finally:
                    client.close()
            except Exception as exc:
                failures.append(f"MongoDB: {exc}")
            else:
                self.stdout.write("MongoDB: OK")

        if failures:
            raise CommandError("Ping falhou -> " + " | ".join(failures))
        self.stdout.write(self.style.SUCCESS("Ping concluído com sucesso."))
