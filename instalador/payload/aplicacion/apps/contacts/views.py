
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.tenancy import require_company

from .forms import (
    ContactForm,
    ContactPersonForm,
    PaymentTermForm,
    PaymentTermLineFormSet,
    validate_payment_term_percentages,
)
from .models import Contact, ContactPerson, PaymentTerm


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


def _get_company_contact(contact_id, company):
    return get_object_or_404(
        Contact,
        pk=contact_id,
        company=company,
    )


def _get_company_payment_term(term_id, company):
    return get_object_or_404(
        PaymentTerm,
        pk=term_id,
        company=company,
    )


def _require_company_contact(contact):
    if contact.entity_type != Contact.COMPANY:
        raise PermissionDenied(
            "Solo se pueden asociar personas a contactos "
            "de tipo persona jurídica."
        )


# ============================================================
# CONTACTOS
# ============================================================

@login_required
def contact_list(request):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    contacts = Contact.objects.filter(company=company)

    search = request.GET.get("q", "").strip()
    contact_type = request.GET.get("type", "").strip()
    entity_type = request.GET.get("entity", "").strip()
    status = request.GET.get("status", "active").strip()

    if search:
        contacts = contacts.filter(
            Q(code__icontains=search)
            | Q(name__icontains=search)
            | Q(legal_name__icontains=search)
            | Q(trade_name__icontains=search)
            | Q(tax_id__icontains=search)
            | Q(email__icontains=search)
            | Q(phone__icontains=search)
        )

    if contact_type in {
        Contact.CUSTOMER,
        Contact.SUPPLIER,
        Contact.BOTH,
    }:
        contacts = contacts.filter(contact_type=contact_type)

    if entity_type in {
        Contact.PERSON,
        Contact.COMPANY,
    }:
        contacts = contacts.filter(entity_type=entity_type)

    if status == "active":
        contacts = contacts.filter(active=True)
    elif status == "inactive":
        contacts = contacts.filter(active=False)
    else:
        status = "all"

    paginator = Paginator(contacts, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "contacts/contact_list.html",
        {
            "contacts": page_obj,
            "page_obj": page_obj,
            "search": search,
            "selected_type": contact_type,
            "selected_entity": entity_type,
            "selected_status": status,
            "total_contacts": contacts.count(),
        },
    )


@login_required
def contact_create(request):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)

    form = ContactForm(
        request.POST or None,
        company=company,
    )

    if request.method == "POST" and form.is_valid():
        contact = form.save(commit=False)
        contact.company = company
        contact.save()

        messages.success(
            request,
            f"El contacto {contact.name} se ha creado correctamente.",
        )

        return redirect(
            "contact_detail",
            contact_id=contact.pk,
        )

    return render(
        request,
        "contacts/contact_form.html",
        {
            "form": form,
            "title": "Nuevo contacto",
            "submit_label": "Crear contacto",
        },
    )


