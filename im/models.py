#inventory/models.py
from django.db.models import Sum
from django.db import models
from datetime import  timedelta, date
from django.utils import timezone
from decimal import Decimal
import math
import uuid
from django.db.models.functions import Lower
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

class Brand(models.Model):
    id=models.AutoField(primary_key=True)
    name=models.CharField(max_length=100000,verbose_name='Marca',unique=True)

#utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.name,)

    def save(self, *args, **kwargs):
            if self.date_created is None:
                self.date_created = timezone.localtime(timezone.now())
            self.last_updated = timezone.localtime(timezone.now())
            super (Brand, self).save(*args,**kwargs)

    class Meta:
        verbose_name = 'Marca'
        verbose_name_plural = 'Marcas'
        ordering = [Lower('name')]

class Category(models.Model):
    #Basic Fields
    id=models.CharField(primary_key=True,max_length=100)
    name = models.CharField(max_length=150, verbose_name='Nombre', unique=True)

    #utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.name)

    def save(self, *args, **kwargs):
            if self.date_created is None:
                self.date_created = timezone.localtime(timezone.now())
            self.last_updated = timezone.localtime(timezone.now())
            super (Category, self).save(*args,**kwargs)

    class Meta:
        verbose_name = 'Categoría'
        verbose_name_plural = 'Categorías'
        ordering = ['name']

class ProductGroup(models.Model):
    name = models.CharField(max_length=200, verbose_name='Nombre del grupo')
    stockMin = models.PositiveIntegerField(default=0, verbose_name='Existencias mínimas (grupo)')
    stockMax = models.PositiveIntegerField(default=0, verbose_name='Existencias máximas (grupo)')
    active = models.BooleanField(default=True, verbose_name='Activo')

    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        self.clean()
        super(ProductGroup, self).save(*args, **kwargs)

    def clean(self):
        if self.stockMin is not None and self.stockMax is not None and self.stockMin > self.stockMax:
            raise ValidationError({'stockMin': 'Las existencias mínimas no pueden ser mayores que las máximas.'})

    class Meta:
        verbose_name = 'Grupo de productos'
        verbose_name_plural = 'Grupos de productos'

