import time

from django.core.management.base import BaseCommand

from apps.workflow.sla import run_sla


class Command(BaseCommand):
    help = "Send SLA reminders and escalations for pending approval steps (run from cron, or with --loop)."

    def add_arguments(self, parser):
        parser.add_argument("--loop", type=int, default=0, help="repeat every N seconds (0 = run once)")

    def handle(self, *a, loop=0, **k):
        while True:
            self.stdout.write(str(run_sla()))
            if not loop:
                break
            time.sleep(loop)
