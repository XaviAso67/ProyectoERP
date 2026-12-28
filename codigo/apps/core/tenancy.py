from django.core.exceptions import PermissionDenied

def require_company(request):
    company = getattr(request, "current_company", None)
    if company is None:
        raise PermissionDenied("No hay una empresa activa autorizada.")
    return company

def company_queryset(queryset, request):
    company = require_company(request)
    return queryset.filter(company=company)
