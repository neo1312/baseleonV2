from django.core.management.base import BaseCommand
from im.views.alarm_views import check_alarms


class Command(BaseCommand):
    help = 'Revisa todas las alarmas activas y crea/actualiza/resuelve alarmas'

    def handle(self, *args, **options):
        check_alarms()
        self.stdout.write(self.style.SUCCESS('Alarmas revisadas correctamente'))
