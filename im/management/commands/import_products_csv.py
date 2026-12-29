import csv
from django.core.management.base import BaseCommand, CommandError
from im.models import Product, Category, Brand, ProductGroup
from decimal import Decimal

class Command(BaseCommand):
    help = 'Importa productos desde un archivo CSV'

    def add_arguments(self, parser):
        parser.add_argument('csv_file', type=str, help='Ruta del archivo CSV')
        parser.add_argument('--skip-errors', action='store_true', help='Omite filas con errores')

    def handle(self, *args, **options):
        csv_file = options['csv_file']
        skip_errors = options['skip_errors']
        
        try:
            with open(csv_file, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                created = 0
                updated = 0
                errors = 0
                
                for row_num, row in enumerate(reader, start=2):  # start=2 because header is row 1
                    try:
                        product_data = self._parse_row(row)
                        product, is_new = Product.objects.update_or_create(
                            barcode=product_data['barcode'],
                            defaults=product_data
                        )
                        
                        if is_new:
                            created += 1
                            self.stdout.write(f"✓ Creado: {product.compose_name} (ID: {product.id})")
                        else:
                            updated += 1
                            self.stdout.write(f"↻ Actualizado: {product.compose_name} (ID: {product.id})")
                            
                    except Exception as e:
                        errors += 1
                        error_msg = f"✗ Fila {row_num}: {str(e)}"
                        if skip_errors:
                            self.stdout.write(self.style.WARNING(error_msg))
                        else:
                            raise CommandError(error_msg)
                
                # Summary
                self.stdout.write(self.style.SUCCESS(
                    f"\n✓ ¡Importación terminada!\n"
                    f"  Creados: {created}\n"
                    f"  Actualizados: {updated}\n"
                    f"  Errores: {errors}"
                ))
                
        except FileNotFoundError:
            raise CommandError(f'Archivo no encontrado: {csv_file}')

    def _parse_row(self, row):
        """Parse a CSV row into product data"""
        data = {}
        
        # Required fields
        data['name'] = row.get('name', '').strip()
        data['barcode'] = row.get('barcode', '').strip()
        
        if not data['name']:
            raise ValueError("Falta el campo obligatorio: name")
        if not data['barcode']:
            raise ValueError("Falta el campo obligatorio: barcode")
        
        # Numeric fields
        data['costo'] = Decimal(row.get('costo', 0) or 0)
        data['margen'] = row.get('margen', 0) or 0
        data['margenMayoreo'] = row.get('margenMayoreo', 0) or 0
        data['margenGranel'] = row.get('margenGranel', 0) or 0
        data['stockMax'] = int(row.get('stockMax', 0) or 0)
        data['stockMin'] = int(row.get('stockMin', 0) or 0)
        data['minimo'] = int(row.get('minimo', 0) or 0)
        
        # Boolean fields
        data['active'] = self._parse_bool(row.get('active', 'TRUE'))
        data['sat'] = self._parse_bool(row.get('sat', 'FALSE'))
        data['granel'] = self._parse_bool(row.get('granel', 'FALSE'))
        
        # String fields
        data['unidad'] = row.get('unidad', 'Pieza').strip()
        
        # Foreign key fields
        category_id = row.get('category')
        if category_id:
            try:
                data['category'] = Category.objects.get(id=category_id)
            except Category.DoesNotExist:
                raise ValueError(f"Categoría no encontrada: {category_id}")
        
        brand_id = row.get('brand')
        if brand_id:
            try:
                data['brand'] = Brand.objects.get(id=brand_id)
            except (Brand.DoesNotExist, ValueError):
                raise ValueError(f"Marca no encontrada: {brand_id}")
        
        group_ref = row.get('group')
        if group_ref:
            try:
                data['group'] = ProductGroup.objects.get(id=group_ref)
            except (ProductGroup.DoesNotExist, ValueError):
                try:
                    data['group'] = ProductGroup.objects.get(name=group_ref)
                except ProductGroup.DoesNotExist:
                    raise ValueError(f"Grupo de productos no encontrado: {group_ref}")
        
        return data

    def _parse_bool(self, value):
        """Convert string to boolean"""
        if isinstance(value, bool):
            return value
        return str(value).lower().strip() in ('true', '1', 'yes', 'on')
