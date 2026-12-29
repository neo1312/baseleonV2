from django.contrib import admin
from crm.models import Client,Sale,saleItem,Devolution,devolutionItem,Quote,quoteItem,ClientTier,ClientTierStatus,CashRegisterSession,CashCount,CashCountCredit,CajaConfig,UserCardAccess
from import_export import resources
from import_export.admin import ImportExportModelAdmin

class clientResource(resources.ModelResource):
    class Meta:
        model = Client

class clientAdmin(ImportExportModelAdmin,admin.ModelAdmin):
    search_fields=('id', 'name')
    list_filter=('tipo',)
    resource_class=clientResource
    list_display=('id','name','tipo','phoneNumber','monedero','get_client_tier','get_client_status')
    ordering = ['name']
    readonly_fields=('monedero', 'get_client_tier', 'get_client_status')
    fieldsets = (
        ('Información básica', {
            'fields': ('name', 'address', 'phoneNumber', 'tipo')
        }),
        ('Monedero y nivel', {
            'fields': ('monedero', 'get_client_tier', 'get_client_status'),
            'description': 'Saldo del monedero del cliente e información de nivel'
        }),
        ('Campos del sistema', {
            'fields': ('date_created', 'last_updated'),
            'classes': ('collapse',)
        }),
    )
    
    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if 'id' in form.base_fields:
            del form.base_fields['id']
        return form

    def save_model(self, request, obj, form, change):
        if not obj.id:
            ids = [int(c.id) for c in Client.objects.only('id').all() if c.id.isdigit()]
            obj.id = str(max(ids) + 1) if ids else '1'
        super().save_model(request, obj, form, change)

    def get_client_tier(self, obj):
        try:
            tier_status = obj.tier_status
            tier_name = tier_status.tier.get_name_display() if tier_status.tier else "Regular (Sin nivel)"
            last_30_sales = f"${tier_status.last_30_days_sales:,.2f}"
            return f"{tier_name} ({last_30_sales})"
        except:
            return "Sin estado de nivel"
    get_client_tier.short_description = 'Nivel / Ventas de últimos 30 días'
    
    def get_client_status(self, obj):
        try:
            tier_status = obj.tier_status
            status = "Miembro de nivel activo" if tier_status.tier else "Cliente regular"
            return status
        except:
            return "Cliente regular"
    get_client_status.short_description = 'Estado del cliente'

admin.site.register(Client,clientAdmin)

class saleResource(resources.ModelResource):
    class Meta:
        model = Sale

class saleAdmin(ImportExportModelAdmin,admin.ModelAdmin):
    search_fields=('id',)
    list_filter=('client','tipo','monedero')
    resource_class=saleResource
    list_display=('id','client','tipo','total_amount','monedero','date_created')
    ordering = ('id','date_created')
    date_hierarchy='date_created'

admin.site.register(Sale,saleAdmin)

# Import-export resource
class saleItemResource(resources.ModelResource):
    class Meta:
        model = saleItem

# Admin for saleItem
class saleItemAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    resource_class = saleItemResource
    list_display = ('id', 'sale', 'quantity','product', 'price','cost', 'date_created','sat')
    ordering = ('id', 'date_created')
    search_fields = ('id',)
    date_hierarchy = 'date_created'
    list_filter = ('sat','sale')  # ✅ Add custom filter here

# Register admin
admin.site.register(saleItem, saleItemAdmin)
class devolutionResource(resources.ModelResource):
    class Meta:
        model = Devolution 

class devolutionAdmin(ImportExportModelAdmin,admin.ModelAdmin):
    search_fields=('id',)
    list_filter=('client',)
    resource_class=devolutionResource
    list_display=('id','client',)

admin.site.register(Devolution,devolutionAdmin)

class devolutionItemResource(resources.ModelResource):
    class Meta:
        model = devolutionItem


class devolutionItemAdmin(ImportExportModelAdmin,admin.ModelAdmin):
    search_fields=('id',)
    list_filter=('devolution',)
    resource_class=devolutionItemResource
    list_display=('id','devolution','product')

admin.site.register(devolutionItem,devolutionItemAdmin)

class quoteResource(resources.ModelResource):
    class Meta:
        model = Quote

class quoteAdmin(ImportExportModelAdmin,admin.ModelAdmin):
    search_fields=('id',)
    list_filter=('client','tipo','monedero')
    resource_class=quoteResource
    list_display=('id','client','tipo','get_cart_total','monedero','date_created')
    ordering = ('id','date_created')
    date_hierarchy='date_created'

admin.site.register(Quote,quoteAdmin)

class quoteItemResource(resources.ModelResource):
    class Meta:
        model = quoteItem

class quoteItemAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    resource_class = quoteItemResource
    list_display = ('id', 'quote', 'quantity','product', 'monedero', 'date_created')
    ordering = ('id', 'date_created')
    search_fields = ('id',)
    date_hierarchy = 'date_created'
    list_filter = ('quote',)

