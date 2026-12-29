"""
Test WhatsApp integration with the latest PO
"""
from django.core.management.base import BaseCommand
from scm.models import PurchaseOrder
from scm.po_pdf import generate_po_pdf
from scm.po_whatsapp import send_po_via_whatsapp
import os


class Command(BaseCommand):
    help = 'Prueba la integración de WhatsApp con la última orden de compra'

    def add_arguments(self, parser):
        parser.add_argument(
            '--po-id',
            type=int,
            help='ID de orden específica para probar (por defecto usa la última)',
        )

    def handle(self, *args, **options):
        po_id = options.get('po_id')
        
        if po_id:
            try:
                po = PurchaseOrder.objects.get(id=po_id)
            except PurchaseOrder.DoesNotExist:
                self.stdout.write(self.style.ERROR(f'No se encontró la orden con ID {po_id}'))
                return
        else:
            po = PurchaseOrder.objects.order_by('-created_date').first()
            if not po:
                self.stdout.write(self.style.ERROR('No se encontraron órdenes de compra'))
                return
        
        self.stdout.write(f'\n📦 Probando WhatsApp con la orden: {po.po_number}')
        self.stdout.write(f'Proveedor: {po.provider.name}')
        self.stdout.write(f'Teléfono: {po.provider.phoneNumber}')
        self.stdout.write(f'Estado: {po.get_status_display()}')
        
        # Check environment variables
        account_sid = os.getenv('WHATSAPP_ACCOUNT_SID', '').strip()
        auth_token = os.getenv('WHATSAPP_AUTH_TOKEN', '').strip()
        from_number = os.getenv('WHATSAPP_FROM_NUMBER', '').strip()
        
        self.stdout.write('\n🔐 Configuración de Twilio:')
        self.stdout.write(f'  Account SID: {"✓ Configurado" if account_sid else "✗ Sin configurar"}')
        self.stdout.write(f'  Auth Token: {"✓ Configurado" if auth_token else "✗ Sin configurar"}')
        self.stdout.write(f'  Número de origen: {from_number if from_number else "✗ Sin configurar"}')
        
        if not all([account_sid, auth_token, from_number]):
            self.stdout.write(self.style.WARNING(
                '\n⚠️  WhatsApp no está completamente configurado. Define estas variables de entorno:\n'
                '   WHATSAPP_ACCOUNT_SID\n'
                '   WHATSAPP_AUTH_TOKEN\n'
                '   WHATSAPP_FROM_NUMBER'
            ))
            return
        
        # Generate PDF
        self.stdout.write('\n📄 Generando PDF...')
        try:
            pdf_content = generate_po_pdf(po)
            self.stdout.write(self.style.SUCCESS(f'✓ PDF generado ({len(pdf_content)} bytes)'))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'✗ Error al generar PDF: {str(e)}'))
            return
        
        # Send via WhatsApp
        self.stdout.write('\n📤 Enviando por WhatsApp...')
        result = send_po_via_whatsapp(po, pdf_content)
        
        if result['success']:
            self.stdout.write(self.style.SUCCESS(f"✓ {result['message']}"))
            if 'message_sid' in result:
                self.stdout.write(f"  SID del mensaje: {result['message_sid']}")
        else:
            self.stdout.write(self.style.ERROR(f"✗ {result['message']}"))
        
        self.stdout.write('\n')
