from django.core.management.base import BaseCommand
from crm.models import Client, ClientTierStatus


class Command(BaseCommand):
    help = 'Recalcula los estados de nivel de todos los clientes según las ventas de los últimos 30 días'

    def handle(self, *args, **options):
        clients = Client.objects.all()
        updated_count = 0
        
        for client in clients:
            try:
                tier_status = client.tier_status
                old_tier = tier_status.tier.get_name_display() if tier_status.tier else "Ninguno"
                tier_status.get_current_tier()
                new_tier = tier_status.tier.get_name_display() if tier_status.tier else "Ninguno"
                
                if old_tier != new_tier:
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Actualizado {client.name}: {old_tier} → {new_tier} (Últimos 30 días: ${tier_status.last_30_days_sales:,.2f})"
                        )
                    )
                    updated_count += 1
                else:
                    self.stdout.write(
                        f"Sin cambio {client.name}: {new_tier} (Últimos 30 días: ${tier_status.last_30_days_sales:,.2f})"
                    )
            except ClientTierStatus.DoesNotExist:
                self.stdout.write(
                    self.style.WARNING(f"Sin estado de nivel para el cliente: {client.name}")
                )

        self.stdout.write(
            self.style.SUCCESS(f'\nRecálculo de niveles terminado. Actualizados: {updated_count} clientes')
        )