class Product(models.Model):

    Pieza=1
    Gramos=2
    Metro=3

    unidad_choices=(
            ("Pieza","pieza"),
            ("Gramos","gramos"),
            ("Metro","metro"),
            )

    id=models.AutoField(primary_key=True,verbose_name='id')
    clave = models.CharField(max_length=100, verbose_name='Clave', null=True, blank=True, help_text='Identificador único del producto. Si se deja vacío, usa el ID del producto.')
    active=models.BooleanField(default=True, verbose_name='Activo')
    sat=models.BooleanField(default=False, verbose_name='SAT')
    Granel_Item = models.BooleanField(default=False, verbose_name='Producto a granel')
    name=models.CharField(max_length=500,verbose_name='Nombre')
    barcode=models.CharField(max_length=500,verbose_name='Código de barras',unique=True)
    stockMax=models.PositiveIntegerField(default=0,verbose_name='Existencias máximas')
    stockMin=models.PositiveIntegerField(default=0,verbose_name='Existencias mínimas')
    #image = models.ImageField(upload_to='product/%Y/%m/%d', null=True, blank=True)
    margen= models.CharField(max_length=100, verbose_name='Margen',default=0)
    margenMayoreo= models.CharField(max_length=100, verbose_name='Margen de mayoreo',default=0.05)
    costo= models.DecimalField(max_digits=14,default=0.000000,decimal_places=6, verbose_name='Costo')
    granel= models.BooleanField(verbose_name='Granel',default=False)
    minimo= models.PositiveIntegerField(verbose_name='Mínimo',default=0)
    margenGranel= models.CharField(max_length=100, verbose_name='Margen a granel',default=0)
    unidad= models.CharField(max_length=100, verbose_name='Unidad',default="Pieza",choices=unidad_choices)
    
    # Manual pricing fields (nullable - None means use calculated price)
    precio_manual = models.DecimalField(max_digits=14, default=None, decimal_places=2, null=True, blank=True, verbose_name='Precio manual')
    precio_mayoreo_manual = models.DecimalField(max_digits=14, default=None, decimal_places=2, null=True, blank=True, verbose_name='Precio de mayoreo manual')
    precio_granel_manual = models.DecimalField(max_digits=14, default=None, decimal_places=2, null=True, blank=True, verbose_name='Precio a granel manual')
    
    # IVA flag — marks products sold with IVA (16% added to price)
    tiene_iva = models.BooleanField(default=False, verbose_name='Producto con IVA')

    # Promotion flag — low margin alarm skips products on promotion
    on_promotion = models.BooleanField(default=False, verbose_name='En promoción/oferta')
    
    # Pricing mode selectors (margin vs manual price)
    pricing_mode = models.CharField(max_length=10, verbose_name='Modo de precio regular', default='margin', choices=[('margin', 'Usar Margen'), ('price', 'Usar Precio Manual')])
    mayoreo_pricing_mode = models.CharField(max_length=10, verbose_name='Modo de precio de mayoreo', default='margin', choices=[('margin', 'Usar Margen'), ('price', 'Usar Precio Manual')])
    granel_pricing_mode = models.CharField(max_length=10, verbose_name='Modo de precio a granel', default='margin', choices=[('margin', 'Usar Margen'), ('price', 'Usar Precio Manual')])
    
    #foreing Fields
    category = models.ForeignKey(Category, on_delete=models.SET_NULL,null=True, verbose_name='Categoría')
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL,null=True, verbose_name='Marca')
    group = models.ForeignKey('ProductGroup', on_delete=models.SET_NULL, null=True, blank=True, related_name='products', verbose_name='Grupo equivalente')

  #utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')
    
    def unidad_verbose(self):
        return self.get_unidad_display()

    @property
    def compose_name(self):
        brand_name = self.brand.name if self.brand else ''
        return f"{self.name} {brand_name}" if brand_name else self.name

    def __str__(self):
        return self.compose_name



    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        
        # Set clave to ID if blank
        if not self.clave and self.id:
            self.clave = str(self.id)
        
        # Handle pricing logic based on mode selection
        try:
            costo = float(self.costo) if self.costo else 0
            
            # === REGULAR PRICING ===
            if self.pricing_mode == 'price':
                # User wants to set manual price - calculate margin from it
                if self.precio_manual is not None and self.precio_manual > 0:
                    calculated_margin = (float(self.precio_manual) / costo - 1) if costo > 0 else 0
                    self.margen = str(calculated_margin)
            else:  # pricing_mode == 'margin'
                # User wants to use margin - clear manual price
                self.precio_manual = None
            
            # === MAYOREO PRICING ===
            if self.mayoreo_pricing_mode == 'price':
                # User wants to set manual mayoreo price - calculate margin from it
                if self.precio_mayoreo_manual is not None and self.precio_mayoreo_manual > 0:
                    calculated_margin_mayoreo = (float(self.precio_mayoreo_manual) / costo - 1) if costo > 0 else 0
                    self.margenMayoreo = str(calculated_margin_mayoreo)
            else:  # mayoreo_pricing_mode == 'margin'
                # User wants to use margin - clear manual price
                self.precio_mayoreo_manual = None
            
            # === GRANEL PRICING ===
            if self.granel:
                if self.granel_pricing_mode == 'price':
                    # User wants to set manual granel price - calculate margin from it
                    if self.precio_granel_manual is not None and self.precio_granel_manual > 0:
                        calculated_margin_granel = (float(self.precio_granel_manual) / costo - 1) if costo > 0 else 0
                        self.margenGranel = str(calculated_margin_granel)
                else:  # granel_pricing_mode == 'margin'
                    # User wants to use margin - clear manual price
                    self.precio_granel_manual = None
            else:
                # If granel is disabled, clear manual granel price and reset mode to default
                self.precio_granel_manual = None
                self.granel_pricing_mode = 'margin'
                
        except (ValueError, TypeError):
            pass
        
        self.clean()
        super(Product, self).save(*args, **kwargs)

    def clean(self):
        if self.stockMin is not None and self.stockMax is not None and self.stockMin > self.stockMax:
            raise ValidationError({
                'stockMin': 'Las existencias mínimas no pueden ser mayores que las máximas.',
                'stockMax': 'Las existencias máximas deben ser mayores o iguales que las mínimas.',
            })
        if self.category_id is None:
            category, _ = Category.objects.get_or_create(name='General')
            self.category = category

    class Meta:
        verbose_name = 'Producto'
        verbose_name_plural = 'Productos'
        ordering = ['brand']
        #constraints = [ quitmnao seste constrain problematico
        #   models.UniqueConstraint(fields=['category', 'brand', 'name'], name='unique_product_full_name')
        #]

    @property
    def full_name(self):
        category_name = self.category.name if self.category else ''
        brand_name = self.brand.name if self.brand else ''
        return f"{category_name} {self.name} {brand_name}"
    
    @property
    def semi_full_name(self):
        category_name = self.category.name if self.category else ''
        brand_name = self.brand.name if self.brand else ''
        return f"{category_name} {self.name} "
    
    @property
    def stock_ready_to_sale(self):
        """Calculate available inventory units in ready_to_sale status"""
        from im.models import InventoryUnit
        return InventoryUnit.objects.filter(
            product=self,
            status='ready_to_sale'
        ).count()

    @classmethod
    def total_inventory_value(cls):
        from im.models import InventoryUnit
        from django.db.models import Sum, F, OuterRef, Subquery
        total = 0
        for product in cls.objects.all():
            ready_count = InventoryUnit.objects.filter(
                product=product, status='ready_to_sale'
            ).count()
            total += ready_count * float(product.costo or 0)
        return total
    
    def update_average_cost(self):
        """Calculate and update product cost based on average of all provider per-piece costs"""
        provider_costs = []
        for pp in self.provider_pairs.all():
            provider_costs.append(pp.provider_cost)
        
        if provider_costs:
            average_cost = sum(Decimal(str(cost)) for cost in provider_costs) / len(provider_costs)
            average_cost = round(average_cost, 2)
            self.costo = average_cost
            # Save without triggering recursive update
            Product.objects.filter(pk=self.pk).update(costo=average_cost)
        
        return self.costo
    
    def get_pv1(self, provider=None):
        """Get PV1 for a specific provider or the first provider if none specified"""
        if provider:
            pp = self.provider_pairs.filter(provider=provider).first()
            return pp.pv1 if pp else None
        
        pp = self.provider_pairs.first()
        return pp.pv1 if pp else None
    
    def get_provider_cost(self, provider=None):
        """Get provider-specific cost per piece (bundle_price / unidad_empaque)"""
        if provider:
            pp = self.provider_pairs.filter(provider=provider).first()
            if pp:
                return pp.provider_cost  # Use the @property
            return Decimal(str(self.costo or 0))
        
        pp = self.provider_pairs.first()
        if pp:
            return pp.provider_cost  # Use the @property
        return Decimal(str(self.costo or 0))

    def get_unidad_empaque(self, provider=None):
        """Get provider-specific unidad_empaque, fall back to 1"""
        if provider:
            pp = self.provider_pairs.filter(provider=provider).first()
            if pp and pp.unidad_empaque:
                return int(pp.unidad_empaque)
        return 1

    @property
    def priceLista(self):
        # Use manual price if set
        if self.precio_manual is not None and self.precio_manual > 0:
            return float(self.precio_manual)
        
        if self.costo is None or self.margen is None:
            return 0

        costo=float(self.costo)
        margen=float(self.margen)
        margeng=float(self.margenGranel)
        minimo=self.minimo
        if self.granel != True:
            precio=math.ceil(costo*(1+margen))
        else:
            if self.unidad=='Gramos':
                precio=math.ceil((costo*(1+margen))*1000)
            else:
                precio=math.ceil((costo*(1+margen))*float(minimo))
        return precio
    
    @property
    def priceMayoreo(self):
        # Use manual mayoreo price if set
        if self.precio_mayoreo_manual is not None and self.precio_mayoreo_manual > 0:
            return float(self.precio_mayoreo_manual)
        
        costo=float(self.costo)
        margen=float(self.margenMayoreo)
        precio=math.ceil((costo*(1+margen)))
        return precio

    @property
    def priceListaGranel(self):
        # Use manual granel price if set and granel is enabled
        if self.granel and self.precio_granel_manual is not None and self.precio_granel_manual > 0:
            return float(self.precio_granel_manual)
        
        costo=float(self.costo)
        margen=float(self.margenGranel)
        if self.granel==False:
            precio= 'N/A'
        elif self.unidad=='Gramos':
            precio=math.ceil((costo*(1+margen))*1000)
        elif self.unidad == 'Metro':
            precio=math.ceil(costo*(1.0+margen))
        else:
            precio1=costo*(1+margen)
            precio=round(precio1*2.0)/2.0
        return precio


    @property
    def faltante(self):
        if self.group:
            total_stock = sum(p.stock_ready_to_sale for p in self.group.products.all())
            if total_stock <= self.group.stockMin:
                return math.ceil(float(self.group.stockMax - total_stock))
            return 'no'
        if self.stock_ready_to_sale <= self.stockMin:
            a1= float(self.stockMax-self.stock_ready_to_sale)
            a=math.ceil(a1)
        else:
            a='no'
        return a

    @property
    def faltante1(self):
        from im.models import InventoryUnit
        
        if self.group:
            total_stock = sum(p.stock_ready_to_sale for p in self.group.products.all())
            if total_stock <= self.group.stockMin:
                return math.ceil(float(self.group.stockMax - total_stock))
            return 'no'
        
        # Get total stock_ready_to_sale for all products with same barcode
        products = Product.objects.filter(barcode=self.barcode)
        total_stock = 0
        for product in products:
            total_stock += product.stock_ready_to_sale
        
        # Get totals for min/max
        totals = products.aggregate(
                total_stock_min=Sum('stockMin'),
                total_stock_max=Sum('stockMax')
                )
        total_stock_min = totals['total_stock_min'] or 0
        total_stock_max = totals['total_stock_max'] or 0

        if total_stock <= total_stock_min:
            a1=float(total_stock_max-total_stock)
            a=math.ceil(a1)
        else:
            a='no'
        return a
    


