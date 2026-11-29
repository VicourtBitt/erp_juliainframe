from django.db import models


class Heartbeat(models.Model):
    """Scratch row written and deleted by ``manage.py ping_db``.

    Supabase pauses free-tier projects after a period of inactivity; a daily
    write keeps the database active. Rows only exist for an instant.
    """

    created_at = models.DateTimeField(auto_now_add=True)
    source = models.CharField(max_length=50, default="ping_db")

    class Meta:
        verbose_name = "heartbeat"
