import sys
import types
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from core.models import Heartbeat


class PingDbTests(TestCase):
    def run_cmd(self, *args, env=None):
        out = StringIO()
        with mock.patch.dict("os.environ", env or {}, clear=False):
            call_command("ping_db", *args, stdout=out)
        return out.getvalue()

    def test_inserts_and_deletes(self):
        with mock.patch.dict("os.environ", {}, clear=False) as environ:
            environ.pop("MONGO_URI", None)
            output = self.run_cmd()
        self.assertIn("OK", output)
        self.assertFalse(Heartbeat.objects.exists())

    def test_cleans_stale_rows(self):
        stale = Heartbeat.objects.create()
        Heartbeat.objects.filter(pk=stale.pk).update(created_at=timezone.now() - timezone.timedelta(days=1))
        self.run_cmd("--skip-mongo")
        self.assertFalse(Heartbeat.objects.exists())

    def test_database_failure_raises(self):
        with mock.patch.object(Heartbeat.objects, "create", side_effect=RuntimeError("down")):
            with self.assertRaisesMessage(CommandError, "down"):
                self.run_cmd("--skip-mongo")

    def test_mongo_ping(self):
        collection = mock.MagicMock()
        client = mock.MagicMock()
        client.__getitem__.return_value.ping_collection = collection
        fake = types.ModuleType("pymongo")
        fake.MongoClient = mock.MagicMock(return_value=client)
        with mock.patch.dict(sys.modules, {"pymongo": fake}):
            output = self.run_cmd(env={"MONGO_URI": "mongodb://x", "MONGO_DB": "db"})
        self.assertIn("MongoDB: OK", output)
        collection.insert_one.assert_called_once()
        collection.delete_one.assert_called_once()
        client.close.assert_called_once()

    def test_mongo_failure_raises(self):
        fake = types.ModuleType("pymongo")
        fake.MongoClient = mock.MagicMock(side_effect=RuntimeError("timeout"))
        with mock.patch.dict(sys.modules, {"pymongo": fake}):
            with self.assertRaisesMessage(CommandError, "MongoDB: timeout"):
                self.run_cmd(env={"MONGO_URI": "mongodb://x", "MONGO_DB": "db"})
