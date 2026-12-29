#basic libraries
from django.shortcuts import render, redirect, get_object_or_404

#import 
from im.models import Product 
from im.forms import productForm 
from scm.models import Provider

def productList(request):
    provider_id = request.GET.get('provider', '')
    products = Product.objects.filter(active=True)

    if provider_id:
        products = products.filter(provider_pairs__provider_id=provider_id).distinct()

    data = {
            'product_create':'/product/create',
            'title' : 'Listado de productos',
            'products' : products,
            'entity':'products',
            'url_create':'/product/create',
            'providers': Provider.objects.all().order_by('name'),
            'selected_provider': provider_id,
            }
    return render(request, 'product/list.html', data)

def productCreate(request):
    data = {
            'title':'Crear producto',
            'form':productForm,
            'entity':'products',
            'retornoLista':'/product/list',
            }
    if request.method == 'POST':
        form = productForm(request.POST or None)
        if form.is_valid():
            form.save()
            return redirect ( '/product/list',data)
        else:
            print(form)
            print("invalid form")
            print(form.errors)
            return render(request, 'product/create.html',{'form':form})

    else:
        return render(request, 'product/create.html',data)
        
def productEdit(request,pk):
    product=get_object_or_404(Product,id=pk)
    if request.method != 'POST':
        form=productForm(instance=product)
    else:
        form = productForm(request.POST,instance=product)
        if form.is_valid():
            form.save()
            return redirect ( '/product/list')
    context={
            'form':form,
            'title' : 'Editar producto',
            'entity':'productes',
            'retornoLista':'/product/list',
            } 
    return render(request, 'product/edit.html',context) 

def productDelete(request,pk):
    product=Product.objects.get(id=pk)
    if request.method == 'POST':
        product.delete()
        return redirect ( '/product/list')

    context = {
            'item':product,
            'title' : 'Eliminar producto',
            'entity':'productes',
            'retornoLista':'/product/list',
            }
    return render(request,  'product/delete.html',context)