class Cost(models.Model):
    id=models.AutoField(primary_key=True)
    values=models.CharField(max_length=100000, verbose_name='Valores')
    product=models.ForeignKey(Product, on_delete=models.CASCADE, verbose_name='Producto')

#utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.id,)

    def save(self, *args, **kwargs):
            if self.date_created is None:
                self.date_created = timezone.localtime(timezone.now())
            self.last_updated = timezone.localtime(timezone.now())
            super (Cost, self).save(*args,**kwargs)

    class Meta:
        verbose_name = 'Costo'
        verbose_name_plural = 'Costos'
        ordering = ['id']


class Margin(models.Model):
    id=models.AutoField(primary_key=True)
    values=models.CharField(max_length=100000,verbose_name='Margen')
    product=models.ForeignKey(Product, on_delete=models.CASCADE, verbose_name='Producto')

#utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.id,)

    def save(self, *args, **kwargs):
            if self.date_created is None:
                self.date_created = timezone.localtime(timezone.now())
            self.last_updated = timezone.localtime(timezone.now())
            super (Margin, self).save(*args,**kwargs)

    class Meta:
        verbose_name = 'Margen'
        verbose_name_plural = 'Márgenes'
        ordering = ['id']


class InventoryUnit(models.Model):
    STATUS_CHOICES = [
        ('ordered', 'Pedido'),
        ('send', 'Enviado'),
        ('received', 'Recibido'),
        ('ready_to_sale', 'Listo para venta'),
        ('sold', 'Vendido'),
        ('retired_stolen', 'Retirado - Robado'),
        ('retired_damaged', 'Retirado - Dañado'),
        ('retired_warranty', 'Retirado - Devolución por garantía'),
        ('retired_miscounted', 'Retirado - Error de conteo del sistema'),
        ('retired_expired', 'Retirado - Caducado/Obsoleto'),
        ('retired_shrinkage', 'Retirado - Merma desconocida'),
        ('retired_correction', 'Retirado - Corrección manual'),
        ('retired_converted', 'Retirado - Despiece'),
        ('retired_other', 'Retirado - Otro'),
    ]
    
    ABC_CHOICES = [
        ('A', 'A - Alto valor'),
        ('B', 'B - Valor medio'),
        ('C', 'C - Bajo valor'),
        ('unclassified', 'Sin clasificar'),
    ]
    
    tracking_id = models.CharField(
        max_length=100,
        unique=True,
        verbose_name='ID de rastreo',
        db_index=True
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name='inventory_units',
        verbose_name='Producto'
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='ordered',
        db_index=True,
        verbose_name='Estado'
    )
    abc_classification = models.CharField(
        max_length=20,
        choices=ABC_CHOICES,
        default='unclassified',
        db_index=True,
        verbose_name='Clasificación ABC'
    )
    
    ordered_date = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de pedido')
    received_date = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de recepción')
    ready_date = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de disponibilidad')
    sold_date = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de venta')
    retired_date = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de retiro')
    
    purchase_cost = models.DecimalField(
        max_digits=14,
        decimal_places=6,
        default=Decimal('0.00'),
        verbose_name='Costo de compra',
        help_text='Costo por unidad al momento de la compra'
    )
    
    received_cost = models.DecimalField(
        max_digits=14,
        decimal_places=6,
        default=Decimal('0.00'),
        null=True,
        blank=True,
        verbose_name='Costo recibido',
        help_text='Costo real por unidad al recibirse (puede diferir del costo de compra)'
    )

    purchase_with_iva = models.BooleanField(
        default=False,
        verbose_name='Comprado con IVA',
        help_text='Esta unidad fue comprada con factura que incluye IVA'
    )
    
    purchase_order = models.ForeignKey(
        'scm.PurchaseOrder',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='inventory_units',
        verbose_name='Orden de compra'
    )
    purchase_item = models.ForeignKey(
        'scm.purchaseItem',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='inventory_units',
        verbose_name='Artículo de compra'
    )
    sale_item = models.ForeignKey(
        'crm.saleItem',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='inventory_units',
        verbose_name='Artículo de venta'
    )
    transfer_item = models.ForeignKey(
        'im.TransferOrderItem',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_units',
        help_text='Línea de transferencia entrante que creó esta unidad',
        verbose_name='Artículo de transferencia'
    )
    
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')
    
    def __str__(self):
        return f'{self.tracking_id} - {self.product.compose_name} ({self.status})'
    
    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super(InventoryUnit, self).save(*args, **kwargs)
    
    class Meta:
        verbose_name = 'Unidad de inventario'
        verbose_name_plural = 'Unidades de inventario'
        ordering = ['-tracking_id']
        indexes = [
            models.Index(fields=['tracking_id']),
            models.Index(fields=['status']),
            models.Index(fields=['abc_classification']),
            models.Index(fields=['product', 'status']),
            models.Index(fields=['-date_created']),
        ]


