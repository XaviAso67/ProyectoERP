from django.shortcuts import redirect
from django.urls import reverse

class ActiveCompanyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.current_company = None
        if request.user.is_authenticated:
            company_id = request.session.get("active_company_id")
            if company_id:
                membership = request.user.company_memberships.select_related("company").filter(
                    company_id=company_id, active=True, company__active=True
                ).first()
                if membership:
                    request.current_company = membership.company
                    request.company_membership = membership
                else:
                    request.session.pop("active_company_id", None)
        return self.get_response(request)