admin.site.register(quoteItem, quoteItemAdmin)


class ClientTierResource(resources.ModelResource):
    class Meta:
        model = ClientTier

class ClientTierAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    resource_class = ClientTierResource
    list_display = ('name', 'min_monthly_sales', 'wallet_percentage')
    ordering = ['-min_monthly_sales']
    fieldsets = (
        ('Información del nivel', {
            'fields': ('name',)
        }),
        ('Configuración', {
            'fields': ('min_monthly_sales', 'wallet_percentage'),
            'description': 'Configura el monto mínimo de ventas y el porcentaje de recompensa al monedero para este nivel'
        }),
        ('Campos del sistema', {
            'fields': ('date_created', 'last_updated'),
            'classes': ('collapse',)
        }),
    )
    readonly_fields = ('date_created', 'last_updated')

admin.site.register(ClientTier, ClientTierAdmin)

class ClientTierStatusResource(resources.ModelResource):
    class Meta:
        model = ClientTierStatus

class ClientTierStatusAdmin(ImportExportModelAdmin, admin.ModelAdmin):
    resource_class = ClientTierStatusResource
    list_display = ('client', 'get_tier_name', 'get_client_wallet', 'last_30_days_sales', 'get_status', 'last_calculated')
    list_filter = ('tier', 'last_calculated')
    search_fields = ('client__name', 'client__id')
    ordering = ['-last_30_days_sales']
    fieldsets = (
        ('Información del cliente', {
            'fields': ('client', 'get_client_wallet_display')
        }),
        ('Estado del nivel', {
            'fields': ('tier', 'get_status_display')
        }),
        ('Datos de ventas', {
            'fields': ('last_30_days_sales',)
        }),
        ('Campos del sistema', {
            'fields': ('last_calculated', 'date_created', 'last_updated'),
            'classes': ('collapse',)
        }),
    )
    readonly_fields = ('date_created', 'last_updated', 'last_calculated', 'get_client_wallet_display', 'get_status_display')
    
    def get_tier_name(self, obj):
        return obj.tier.get_name_display() if obj.tier else "Regular"
    get_tier_name.short_description = 'Nivel'
    
    def get_client_wallet(self, obj):
        return f"${obj.client.monedero:,.2f}"
    get_client_wallet.short_description = 'Saldo del monedero'
    
    def get_status(self, obj):
        return "Miembro de nivel activo" if obj.tier else "Cliente regular"
    get_status.short_description = 'Estado'
    
    def get_client_wallet_display(self, obj):
        return f"${obj.client.monedero:,.2f}"
    get_client_wallet_display.short_description = 'Monedero del cliente'
    
    def get_status_display(self, obj):
        status = "Miembro de nivel activo" if obj.tier else "Cliente regular"
        tier_info = f" - {obj.tier.get_name_display()}" if obj.tier else ""
        return f"{status}{tier_info}"
    get_status_display.short_description = 'Estado del cliente'

admin.site.register(ClientTierStatus, ClientTierStatusAdmin)

class CashRegisterSessionAdmin(admin.ModelAdmin):
    list_display = ('id', 'cashier', 'opened_at', 'closed_at', 'status', 'opening_balance', 'carryover_amount', 'post_cutoff_cash', 'effective_date')
    list_filter = ('status',)
    search_fields = ('cashier__username',)

class CashCountCreditInline(admin.TabularInline):
    model = CashCountCredit
    extra = 0

class CashCountAdmin(admin.ModelAdmin):
    list_display = ('session', 'counted_cash_total', 'counted_card_total', 'counted_check_total', 'counted_credit_total', 'total_counted', 'counted_at')
    readonly_fields = ('counted_cash_total', 'total_counted', 'cash_difference', 'total_difference')
    inlines = (CashCountCreditInline,)

class CajaConfigAdmin(admin.ModelAdmin):
    fieldsets = (
        (None, {
            'fields': (
                ('cutoff_time_mon', 'cutoff_time_tue', 'cutoff_time_wed', 'cutoff_time_thu', 'cutoff_time_fri'),
                ('cutoff_time_sat', 'cutoff_time_sun'),
            )
        }),
    )

admin.site.register(CashRegisterSession, CashRegisterSessionAdmin)
admin.site.register(CashCount, CashCountAdmin)
admin.site.register(CajaConfig, CajaConfigAdmin)


class UserCardAccessAdmin(admin.ModelAdmin):
    list_display = ('user', 'card_url', 'access_count', 'last_accessed')
    list_filter = ('user',)
    search_fields = ('user__username', 'card_url')
    readonly_fields = ('user', 'card_url', 'access_count', 'last_accessed')

    def has_add_permission(self, request):
        return False


admin.site.register(UserCardAccess, UserCardAccessAdmin)