class ABCConfiguration(models.Model):
    TIME_PERIOD_CHOICES = [
        (30, 'Últimos 30 días'),
        (90, 'Últimos 90 días'),
        (180, 'Últimos 6 meses'),
        (365, 'Últimos 12 meses'),
    ]
    
    id = models.AutoField(primary_key=True)
    time_period_days = models.IntegerField(
        choices=TIME_PERIOD_CHOICES,
        default=30,
        verbose_name='Periodo para el cálculo ABC (días)'
    )
    pareto_a_threshold = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=80.00,
        verbose_name='Umbral de ingresos clase A (%)',
        help_text='Porcentaje del umbral de ingresos para la clasificación A (ej. 80 para 80%)'
    )
    pareto_b_threshold = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=95.00,
        verbose_name='Umbral de ingresos clase B (%)',
        help_text='Porcentaje acumulado del umbral para la clasificación B (ej. 95 para 80-95%)'
    )
    auto_recalculate = models.BooleanField(
        default=True,
        verbose_name='Recalcular automáticamente después de ventas/devoluciones',
        help_text='Si está activo, la clasificación ABC se recalcula automáticamente después de cada movimiento'
    )
    last_recalculation = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Última fecha de recálculo'
    )
    
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')
    
    def __str__(self):
        return f'Configuración ABC (Periodo: {self.time_period_days} días)'
    
    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super(ABCConfiguration, self).save(*args, **kwargs)
    
    class Meta:
        verbose_name = 'Configuración ABC'
        verbose_name_plural = 'Configuración ABC'


class ProductABCMetrics(models.Model):
    product = models.OneToOneField(
        Product,
        on_delete=models.CASCADE,
        related_name='abc_metrics',
        primary_key=True,
        verbose_name='Producto'
    )
    abc_classification = models.CharField(
        max_length=20,
        choices=InventoryUnit.ABC_CHOICES,
        default='unclassified',
        db_index=True,
        verbose_name='Clasificación ABC'
    )
    last_30_days_revenue = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        verbose_name='Ingresos (últimos 30 días)'
    )
    last_30_days_units_sold = models.IntegerField(
        default=0,
        verbose_name='Unidades vendidas (últimos 30 días)'
    )
    cumulative_revenue_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0.00,
        verbose_name='% de ingresos acumulado'
    )
    
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')
    
    def __str__(self):
        return f'{self.product.compose_name} - {self.abc_classification}'
    
    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super(ProductABCMetrics, self).save(*args, **kwargs)
    
    class Meta:
        verbose_name = 'Métricas ABC del producto'
        verbose_name_plural = 'Métricas ABC del producto'
        ordering = ['-abc_classification']


class ForecastConfiguration(models.Model):
    """Configuration for demand forecasting system"""
    
    id = models.AutoField(primary_key=True)
    
    # Exponential smoothing parameters
    alpha = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        default=Decimal('0.30'),
        verbose_name='Alfa (coeficiente de suavizado)',
        help_text='0.1-0.5: más alto = más sensible a cambios recientes'
    )
    beta = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        default=Decimal('0.10'),
        verbose_name='Beta (coeficiente de tendencia)',
        help_text='0.01-0.2: más alto = mayor influencia de la tendencia'
    )
    
    # Forecast parameters
    lookback_period_days = models.IntegerField(
        default=90,
        verbose_name='Periodo de historial (días)',
        help_text='Número de días históricos para usar en el pronóstico'
    )
    forecast_horizon_days = models.IntegerField(
        default=30,
        verbose_name='Horizonte del pronóstico (días)',
        help_text='Número de días hacia adelante que se pronostican'
    )
    
    # Seasonality
    include_seasonality = models.BooleanField(
        default=True,
        verbose_name='Incluir ajuste por estacionalidad'
    )
    
    # Safety stock
    safety_stock_multiplier = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        default=Decimal('1.50'),
        verbose_name='Multiplicador de existencias de seguridad',
        help_text='1.5 = 50% de colchón de seguridad'
    )
    
    # Lead time
    supplier_lead_time_days = models.IntegerField(
        default=7,
        verbose_name='Tiempo de entrega del proveedor (días)'
    )
    
    # Auto recalculation
    auto_recalculate = models.BooleanField(
        default=True,
        verbose_name='Recalcular pronósticos automáticamente',
        help_text='Recalcular cuando se registran nuevas ventas'
    )
    
    last_recalculation = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Último recálculo'
    )
    
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')
    
    def __str__(self):
        return f'Configuración de pronóstico (α={self.alpha}, β={self.beta})'
    
    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super(ForecastConfiguration, self).save(*args, **kwargs)
    
    class Meta:
        verbose_name = 'Configuración de pronóstico'
        verbose_name_plural = 'Configuración de pronóstico'


