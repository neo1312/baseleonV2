#basic libraries
from django.urls import path

#import 
from scm.views.provider.views import providerList, providerCreate,providerEdit,providerDelete
from scm.views.purchase.views import purchaseList, purchaseInicia,purchaseEdit,purchaseDelete,purchaseCreate,purchaseGetData,purchaseItemView,purchaseItemDelete,purchaseOrder,purchaseNew, upload_purchase_items,htmx_one,htmx_form,upload_csv,upload_csv_action,upload_csv_confirm,upload_csv_barcode,upload_csv_action_barcode,upload_csv_confirm_barcode,mark_ready_to_sale,purchaseUpdateQuantity
from scm.views.purchase.po_views import po_create, po_select_provider, po_items_list, po_submit, po_placed_orders, po_send, po_receive, po_delete, test_whatsapp, po_upload_csv, po_upload_csv_confirm, po_instant_create, po_instant_lookup_pv1, po_instant_submit, po_instant_full_create, po_instant_full_submit, po_search_product, po_detail_json, transfer_order_detail_json

app_name='scm'
urlpatterns=[
        path('provider/list',providerList,name='providerList'),
        path('provider/create',providerCreate,name='providerCreate'),
        path('provider/edit/<int:pk>/',providerEdit, name='providerEdit'),
        path('provider/delete/<int:pk>/',providerDelete,name='providerDelete'),

        path('purchase/list',purchaseList,name='purchaseList'),
        path('purchase/inicia',purchaseInicia,name='purchaseInicia'),
        path('purchase/edit/<int:pk>/',purchaseEdit, name='purchaseEdit'),
        path('purchase/delete/<int:pk>/',purchaseDelete,name='purchaseDelete'),
        path('purchase/uploadpurchase/',upload_purchase_items,name='uploadPurchase'),
        path('purchase/htmx/',htmx_one,name='htmx_one'),
        path('purchase/htmx-form/',htmx_form,name='htmx_form'),
        path('purchase/uploadcsv/',upload_csv,name='uploadcsv'),
        path('purchase/uploadcsv_action/',upload_csv_action,name='uploadcsv_action'),
        path('purchase/uploadcsv_confirm/', upload_csv_confirm, name='uploadcsv_confirm'),
        path('purchase/uploadcsv/barcode/',upload_csv_barcode,name='uploadcsv_barcode'),
        path('purchase/uploadcsv_action/barcode/',upload_csv_action_barcode,name='uploadcsv_action_barcode'),
        path('purchase/uploadcsv_confirm/barcode/', upload_csv_confirm_barcode, name='uploadcsv_confirm_barcode'),


        path('purchase/create',purchaseCreate,name='purchasecreate'),
        path('purchase/new',po_instant_create,name='purchasenew'),
        path('purchase/getdata',purchaseGetData,name='purchaseGetData'),
        path('purchase/itemview',purchaseItemView,name='purchaseItemView'),
        path('purchase/itemdelete/<int:pk>/',purchaseItemDelete,name='purchaseItemDelete'),
        path('purchase/updatequantity',purchaseUpdateQuantity,name='purchaseUpdateQuantity'),

        path('purchase/order/<int:pk>/',purchaseOrder,name='purchaseOrder'),
        path('purchase/mark-ready-to-sale/', mark_ready_to_sale, name='mark_ready_to_sale'),
        path('po/create/', po_create, name='po_create'),
        path('po/select-provider/', po_select_provider, name='po_select_provider'),
        path('po/items/<int:provider_id>/', po_items_list, name='po_items_list'),
        path('po/submit/', po_submit, name='po_submit'),
        path('po/placed/', po_placed_orders, name='po_placed_orders'),
        path('po/detail-json/<int:po_id>/', po_detail_json, name='po_detail_json'),
        path('po/transfer-detail-json/<int:order_id>/', transfer_order_detail_json, name='transfer_order_detail_json'),
        path('po/send/<int:po_id>/', po_send, name='po_send'),
        path('po/receive/<int:po_id>/', po_receive, name='po_receive'),
        path('po/delete/<int:po_id>/', po_delete, name='po_delete'),
        path('po/test-whatsapp/', test_whatsapp, name='test_whatsapp'),
        path('po/upload-csv/', po_upload_csv, name='po_upload_csv'),
        path('po/upload-csv/confirm/', po_upload_csv_confirm, name='po_upload_csv_confirm'),
        path('po/instant/', po_instant_create, name='po_instant_create'),
        path('po/instant/lookup-pv1/', po_instant_lookup_pv1, name='po_instant_lookup_pv1'),
        path('po/instant/submit/', po_instant_submit, name='po_instant_submit'),
        path('po/instant-full/', po_instant_full_create, name='po_instant_full_create'),
        path('po/instant-full/submit/', po_instant_full_submit, name='po_instant_full_submit'),
        path('po/search-product/', po_search_product, name='po_search_product'),
        ]
