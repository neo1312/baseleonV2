from django.core.management.base import BaseCommand
from im.abc_calculation import recalculate_abc


class Command(BaseCommand):
    help = 'Recalcula manualmente las clasificaciones ABC del inventario'

    def add_arguments(self, parser):
        parser.add_argument(
            '--verbose',
            action='store_true',
            help='Muestra salida detallada'
        )

    def handle(self, *args, **options):
        verbose = options.get('verbose', False)
        
        if verbose:
            self.stdout.write(self.style.SUCCESS('🔄 Iniciando recálculo ABC...'))
        
        result = recalculate_abc()
        
        self.stdout.write(
            self.style.SUCCESS(
                f'✅ ¡Recálculo ABC terminado!\n'
                f'   Productos actualizados: {result["products"]}\n'
                f'   Unidades de inventario actualizadas: {result["units"]}'
            )
        )