class DemandForecast(models.Model):
    """Demand forecast for products"""
    
    product = models.OneToOneField(
        Product,
        on_delete=models.CASCADE,
        related_name='demand_forecast',
        primary_key=True,
        verbose_name='Producto'
    )
    
    # Forecast values
    forecast_daily = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
        verbose_name='Pronóstico diario'
    )
    forecast_30days = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        verbose_name='Pronóstico a 30 días'
    )
    
    # Confidence and bounds
    confidence_level = models.IntegerField(
        default=0,
        verbose_name='Nivel de confianza (%)'
    )
    lower_bound = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        verbose_name='Límite inferior (IC 95%)'
    )
    upper_bound = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        verbose_name='Límite superior (IC 95%)'
    )
    
    # Trend and error
    trend = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal('0.00'),
        verbose_name='Componente de tendencia'
    )
    mape = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        default=Decimal('0.00'),
        verbose_name='Error porcentual absoluto medio'
    )
    
    # Recommendations
    reorder_point = models.IntegerField(
        default=0,
        verbose_name='Punto de reorden recomendado'
    )
    eoq = models.IntegerField(
        default=0,
        verbose_name='Cantidad económica de pedido'
    )
    
    # Metadata
    last_sales_data_count = models.IntegerField(
        default=0,
        verbose_name='Datos usados'
    )
    
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')
    
    def __str__(self):
        return f'{self.product.compose_name} - Diario: {self.forecast_daily}, Confianza: {self.confidence_level}%'
    
    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super(DemandForecast, self).save(*args, **kwargs)
    
    class Meta:
        verbose_name = 'Pronóstico de demanda'
        verbose_name_plural = 'Pronósticos de demanda'
        ordering = ['-forecast_daily']


class ProductProvider(models.Model):
    """Provider-PV1 pairs for products with provider-specific costs. Each product can have multiple providers with their own PV1 codes and costs."""
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name='provider_pairs',
        verbose_name='Producto'
    )
    provider = models.ForeignKey(
        'scm.Provider',
        on_delete=models.CASCADE,
        related_name='product_pairs',
        verbose_name='Proveedor'
    )
    pv1 = models.CharField(
        max_length=100,
        verbose_name='PV1 del proveedor',
        help_text='Código/SKU interno de este proveedor para este producto'
    )
    bundle_price = models.DecimalField(
        max_digits=14,
        decimal_places=6,
        default=Decimal('0.00'),
        verbose_name='Precio del paquete',
        help_text='Precio del paquete completo de este proveedor'
    )
    unidad_empaque = models.CharField(
        max_length=100,
        verbose_name='Unidad Empaque',
        default="1",
        validators=[RegexValidator(r'^[1-9]\d*$', 'Solo se permiten números enteros positivos mayores a cero (sin decimales, sin negativos).')],
        help_text='Piezas por paquete (1 = pieza individual). Solo números enteros.'
    )
    last_price = models.DecimalField(
        max_digits=14, decimal_places=6, default=Decimal('0.00'),
        verbose_name='Último precio', help_text='Último precio capturado al recibir (con IVA si aplica)'
    )
    last_discount = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal('0.00'),
        verbose_name='Último descuento (%)', help_text='Último descuento capturado al recibir'
    )
    
    # Utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')
    
    @property
    def provider_cost(self):
        """Calculated cost per piece (bundle_price / unidad_empaque), rounded to 2 decimals"""
        try:
            ue = int(self.unidad_empaque)
        except (ValueError, TypeError):
            try:
                ue = float(self.unidad_empaque)
            except (ValueError, TypeError):
                ue = 1
        if ue <= 0:
            ue = 1
        return round(Decimal(str(Decimal(str(self.bundle_price)) / Decimal(str(ue)))), 2)
    
    def __str__(self):
        return f'{self.product.compose_name} - {self.provider.name}: {self.pv1}'
    
    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        
        is_new = self.pk is None
        old_bundle_price = None
        
        if not is_new:
            old_pp = ProductProvider.objects.get(pk=self.pk)
            old_bundle_price = old_pp.bundle_price
        
        super(ProductProvider, self).save(*args, **kwargs)
        
        # Recalculate product average cost
        if is_new or (old_bundle_price and old_bundle_price != self.bundle_price):
            self.product.update_average_cost()
    
    class Meta:
        verbose_name = 'Proveedor del producto'
        verbose_name_plural = 'Proveedores del producto'
        unique_together = ('product', 'provider')
        ordering = ['product', 'provider']


# Signal handlers for safe product deletion
from django.db.models.signals import post_delete
from django.dispatch import receiver
import logging

logger = logging.getLogger(__name__)

@receiver(post_delete, sender=Product)
def product_post_delete(sender, instance, **kwargs):
    """Log product deletion for audit trail"""
    logger.info(f"Product deleted: ID={instance.id}, Name={instance.name}, Barcode={instance.barcode}")
    # ABC metrics and DemandForecast are auto-deleted via CASCADE
    # Sale/Devolution/PO items remain with null product reference

@receiver(post_delete, sender=ProductProvider)
def product_provider_post_delete(sender, instance, **kwargs):
    """Recalculate product average cost when a provider is removed"""
    try:
        instance.product.update_average_cost()
    except Exception as e:
        logger.error(f"Error updating product cost after provider deletion: {e}")


# ============================================================================
# INVENTORY AUDIT MODELS
# ============================================================================