@login_required
def contact_detail(request, contact_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    contact = _get_company_contact(contact_id, company)

    persons = contact.persons.all()

    return render(
        request,
        "contacts/contact_detail.html",
        {
            "contact": contact,
            "persons": persons,
        },
    )


@login_required
def contact_edit(request, contact_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    contact = _get_company_contact(contact_id, company)

    form = ContactForm(
        request.POST or None,
        instance=contact,
        company=company,
    )

    if request.method == "POST" and form.is_valid():
        contact = form.save()

        messages.success(
            request,
            f"El contacto {contact.name} se ha actualizado correctamente.",
        )

        return redirect(
            "contact_detail",
            contact_id=contact.pk,
        )

    return render(
        request,
        "contacts/contact_form.html",
        {
            "form": form,
            "contact": contact,
            "title": "Editar contacto",
            "submit_label": "Guardar cambios",
        },
    )


@login_required
@require_POST
def contact_toggle_active(request, contact_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    contact = _get_company_contact(contact_id, company)

    contact.active = not contact.active
    contact.save(update_fields=["active", "updated_at"])

    if contact.active:
        messages.success(
            request,
            f"El contacto {contact.name} se ha reactivado.",
        )
    else:
        messages.warning(
            request,
            f"El contacto {contact.name} se ha desactivado. "
            "Sus datos históricos se conservan.",
        )

    return redirect(
        "contact_detail",
        contact_id=contact.pk,
    )


# ============================================================
# PERSONAS DE CONTACTO
# ============================================================

@login_required
def contact_person_create(request, contact_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    contact = _get_company_contact(contact_id, company)
    _require_company_contact(contact)

    form = ContactPersonForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            person = form.save(commit=False)
            person.contact = contact

            if person.is_primary:
                ContactPerson.objects.filter(
                    contact=contact,
                    is_primary=True,
                ).update(is_primary=False)

            person.save()

        messages.success(
            request,
            f"La persona {person.name} se ha añadido correctamente.",
        )

        return redirect(
            "contact_detail",
            contact_id=contact.pk,
        )

    return render(
        request,
        "contacts/contact_person_form.html",
        {
            "form": form,
            "contact": contact,
            "title": "Nueva persona de contacto",
            "submit_label": "Añadir persona",
        },
    )


@login_required
def contact_person_edit(request, contact_id, person_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    contact = _get_company_contact(contact_id, company)
    _require_company_contact(contact)

    person = get_object_or_404(
        ContactPerson,
        pk=person_id,
        contact=contact,
    )

    form = ContactPersonForm(
        request.POST or None,
        instance=person,
    )

    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            person = form.save(commit=False)

            if person.is_primary:
                ContactPerson.objects.filter(
                    contact=contact,
                    is_primary=True,
                ).exclude(pk=person.pk).update(is_primary=False)

            person.save()

        messages.success(
            request,
            f"La persona {person.name} se ha actualizado correctamente.",
        )

        return redirect(
            "contact_detail",
            contact_id=contact.pk,
        )

    return render(
        request,
        "contacts/contact_person_form.html",
        {
            "form": form,
            "contact": contact,
            "person": person,
            "title": "Editar persona de contacto",
            "submit_label": "Guardar cambios",
        },
    )


@login_required
@require_POST
def contact_person_toggle_active(request, contact_id, person_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    contact = _get_company_contact(contact_id, company)
    _require_company_contact(contact)

    person = get_object_or_404(
        ContactPerson,
        pk=person_id,
        contact=contact,
    )

    person.active = not person.active

    if not person.active:
        person.is_primary = False

    person.save(update_fields=[
        "active",
        "is_primary",
        "updated_at",
    ])

    if person.active:
        messages.success(
            request,
            f"La persona {person.name} se ha reactivado.",
        )
    else:
        messages.warning(
            request,
            f"La persona {person.name} se ha desactivado. "
            "Sus datos se conservan.",
        )

    return redirect(
        "contact_detail",
        contact_id=contact.pk,
    )


# ============================================================
# CONDICIONES DE PAGO
# ============================================================

@login_required
def payment_term_list(request):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    terms = PaymentTerm.objects.filter(company=company)

    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "active").strip()

    if search:
        terms = terms.filter(
            Q(name__icontains=search)
            | Q(description__icontains=search)
        )

    if status == "active":
        terms = terms.filter(active=True)
    elif status == "inactive":
        terms = terms.filter(active=False)
    else:
        status = "all"

    terms = terms.order_by("name")

    paginator = Paginator(terms, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "contacts/payment_term_list.html",
        {
            "payment_terms": page_obj,
            "page_obj": page_obj,
            "search": search,
            "selected_status": status,
            "total_payment_terms": terms.count(),
        },
    )


@login_required
def payment_term_create(request):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    term = PaymentTerm(company=company)

    form = PaymentTermForm(
        request.POST or None,
        instance=term,
        company=company,
    )

    formset = PaymentTermLineFormSet(
        request.POST or None,
        instance=term,
    )

    if request.method == "POST":
        form_valid = form.is_valid()
        formset_valid = formset.is_valid()
        percentages_valid = validate_payment_term_percentages(formset)

        if form_valid and formset_valid and percentages_valid:
            with transaction.atomic():
                term = form.save(commit=False)
                term.company = company
                term.save()

                formset.instance = term
                formset.save()

            messages.success(
                request,
                f"La condición de pago «{term.name}» "
                "se ha creado correctamente.",
            )

            return redirect(
                "payment_term_detail",
                term_id=term.pk,
            )

    return render(
        request,
        "contacts/payment_term_form.html",
        {
            "form": form,
            "formset": formset,
            "term": term,
            "title": "Nueva condición de pago",
            "submit_label": "Crear condición de pago",
        },
    )


@login_required
def payment_term_detail(request, term_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    term = _get_company_payment_term(term_id, company)

    lines = term.lines.all().order_by("sequence")

    return render(
        request,
        "contacts/payment_term_detail.html",
        {
            "payment_term": term,
            "lines": lines,
        },
    )


@login_required
def payment_term_edit(request, term_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    term = _get_company_payment_term(term_id, company)

    form = PaymentTermForm(
        request.POST or None,
        instance=term,
        company=company,
    )

    formset = PaymentTermLineFormSet(
        request.POST or None,
        instance=term,
    )

    if request.method == "POST":
        form_valid = form.is_valid()
        formset_valid = formset.is_valid()
        percentages_valid = validate_payment_term_percentages(formset)

        if form_valid and formset_valid and percentages_valid:
            with transaction.atomic():
                term = form.save()
                formset.instance = term
                formset.save()

            messages.success(
                request,
                f"La condición de pago «{term.name}» "
                "se ha actualizado correctamente.",
            )

            return redirect(
                "payment_term_detail",
                term_id=term.pk,
            )

    return render(
        request,
        "contacts/payment_term_form.html",
        {
            "form": form,
            "formset": formset,
            "term": term,
            "title": "Editar condición de pago",
            "submit_label": "Guardar cambios",
        },
    )


@login_required
@require_POST
def payment_term_toggle_active(request, term_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    term = _get_company_payment_term(term_id, company)

    term.active = not term.active
    term.save(update_fields=["active", "updated_at"])

    if term.active:
        messages.success(
            request,
            f"La condición de pago «{term.name}» se ha reactivado.",
        )
    else:
        messages.warning(
            request,
            f"La condición de pago «{term.name}» se ha desactivado. "
            "Los contactos y documentos históricos se conservan.",
        )

    return redirect(
        "payment_term_detail",
        term_id=term.pk,
    )
