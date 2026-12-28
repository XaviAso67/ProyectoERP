
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.tenancy import require_company

from .forms import ProductForm
from .models import Product


def _active_company(request):
    company = require_company(request)
    membership = getattr(request, "company_membership", None)

    if (
        membership is None
        or membership.user_id != request.user.pk
        or membership.company_id != company.pk
        or not membership.active
        or not company.active
    ):
        raise PermissionDenied(
            "No tienes acceso a la empresa activa."
        )

    return company


@login_required
def product_list(request):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)

    products = Product.objects.filter(company=company)

    search = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    status = request.GET.get("status", "active").strip()
    stock_filter = request.GET.get("stock", "all").strip()

    if search:
        products = products.filter(
            Q(sku__icontains=search)
            | Q(barcode__icontains=search)
            | Q(name__icontains=search)
            | Q(description__icontains=search)
            | Q(category__icontains=search)
            | Q(manufacturer__icontains=search)
        )

    if category:
        products = products.filter(category=category)

    if status == "active":
        products = products.filter(active=True)
    elif status == "inactive":
        products = products.filter(active=False)
    else:
        status = "all"

    if stock_filter == "managed":
        products = products.filter(manage_stock=True)
    elif stock_filter == "unmanaged":
        products = products.filter(manage_stock=False)
    elif stock_filter == "low":
        products = products.filter(
            manage_stock=True,
            stock__gt=0,
            stock__lte=F("minimum_stock"),
        )
    elif stock_filter == "out":
        products = products.filter(
            manage_stock=True,
            stock__lte=0,
        )
    else:
        stock_filter = "all"

    categories = (
        Product.objects
        .filter(company=company)
        .exclude(category="")
        .order_by("category")
        .values_list("category", flat=True)
        .distinct()
    )

    paginator = Paginator(products, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "catalog/product_list.html",
        {
            "products": page_obj,
            "page_obj": page_obj,
            "search": search,
            "selected_category": category,
            "selected_status": status,
            "selected_stock": stock_filter,
            "categories": categories,
            "total_products": products.count(),
        },
    )


@login_required
def product_create(request):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)

    form = ProductForm(
        request.POST or None,
        company=company,
    )

    if request.method == "POST" and form.is_valid():
        product = form.save(commit=False)
        product.company = company
        product.save()

        messages.success(
            request,
            f"El producto {product.name} se ha creado correctamente.",
        )

        return redirect(
            "product_detail",
            product_id=product.pk,
        )

    return render(
        request,
        "catalog/product_form.html",
        {
            "form": form,
            "title": "Nuevo producto",
            "submit_label": "Crear producto",
        },
    )


@login_required
def product_detail(request, product_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)

    product = get_object_or_404(
        Product,
        pk=product_id,
        company=company,
    )

    return render(
        request,
        "catalog/product_detail.html",
        {"product": product},
    )


@login_required
def product_edit(request, product_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)

    product = get_object_or_404(
        Product,
        pk=product_id,
        company=company,
    )

    form = ProductForm(
        request.POST or None,
        instance=product,
        company=company,
    )

    if request.method == "POST" and form.is_valid():
        product = form.save()

        messages.success(
            request,
            f"El producto {product.name} se ha actualizado correctamente.",
        )

        return redirect(
            "product_detail",
            product_id=product.pk,
        )

    return render(
        request,
        "catalog/product_form.html",
        {
            "form": form,
            "product": product,
            "title": "Editar producto",
            "submit_label": "Guardar cambios",
        },
    )


@login_required
@require_POST
def product_toggle_active(request, product_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)

    product = get_object_or_404(
        Product,
        pk=product_id,
        company=company,
    )

    product.active = not product.active
    product.save(update_fields=["active", "updated_at"])

    if product.active:
        messages.success(
            request,
            f"El producto {product.name} se ha reactivado.",
        )
    else:
        messages.warning(
            request,
            f"El producto {product.name} se ha desactivado. "
            "Sus referencias históricas se conservan.",
        )

    return redirect(
        "product_detail",
        product_id=product.pk,
    )