class InventoryAudit(models.Model):
    """Represents an inventory audit cycle"""
    STATUS_CHOICES = [
        ('draft', 'Borrador'),
        ('in_progress', 'En progreso'),
        ('under_review', 'En revisión'),
        ('completed', 'Completada'),
    ]
    
    AUDIT_TYPE_CHOICES = [
        ('random', 'Muestra aleatoria (20 productos)'),
        ('random_custom', 'Muestra aleatoria (cantidad personalizada)'),
        ('full', 'Inventario completo'),
        ('category', 'Por categoría'),
        ('manual', 'Selección manual'),
        ('bulk', 'Auditoría masiva'),
        ('physical', 'Inventario físico (escaneo)'),
        ('provider', 'Por Proveedor (Escáner)'),
    ]
    
    id = models.AutoField(primary_key=True)
    audit_date = models.DateField(auto_now_add=True, verbose_name='Fecha de auditoría')
    audit_type = models.CharField(max_length=20, choices=AUDIT_TYPE_CHOICES, verbose_name='Tipo de auditoría')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', verbose_name='Estado')
    title = models.CharField(max_length=200, null=True, blank=True, verbose_name='Título')
    
    # Auditor info
    auditor = models.CharField(max_length=150, verbose_name='Auditor')
    reviewed_by = models.CharField(max_length=150, null=True, blank=True, verbose_name='Revisado por')
    
    # Stats
    total_items_audited = models.IntegerField(default=0, verbose_name='Total de productos auditados')
    total_discrepancies = models.IntegerField(default=0, verbose_name='Total de diferencias')
    total_adjustment_value = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Valor total del ajuste')
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Creado el')
    started_at = models.DateTimeField(null=True, blank=True, verbose_name='Iniciado el')
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name='Completado el')
    
    # Notes
    notes = models.TextField(null=True, blank=True, verbose_name='Notas')
    
    # Collaborators
    collaborators = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True,
        verbose_name='Colaboradores'
    )
    
    # Provider (only used for 'provider' audit type)
    provider = models.ForeignKey(
        'scm.Provider', on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name='Proveedor'
    )
    
    class Meta:
        verbose_name = 'Auditoría de inventario'
        verbose_name_plural = 'Auditorías de inventario'
        ordering = ['-audit_date']
    
    def __str__(self):
        label = self.title or f"Auditoría #{self.id}"
        return f"{label} ({self.get_audit_type_display()}) - {self.audit_date} - {self.get_status_display()}"
    
    def update_stats(self):
        """Recalculate audit statistics"""
        items = self.items.all()
        self.total_items_audited = items.count()
        # Count all non-zero discrepancies (both positive and negative)
        self.total_discrepancies = items.exclude(discrepancy=0).count()
        
        # Calculate total value of adjustments (at current cost)
        # Preserve sign: positive discrepancy (gain) = positive value, negative (loss) = negative value
        total_value = Decimal('0')
        for item in items.exclude(discrepancy=0):
            if item.product:
                qty = item.discrepancy  # Keep the sign!
                cost = item.product.costo or Decimal('0')
                total_value += Decimal(str(qty)) * Decimal(str(cost))
        
        self.total_adjustment_value = total_value
        self.save()



class AuditItem(models.Model):
    """Represents a product audited in an audit"""
    ADJUSTMENT_REASON_CHOICES = [
        ('stolen', 'Robado'),
        ('damaged', 'Dañado/Inservible'),
        ('warranty', 'Devolución por garantía'),
        ('miscounted', 'Error de conteo del sistema'),
        ('expired', 'Caducado/Obsoleto'),
        ('shrinkage', 'Merma desconocida'),
        ('correction', 'Corrección manual'),
        ('other', 'Otro'),
    ]
    
    ADJUSTMENT_STATUS_CHOICES = [
        ('pending', 'Pendiente de aprobación'),
        ('approved', 'Aprobado'),
        ('applied', 'Aplicado'),
        ('rejected', 'Rechazado'),
    ]
    
    id = models.AutoField(primary_key=True)
    audit = models.ForeignKey(InventoryAudit, on_delete=models.CASCADE, related_name='items', verbose_name='Auditoría')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Producto')
    
    # Counts
    system_count = models.IntegerField(verbose_name='Conteo del sistema')
    physical_count = models.IntegerField(verbose_name='Conteo físico')
    discrepancy = models.IntegerField(verbose_name='Diferencia')  # physical - system
    
    # Adjustment info
    adjustment_reason = models.CharField(
        max_length=20, 
        choices=ADJUSTMENT_REASON_CHOICES, 
        null=True, 
        blank=True,
        verbose_name='Motivo del ajuste'
    )
    adjustment_status = models.CharField(
        max_length=20, 
        choices=ADJUSTMENT_STATUS_CHOICES, 
        default='pending',
        verbose_name='Estado del ajuste'
    )
    
    # Notes
    notes = models.TextField(null=True, blank=True, verbose_name='Notas')
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Creado el')
    counted_by = models.CharField(max_length=150, null=True, blank=True, verbose_name='Contado por')
    verified_by = models.CharField(max_length=150, null=True, blank=True, verbose_name='Verificado por')
    approved_by = models.CharField(max_length=150, null=True, blank=True, verbose_name='Aprobado por')
    
    class Meta:
        verbose_name = 'Producto de auditoría'
        verbose_name_plural = 'Productos de auditoría'
        unique_together = ('audit', 'product')
        ordering = ['product__name']
    
    def __str__(self):
        return f"{self.product.compose_name if self.product else 'Desconocido'} - Diferencia: {self.discrepancy}"
    
    def save(self, *args, **kwargs):
        # Auto-calculate discrepancy
        self.discrepancy = self.physical_count - self.system_count
        super(AuditItem, self).save(*args, **kwargs)


class AdjustmentTransaction(models.Model):
    """Records the result of an approved audit adjustment"""
    STATUS_CHOICES = [
        ('pending', 'Pendiente'),
        ('applied', 'Aplicado'),
        ('cancelled', 'Cancelado'),
    ]
    
    id = models.AutoField(primary_key=True)
    audit_item = models.OneToOneField(AuditItem, on_delete=models.SET_NULL, null=True, blank=True, related_name='adjustment', verbose_name='Producto de auditoría')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Producto')
    
    # Adjustment details
    adjustment_reason = models.CharField(max_length=20, verbose_name='Motivo')
    quantity_adjusted = models.IntegerField(verbose_name='Cantidad ajustada')  # Can be negative
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='Estado')
    
    # Cost info
    unit_cost = models.DecimalField(max_digits=12, decimal_places=6, default=0, verbose_name='Costo unitario')
    total_value = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Valor total del ajuste')
    
    # Tracking
    recorded_by = models.CharField(max_length=150, verbose_name='Registrado por')
    applied_by = models.CharField(max_length=150, null=True, blank=True, verbose_name='Aplicado por')
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Creado el')
    applied_at = models.DateTimeField(null=True, blank=True, verbose_name='Aplicado el')
    
    class Meta:
        verbose_name = 'Transacción de ajuste'
        verbose_name_plural = 'Transacciones de ajuste'
        ordering = ['-created_at']
    
    def __str__(self):
        return f"Ajuste: {self.product.compose_name if self.product else 'Desconocido'} ({self.quantity_adjusted:+d} unidades)"
    
    def save(self, *args, **kwargs):
        # Calculate total value
        self.total_value = Decimal(str(self.quantity_adjusted)) * Decimal(str(self.unit_cost or 0))
        super(AdjustmentTransaction, self).save(*args, **kwargs)


class DespieceConfig(models.Model):
    source_product = models.OneToOneField(
        Product, on_delete=models.CASCADE,
        related_name='granel_conversion_as_source',
        verbose_name='Producto origen'
    )
    destination_product = models.ForeignKey(
        Product, on_delete=models.CASCADE,
        related_name='granel_conversion_as_dest',
        verbose_name='Producto destino'
    )
    units_per_source = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('1.00'),
        verbose_name='Unidades por origen',
        help_text='Cuántas unidades del producto destino genera una unidad del origen (ej. 100 = 1 rollo → 100 metros)'
    )
    date_created = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(auto_now=True, verbose_name='Última actualización')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name='Creado por'
    )

    def __str__(self):
        return f'{self.source_product.compose_name} → {self.destination_product.compose_name} ({self.units_per_source} c/u)'

    def save(self, *args, **kwargs):
        from decimal import Decimal, ROUND_HALF_UP
        is_new = self.pk is None
        super().save(*args, **kwargs)
        # Auto-create/update ProductProvider for destination product
        from scm.models import Provider
        provider, _ = Provider.objects.get_or_create(
            name='Despiece',
            defaults={'id': 'despiece', 'phoneNumber': '0000'}
        )
        bundle_price = (
            Decimal(str(self.source_product.costo or 0)) / self.units_per_source
        ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        ProductProvider.objects.update_or_create(
            product=self.destination_product,
            provider=provider,
            defaults={
                'pv1': self.source_product.barcode,
                'bundle_price': bundle_price,
                'unidad_empaque': '1',
            }
        )

    class Meta:
        verbose_name = 'Configuración de Despiece'
        verbose_name_plural = 'Configuraciones de Despiece'


class DespieceLog(models.Model):
    config = models.ForeignKey(
        DespieceConfig, on_delete=models.CASCADE,
        related_name='conversion_logs',
        verbose_name='Configuración'
    )
    source_quantity = models.DecimalField(
        max_digits=14, decimal_places=2,
        verbose_name='Cantidad Origen',
        help_text='Cuántas unidades del producto origen se convirtieron'
    )
    destination_quantity = models.DecimalField(
        max_digits=14, decimal_places=2,
        verbose_name='Cantidad Destino',
        help_text='Cuántas unidades del producto destino se generaron'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name='Usuario'
    )
    source_unit_ids = models.JSONField(default=list, blank=True, verbose_name='Unidades origen retiradas', help_text='Tracking IDs de las unidades del origen retiradas en esta conversión')
    destination_unit_ids = models.JSONField(default=list, blank=True, verbose_name='Unidades destino creadas', help_text='Tracking IDs de las unidades del destino creadas en esta conversión')
    reverted = models.BooleanField(default=False, verbose_name='Revertido')
    date_created = models.DateTimeField(auto_now_add=True, verbose_name='Fecha')

    def __str__(self):
        return f'{self.source_quantity} {self.config.source_product.compose_name} → {self.destination_quantity} {self.config.destination_product.compose_name}'

    class Meta:
        verbose_name = 'Registro de Despiece'
        verbose_name_plural = 'Registros de Despiece'
        ordering = ['-date_created']


class AlarmConfig(models.Model):
    ALARM_TYPES = [
        ('low_margin', 'Margen bajo'),
        ('missing_random_audit', 'Falta auditoría aleatoria'),
    ]
    alarm_type = models.CharField(max_length=20, choices=ALARM_TYPES, unique=True, verbose_name='Tipo')
    name = models.CharField(max_length=100, verbose_name='Nombre')
    threshold = models.DecimalField(max_digits=10, decimal_places=2, verbose_name='Umbral (%)', help_text='Porcentaje mínimo antes de disparar alarma')
    enabled = models.BooleanField(default=True, verbose_name='Activo')
    last_checked = models.DateTimeField(null=True, blank=True, verbose_name='Última comprobación')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Creado')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Actualizado')

    def __str__(self):
        return f'{self.name} ({self.threshold}%)'

    class Meta:
        verbose_name = 'Configuración de Alarma'
        verbose_name_plural = 'Configuraciones de Alarma'


class Alarm(models.Model):
    STATUS_CHOICES = [
        ('active', 'Activa'),
        ('skipped', 'Omitida'),
        ('resolved', 'Resuelta'),
    ]
    config = models.ForeignKey(AlarmConfig, on_delete=models.CASCADE, related_name='alarms', verbose_name='Configuración')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, null=True, blank=True, related_name='alarms', verbose_name='Producto')
    current_value = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='Valor Actual')
    threshold = models.DecimalField(max_digits=10, decimal_places=2, verbose_name='Umbral')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active', verbose_name='Estado')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Creado')
    resolved_at = models.DateTimeField(null=True, blank=True, verbose_name='Resuelto')
    resolved_by = models.CharField(max_length=150, null=True, blank=True, verbose_name='Resuelto por')
    notes = models.TextField(null=True, blank=True, verbose_name='Notas')

    def __str__(self):
        return f'{self.product.compose_name} - {self.config.name}: {self.current_value}%'

    class Meta:
        verbose_name = 'Alarma'
        verbose_name_plural = 'Alarmas'
        ordering = ['-created_at']


class StoreProfile(models.Model):
    """Per-instance store data (single row, pk=1)."""
    store_id = models.CharField(max_length=100, blank=True, default='', verbose_name='ID de tienda')
    name = models.CharField(max_length=200, blank=True, default='', verbose_name='Nombre de la tienda')
    address = models.CharField(max_length=300, blank=True, default='', verbose_name='Dirección')
    admin_name = models.CharField(max_length=200, blank=True, default='', verbose_name='Nombre del administrador general')
    phone = models.CharField(max_length=100, blank=True, default='', verbose_name='Teléfono')
    iva_enabled = models.BooleanField(default=True, verbose_name='Maneja IVA')
    last_updated = models.DateTimeField(auto_now=True, verbose_name='Última actualización')

    def __str__(self):
        return self.name or self.store_id or 'Perfil de la tienda'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj = cls.objects.filter(pk=1).first()
        if obj is None:
            obj = cls.objects.create(
                pk=1,
                store_id=getattr(settings, 'INSTANCE_ID', '') or '',
                name=getattr(settings, 'STORE_NAME', '') or 'Ferreteria Leon',
            )
        return obj

    class Meta:
        verbose_name = 'Perfil de la tienda'
        verbose_name_plural = 'Perfil de la tienda'


class PeerInstance(models.Model):
    """Another instance reachable for product transfers (configured in admin)."""
    store_id = models.CharField(max_length=100, unique=True, verbose_name='ID de tienda')
    name = models.CharField(max_length=200, blank=True, default='', verbose_name='Nombre de la tienda')
    base_url = models.CharField(max_length=300, verbose_name='URL base', help_text='Ejemplo: http://sistema2:8000')
    enabled = models.BooleanField(default=True, verbose_name='Activo')
    last_updated = models.DateTimeField(auto_now=True, verbose_name='Última actualización')

    def __str__(self):
        return f'{self.store_id} - {self.name}' if self.name else self.store_id

    class Meta:
        verbose_name = 'Instancia remota'
        verbose_name_plural = 'Instancias remotas'
        ordering = ['store_id']


class TransferOrder(models.Model):
    """Inter-instance product transfer order (outgoing on source, incoming on target)."""
    DIRECTION_CHOICES = [
        ('outgoing', 'Saliente'),
        ('incoming', 'Entrante'),
    ]
    STATUS_CHOICES = [
        ('completed', 'Completada'),
        ('failed', 'Falló'),
    ]

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name='UUID de transferencia')
    direction = models.CharField(max_length=10, choices=DIRECTION_CHOICES, verbose_name='Dirección')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='completed', verbose_name='Estado')
    source_instance = models.CharField(max_length=100, blank=True, default='', verbose_name='ID de instancia origen')
    source_name = models.CharField(max_length=200, blank=True, default='', verbose_name='Nombre de instancia origen')
    target_instance = models.CharField(max_length=100, blank=True, default='', verbose_name='ID de instancia destino')
    target_name = models.CharField(max_length=200, blank=True, default='', verbose_name='Nombre de instancia destino')
    created_by = models.CharField(max_length=150, blank=True, default='', verbose_name='Creado por')
    sale = models.ForeignKey(
        'crm.Sale', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='transfer_orders', verbose_name='Venta origen'
    )
    total_items = models.PositiveIntegerField(default=0, verbose_name='Líneas transferidas')
    total_units = models.PositiveIntegerField(default=0, verbose_name='Unidades transferidas')
    total_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='Costo total')
    report = models.JSONField(default=dict, blank=True, verbose_name='Reporte')
    date_created = models.DateTimeField(auto_now_add=True, verbose_name='Fecha')

    def __str__(self):
        return f'Transferencia {self.uuid} ({self.get_direction_display()})'

    @property
    def counterpart_label(self):
        if self.direction == 'incoming':
            return self.source_name or self.source_instance or 'Origen desconocido'
        return self.target_name or self.target_instance or 'Destino desconocido'

    class Meta:
        verbose_name = 'Orden de transferencia'
        verbose_name_plural = 'Órdenes de transferencia'
        ordering = ['-date_created']


class TransferOrderItem(models.Model):
    STATUS_CHOICES = [
        ('transferred', 'Transferido'),
        ('skipped', 'Omitido'),
    ]

    order = models.ForeignKey(
        TransferOrder, on_delete=models.CASCADE, related_name='items', verbose_name='Orden de transferencia'
    )
    barcode = models.CharField(max_length=500, verbose_name='Código de barras')
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='transfer_items', verbose_name='Producto'
    )
    product_name = models.CharField(max_length=500, blank=True, default='', verbose_name='Nombre del producto')
    target_product_name = models.CharField(max_length=500, blank=True, default='', verbose_name='Nombre del producto destino')
    quantity = models.PositiveIntegerField(default=0, verbose_name='Cantidad')
    cost = models.DecimalField(max_digits=14, decimal_places=6, default=Decimal('0.000000'), verbose_name='Costo unitario')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='skipped', verbose_name='Estado')
    reason = models.CharField(max_length=500, blank=True, default='', verbose_name='Motivo')

    def __str__(self):
        return f'{self.barcode} x{self.quantity} ({self.status})'

    @property
    def line_total(self):
        return (self.cost or Decimal('0')) * self.quantity

    class Meta:
        verbose_name = 'Producto de orden de transferencia'
        verbose_name_plural = 'Productos de orden de transferencia'
        ordering = ['id']

