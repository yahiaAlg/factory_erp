"""
core/management/commands/seed_db.py

Comprehensive database seeder for Factory ERP.

Usage:
    python manage.py seed_db              # seed if empty
    python manage.py seed_db --reset      # wipe all ERP data and reseed

Covers every module: Users/Profiles, Company, Settings, Suppliers, RawMaterials,
FinishedProducts, Formulas, SupplierDeliveryNotes (validated → triggers stock signals),
StockAdjustments, ProductionOrders (completed → triggers stock signals),
Clients, ClientDeliveryNotes (dispatched → triggers stock signals), ClientInvoices,
ClientPayments (applied → triggers receipt signals), SupplierInvoices,
SupplierPayments Mode 1 (applied → triggers receipt signals),
SupplierAccountPayments Mode 2 FIFO (applied → triggers receipt + FIFO signals),
Expenses, ExpenseCategories.

Signal choreography:
    Draft objects are saved first, then updated to the trigger status so that
    pre_save caches the old status and post_save detects the transition correctly.
"""

import random
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _transition(instance, status_field="status", **new_values):
    """
    Apply new_values then save, triggering pre_save → post_save correctly so
    signal handlers can detect the old→new status transition.
    """
    for k, v in new_values.items():
        setattr(instance, k, v)
    instance.save()
    instance.refresh_from_db()
    return instance


def _today(offset=0):
    return date.today() + timedelta(days=offset)


# ─────────────────────────────────────────────────────────────────────────────
# Command
# ─────────────────────────────────────────────────────────────────────────────


class Command(BaseCommand):
    help = "Seed the database with realistic Factory ERP demo data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete all existing ERP data before seeding.",
        )

    def handle(self, *args, **options):
        if options["reset"]:
            self.stdout.write(self.style.WARNING("Resetting ERP data …"))
            self._wipe()

        if User.objects.filter(username="admin").exists() and not options["reset"]:
            self.stdout.write(
                self.style.NOTICE("Database already seeded. Use --reset to reseed.")
            )
            return

        with transaction.atomic():
            self._seed_users()
            self._seed_company()
            self._seed_settings()
            self._seed_suppliers()
            self._seed_raw_materials()
            self._seed_finished_products()
            self._seed_formulas()
            self._seed_expense_categories()
            self._seed_supplier_delivery_notes()
            self._seed_stock_adjustments()
            self._seed_production_orders()
            self._seed_clients()
            self._seed_client_delivery_notes()
            self._seed_supplier_invoices()
            self._seed_supplier_payments()
            self._seed_client_invoices()
            self._seed_client_payments()
            self._seed_expenses()

        self.stdout.write(self.style.SUCCESS("✓ Database seeded successfully."))

    # ─────────────────────────────────────────────────────────────────────────
    # Wipe
    # ─────────────────────────────────────────────────────────────────────────

    def _wipe(self):
        # Import here to avoid circular issues at module level
        from audit_logs.models import AuditLog
        from clients.models import Client
        from core.models import (
            CompanyInformation,
            DocumentAttachment,
            Profile,
            Settings,
        )
        from expenses.models import Expense, ExpenseCategory
        from inventory.models import (
            FinishedProduct,
            RawMaterial,
            StockAdjustment,
            StockMovement,
        )
        from production.models import (
            Formula,
            FormulaIngredient,
            ProductionCompletionEntry,
            ProductionOrder,
            ProductionOrderIngredient,
        )
        from sales.models import (
            ClientDeliveryNote,
            ClientDeliveryNoteLine,
            ClientInvoice,
            ClientInvoiceLine,
            ClientPayment,
            SalesReceipt,
        )
        from suppliers.models import (
            PurchaseReceipt,
            Supplier,
            SupplierAccountPayment,
            SupplierAccountPaymentAllocation,
            SupplierDeliveryNote,
            SupplierDeliveryNoteLine,
            SupplierInvoice,
            SupplierPayment,
        )

        for model in [
            AuditLog,
            DocumentAttachment,
            SalesReceipt,
            ClientPayment,
            ClientInvoiceLine,
            ClientInvoice,
            ClientDeliveryNoteLine,
            ClientDeliveryNote,
            Client,
            PurchaseReceipt,
            SupplierAccountPaymentAllocation,
            SupplierAccountPayment,
            SupplierPayment,
            SupplierInvoice,
            SupplierDeliveryNoteLine,
            SupplierDeliveryNote,
            Supplier,
            Expense,
            ExpenseCategory,
            ProductionCompletionEntry,
            ProductionOrderIngredient,
            ProductionOrder,
            FormulaIngredient,
            Formula,
            StockMovement,
            StockAdjustment,
            FinishedProduct,
            RawMaterial,
            Settings,
            CompanyInformation,
            Profile,
        ]:
            model.objects.all().delete()

        User.objects.exclude(is_superuser=True).delete()
        self.stdout.write("  Wiped all ERP data.")

    # ─────────────────────────────────────────────────────────────────────────
    # Users & Profiles
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_users(self):
        from core.models import Profile

        users_spec = [
            ("admin", "Admin", "Sistem", "admin@erp.local", "administrator", True),
            (
                "storekeeper",
                "Amira",
                "Boudiaf",
                "amira@erp.local",
                "storekeeper",
                False,
            ),
            (
                "prod_mgr",
                "Karim",
                "Hadj",
                "karim@erp.local",
                "production_manager",
                False,
            ),
            ("sales1", "Nadia", "Belkacem", "nadia@erp.local", "sales_staff", False),
            (
                "accountant",
                "Youcef",
                "Mansouri",
                "youcef@erp.local",
                "accountant",
                False,
            ),
            ("manager", "Farid", "Chellali", "farid@erp.local", "manager", False),
        ]

        self.users = {}
        for username, first, last, email, role, is_staff in users_spec:
            user, _ = User.objects.get_or_create(
                username=username,
                defaults=dict(
                    first_name=first,
                    last_name=last,
                    email=email,
                    is_staff=is_staff,
                    is_superuser=is_staff,
                ),
            )
            user.set_password("erp1234!")
            user.save()
            Profile.objects.filter(user=user).update(role=role, department="Operations")
            self.users[role] = user

        self.stdout.write("  ✓ Users & Profiles")

    # ─────────────────────────────────────────────────────────────────────────
    # Company & Settings (singletons)
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_company(self):
        from core.models import CompanyInformation

        obj = CompanyInformation.load()
        obj.company_name = "Conserverie du Djurdjura SARL"
        obj.address = "Zone Industrielle Oued Aïssi, Tizi Ouzou, Algérie"
        obj.tax_registration_number = "099201600123456"
        obj.phone = "+213 26 22 11 00"
        obj.email = "contact@djurdjura-conserverie.dz"
        obj.bank_account_details = (
            "CPA — Agence Tizi Ouzou Centre\n"
            "RIB: 002 00006 0000123456789 50\n"
            "SWIFT: BNAADZDZXXX"
        )
        obj.save()
        self.stdout.write("  ✓ Company Information")

    def _seed_settings(self):
        from core.models import Settings

        s = Settings.load()
        s.operating_currency = "DZD"
        s.default_tax_rate = Decimal("19.00")
        s.expense_approval_threshold = Decimal("50000.00")
        s.stock_adjustment_threshold = Decimal("100000.00")
        s.high_value_delivery_threshold = Decimal("500000.00")
        s.production_overconsumption_tolerance_percent = Decimal("10.00")
        s.production_underyield_tolerance_percent = Decimal("10.00")
        s.production_reject_tolerance_percent = Decimal("5.00")
        s.default_payment_terms_days = 30
        s.low_stock_alert_enabled = True
        s.save()
        self.stdout.write("  ✓ System Settings")

    # ─────────────────────────────────────────────────────────────────────────
    # Suppliers
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_suppliers(self):
        from suppliers.models import Supplier

        specs = [
            (
                "SUP-001",
                "Société Agricole Berbère",
                "Hocine Aït Ouali",
                "+213 34 21 00 10",
                "sab@email.dz",
                "Route Nationale 12, Béjaïa",
                "099101600000111",
                30,
                "DZD",
            ),
            (
                "SUP-002",
                "SARL Emballages Maghrébins",
                "Fatima Zohra Kaci",
                "+213 21 88 77 66",
                "emballage@email.dz",
                "Rue des Artisans, Zone Ind. Rouiba",
                "099201600000222",
                45,
                "DZD",
            ),
            (
                "SUP-003",
                "Coopérative Oléicole de Béjaïa",
                "Mourad Aïssaoui",
                "+213 34 55 66 77",
                "coop.oleicole@dz",
                "Oued Ghir, Béjaïa",
                "099301600000333",
                60,
                "DZD",
            ),
            (
                "SUP-004",
                "EURL Chimie Industrielle",
                "Samira Hadjadj",
                "+213 21 44 33 22",
                "chimie.ind@email.dz",
                "Zone Ind. Bou Ismaïl, Tipaza",
                "099401600000444",
                30,
                "DZD",
            ),
            (
                "SUP-005",
                "Sucre & Dérivés SPA",
                "Tarek Benali",
                "+213 41 00 11 22",
                "sucre@email.dz",
                "Port d'Oran, Zone Franche",
                "099501600000555",
                15,
                "DZD",
            ),
        ]

        self.suppliers = {}
        for code, name, contact, phone, email, addr, tax, terms, cur in specs:
            sup, _ = Supplier.objects.get_or_create(
                code=code,
                defaults=dict(
                    name=name,
                    contact_person=contact,
                    phone=phone,
                    email=email,
                    address=addr,
                    tax_registration_number=tax,
                    payment_terms_days=terms,
                    currency=cur,
                    status="active",
                ),
            )
            self.suppliers[code] = sup

        self.stdout.write("  ✓ Suppliers (5)")

    # ─────────────────────────────────────────────────────────────────────────
    # Raw Materials
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_raw_materials(self):
        from inventory.models import RawMaterial

        specs = [
            # (code, name, category, uom, min_stock)
            ("RM-001", "Olives Mûres", "Fruits", "kg", 500),
            ("RM-002", "Sucre Cristallisé", "Additifs", "kg", 200),
            ("RM-003", "Acide Citrique", "Additifs", "kg", 20),
            ("RM-004", "Sel Fin", "Additifs", "kg", 50),
            ("RM-005", "Huile d'Olive Extra Vierge", "Huiles", "L", 100),
            ("RM-006", "Tomates Fraîches", "Légumes", "kg", 300),
            ("RM-007", "Piments Rouges", "Épices", "kg", 30),
            ("RM-008", "Ail", "Épices", "kg", 20),
            ("RM-009", "Bocaux Verre 250g", "Emballage", "pcs", 2000),
            ("RM-010", "Bocaux Verre 500g", "Emballage", "pcs", 1000),
            ("RM-011", "Couvercles Métalliques", "Emballage", "pcs", 3000),
            ("RM-012", "Étiquettes Autocollantes", "Emballage", "pcs", 5000),
            ("RM-013", "Cartons d'Expédition", "Emballage", "pcs", 200),
            ("RM-014", "Sorbate de Potassium", "Conservateurs", "kg", 5),
            ("RM-015", "Vinaigre Blanc", "Additifs", "L", 50),
        ]

        self.raw_materials = {}
        for code, name, cat, uom, min_s in specs:
            rm, _ = RawMaterial.objects.get_or_create(
                code=code,
                defaults=dict(
                    name=name,
                    category=cat,
                    unit_of_measure=uom,
                    minimum_stock_level=Decimal(str(min_s)),
                    current_stock=Decimal("0"),
                    status="active",
                ),
            )
            self.raw_materials[code] = rm

        self.stdout.write("  ✓ Raw Materials (15)")

    # ─────────────────────────────────────────────────────────────────────────
    # Finished Products
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_finished_products(self):
        from inventory.models import FinishedProduct

        specs = [
            # (code, name, category, uom, price, min_stock)
            ("FP-001", "Confiture d'Olives 250g", "Conserves", "pot", 320, 500),
            ("FP-002", "Pâte de Tomates 500g", "Conserves", "bocal", 180, 300),
            ("FP-003", "Olives Marinées 250g", "Olives", "pot", 250, 400),
            ("FP-004", "Harissa Maison 250g", "Épices", "pot", 195, 200),
            ("FP-005", "Huile d'Olive Aromatisée 1L", "Huiles", "bouteille", 850, 100),
        ]

        self.finished_products = {}
        for code, name, cat, uom, price, min_s in specs:
            fp, _ = FinishedProduct.objects.get_or_create(
                code=code,
                defaults=dict(
                    name=name,
                    category=cat,
                    unit_of_measure=uom,
                    sales_price=Decimal(str(price)),
                    minimum_stock_level=Decimal(str(min_s)),
                    current_stock=Decimal("0"),
                    status="active",
                ),
            )
            self.finished_products[code] = fp

        self.stdout.write("  ✓ Finished Products (5)")

    # ─────────────────────────────────────────────────────────────────────────
    # Formulas (Bills of Materials)
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_formulas(self):
        from production.models import Formula, FormulaIngredient

        rm = self.raw_materials
        fp = self.finished_products

        formulas_spec = [
            {
                "code": "FOR-001",
                "name": "Confiture d'Olives 250g — Batch 1000 pots",
                "product": fp["FP-001"],
                "output_qty": 1000,
                "output_unit": "pot",
                "ingredients": [
                    (rm["RM-001"], 280, "kg"),
                    (rm["RM-002"], 90, "kg"),
                    (rm["RM-003"], 2, "kg"),
                    (rm["RM-009"], 1000, "pcs"),
                    (rm["RM-011"], 1000, "pcs"),
                    (rm["RM-012"], 1000, "pcs"),
                ],
            },
            {
                "code": "FOR-002",
                "name": "Pâte de Tomates 500g — Batch 500 bocaux",
                "product": fp["FP-002"],
                "output_qty": 500,
                "output_unit": "bocal",
                "ingredients": [
                    (rm["RM-006"], 350, "kg"),
                    (rm["RM-004"], 5, "kg"),
                    (rm["RM-003"], 0.5, "kg"),
                    (rm["RM-014"], 0.2, "kg"),
                    (rm["RM-010"], 500, "pcs"),
                    (rm["RM-011"], 500, "pcs"),
                    (rm["RM-012"], 500, "pcs"),
                ],
            },
            {
                "code": "FOR-003",
                "name": "Olives Marinées 250g — Batch 1000 pots",
                "product": fp["FP-003"],
                "output_qty": 1000,
                "output_unit": "pot",
                "ingredients": [
                    (rm["RM-001"], 260, "kg"),
                    (rm["RM-004"], 8, "kg"),
                    (rm["RM-005"], 15, "L"),
                    (rm["RM-015"], 10, "L"),
                    (rm["RM-008"], 3, "kg"),
                    (rm["RM-009"], 1000, "pcs"),
                    (rm["RM-011"], 1000, "pcs"),
                    (rm["RM-012"], 1000, "pcs"),
                ],
            },
            {
                "code": "FOR-004",
                "name": "Harissa Maison 250g — Batch 500 pots",
                "product": fp["FP-004"],
                "output_qty": 500,
                "output_unit": "pot",
                "ingredients": [
                    (rm["RM-007"], 120, "kg"),
                    (rm["RM-008"], 10, "kg"),
                    (rm["RM-005"], 8, "L"),
                    (rm["RM-003"], 0.5, "kg"),
                    (rm["RM-004"], 3, "kg"),
                    (rm["RM-009"], 500, "pcs"),
                    (rm["RM-011"], 500, "pcs"),
                    (rm["RM-012"], 500, "pcs"),
                ],
            },
            {
                "code": "FOR-005",
                "name": "Huile d'Olive Aromatisée 1L — Batch 200 bouteilles",
                "product": fp["FP-005"],
                "output_qty": 200,
                "output_unit": "bouteille",
                "ingredients": [
                    (rm["RM-005"], 220, "L"),
                    (rm["RM-007"], 2, "kg"),
                    (rm["RM-008"], 1, "kg"),
                    (rm["RM-012"], 200, "pcs"),
                ],
            },
        ]

        self.formulas = {}
        for spec in formulas_spec:
            formula, created = Formula.objects.get_or_create(
                code=spec["code"],
                defaults=dict(
                    name=spec["name"],
                    finished_product=spec["product"],
                    output_quantity=Decimal(str(spec["output_qty"])),
                    output_unit=spec["output_unit"],
                    status="active",
                ),
            )
            if created:
                for rm_obj, qty, uom in spec["ingredients"]:
                    FormulaIngredient.objects.create(
                        formula=formula,
                        raw_material=rm_obj,
                        quantity_required=Decimal(str(qty)),
                        unit_of_measure=uom,
                    )
            self.formulas[spec["code"]] = formula

        self.stdout.write("  ✓ Formulas (5) with ingredients")

    # ─────────────────────────────────────────────────────────────────────────
    # Expense Categories
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_expense_categories(self):
        from expenses.models import ExpenseCategory

        cats = [
            ("Électricité & Eau", "Factures EGA et ADE"),
            ("Transport & Logistique", "Carburant, entretien véhicules, transporteurs"),
            ("Main d'Œuvre & Salaires", "Salaires, charges sociales"),
            ("Maintenance & Réparations", "Entretien équipements, pièces détachées"),
            ("Emballage & Consommables", "Cartons, ruban, étiquettes, EPI"),
            ("Loyer & Local", "Loyer atelier, entrepôt"),
            ("Frais Administratifs", "Fournitures bureau, courrier, impression"),
            ("Services Professionnels", "Comptable, avocat, certifications"),
            ("Marketing & Commercial", "Salons, publicité, échantillons"),
            ("Autres", "Dépenses diverses non classifiées"),
        ]

        self.expense_categories = {}
        for name, desc in cats:
            cat, _ = ExpenseCategory.objects.get_or_create(
                name=name, defaults=dict(description=desc, active=True)
            )
            self.expense_categories[name] = cat

        self.stdout.write("  ✓ Expense Categories (10)")

    # ─────────────────────────────────────────────────────────────────────────
    # Supplier Delivery Notes  (draft → validated triggers stock signals)
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_supplier_delivery_notes(self):
        from suppliers.models import SupplierDeliveryNote, SupplierDeliveryNoteLine

        admin = self.users["administrator"]
        sk = self.users["storekeeper"]
        sups = self.suppliers
        rm = self.raw_materials

        notes_spec = [
            # (note_number, supplier_code, delivery_date, lines)
            # lines: (rm_code, qty, uom, unit_price, batch)
            {
                "number": "DN-2026-001",
                "supplier": "SUP-001",
                "date": _today(-60),
                "lines": [
                    ("RM-001", 1200, "kg", Decimal("280.00"), "LOT-2026-A01"),
                    ("RM-002", 400, "kg", Decimal("95.00"), ""),
                ],
            },
            {
                "number": "DN-2026-002",
                "supplier": "SUP-002",
                "date": _today(-55),
                "lines": [
                    ("RM-009", 5000, "pcs", Decimal("12.50"), ""),
                    ("RM-010", 2000, "pcs", Decimal("18.00"), ""),
                    ("RM-011", 8000, "pcs", Decimal("4.50"), ""),
                    ("RM-012", 10000, "pcs", Decimal("2.80"), ""),
                    ("RM-013", 500, "pcs", Decimal("65.00"), ""),
                ],
            },
            {
                "number": "DN-2026-003",
                "supplier": "SUP-003",
                "date": _today(-45),
                "lines": [
                    ("RM-001", 800, "kg", Decimal("275.00"), "LOT-2026-B01"),
                    ("RM-005", 300, "L", Decimal("420.00"), ""),
                ],
            },
            {
                "number": "DN-2026-004",
                "supplier": "SUP-004",
                "date": _today(-40),
                "lines": [
                    ("RM-003", 50, "kg", Decimal("850.00"), ""),
                    ("RM-014", 20, "kg", Decimal("1200.00"), ""),
                    ("RM-004", 200, "kg", Decimal("45.00"), ""),
                ],
            },
            {
                "number": "DN-2026-005",
                "supplier": "SUP-005",
                "date": _today(-35),
                "lines": [
                    ("RM-002", 600, "kg", Decimal("92.00"), ""),
                ],
            },
            {
                "number": "DN-2026-006",
                "supplier": "SUP-001",
                "date": _today(-20),
                "lines": [
                    ("RM-001", 1000, "kg", Decimal("285.00"), "LOT-2026-C01"),
                    ("RM-006", 700, "kg", Decimal("65.00"), ""),
                    ("RM-007", 150, "kg", Decimal("310.00"), ""),
                    ("RM-008", 80, "kg", Decimal("220.00"), ""),
                    ("RM-015", 100, "L", Decimal("85.00"), ""),
                ],
            },
            {
                "number": "DN-2026-007",
                "supplier": "SUP-002",
                "date": _today(-10),
                "lines": [
                    ("RM-009", 3000, "pcs", Decimal("12.50"), ""),
                    ("RM-011", 5000, "pcs", Decimal("4.50"), ""),
                    ("RM-012", 8000, "pcs", Decimal("2.80"), ""),
                ],
            },
        ]

        self.delivery_notes = {}
        for spec in notes_spec:
            note, created = SupplierDeliveryNote.objects.get_or_create(
                note_number=spec["number"],
                defaults=dict(
                    supplier=sups[spec["supplier"]],
                    delivery_date=spec["date"],
                    status="draft",
                    created_by=sk,
                ),
            )
            if created:
                for rm_code, qty, uom, price, batch in spec["lines"]:
                    SupplierDeliveryNoteLine.objects.create(
                        delivery_note=note,
                        raw_material=rm[rm_code],
                        quantity_received=Decimal(str(qty)),
                        unit_of_measure=uom,
                        unit_price=price,
                        batch_number=batch,
                    )
                note.recalculate_total()
                # Transition draft → validated (triggers stock signal)
                _transition(
                    note,
                    status="validated",
                    validated_by=sk,
                    validated_at=timezone.now(),
                )
            self.delivery_notes[spec["number"]] = note

        self.stdout.write(
            "  ✓ Supplier Delivery Notes (7, all validated → stock updated)"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Stock Adjustments
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_stock_adjustments(self):
        from inventory.models import StockAdjustment

        admin = self.users["administrator"]
        sk = self.users["storekeeper"]
        rm = self.raw_materials

        specs = [
            # (target_type, rm_code, adj_type, qty, reason)
            (
                "raw_material",
                "RM-001",
                "decrease",
                15,
                "Pertes lors du tri — olives avariées éliminées",
            ),
            (
                "raw_material",
                "RM-002",
                "decrease",
                5,
                "Renversement accidentel lors du pesage",
            ),
            (
                "raw_material",
                "RM-006",
                "decrease",
                20,
                "Tomates détériorées — durée de conservation dépassée",
            ),
        ]

        for target_type, rm_code, adj_type, qty, reason in specs:
            if StockAdjustment.objects.filter(reason=reason).exists():
                continue
            adj = StockAdjustment.objects.create(
                raw_material=rm[rm_code] if target_type == "raw_material" else None,
                target_type=target_type,
                adjustment_type=adj_type,
                quantity=Decimal(str(qty)),
                reason=reason,
                status="draft",
                created_by=sk,
            )
            # Transition draft → approved (triggers stock signal)
            _transition(
                adj,
                status="approved",
                approved_by=admin,
                approved_at=timezone.now(),
            )

        self.stdout.write("  ✓ Stock Adjustments (3, all approved → stock updated)")

    # ─────────────────────────────────────────────────────────────────────────
    # Production Orders
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_production_orders(self):
        from production.models import (
            ProductionOrder,
            ProductionOrderIngredient,
            ProductionCompletionEntry,
        )

        pm = self.users["production_manager"]
        sk = self.users["storekeeper"]
        fp = self.finished_products
        formulas = self.formulas

        orders_spec = [
            # Completed order — FOR-001, 4000 pots confiture d'olives
            {
                "number": "PO-2026-001",
                "product": fp["FP-001"],
                "formula": formulas["FOR-001"],
                "planned_qty": 4000,
                "start": _today(-50),
                "end": _today(-47),
                "status_final": "completed",
                "actual_produced": Decimal("3960"),
                "rejected": Decimal("40"),
                "completion_date": _today(-47),
                "ingredients": [
                    # (rm_code, planned_qty, actual_qty)
                    (
                        "RM-001",
                        Decimal("1120"),
                        Decimal("1138"),
                    ),  # slight over-consumption
                    ("RM-002", Decimal("360"), Decimal("360")),
                    ("RM-003", Decimal("8"), Decimal("8")),
                    ("RM-009", Decimal("4000"), Decimal("4000")),
                    ("RM-011", Decimal("4000"), Decimal("4000")),
                    ("RM-012", Decimal("4000"), Decimal("4000")),
                ],
                "partial_entries": [],
            },
            # Completed order with partial entries — FOR-002, 1000 bocaux pâte tomates
            {
                "number": "PO-2026-002",
                "product": fp["FP-002"],
                "formula": formulas["FOR-002"],
                "planned_qty": 1000,
                "start": _today(-38),
                "end": _today(-34),
                "status_final": "completed",
                "actual_produced": Decimal("985"),
                "rejected": Decimal("15"),
                "completion_date": _today(-34),
                "ingredients": [
                    ("RM-006", Decimal("700"), Decimal("695")),
                    ("RM-004", Decimal("10"), Decimal("10")),
                    ("RM-003", Decimal("1"), Decimal("1")),
                    ("RM-014", Decimal("0.4"), Decimal("0.4")),
                    ("RM-010", Decimal("1000"), Decimal("1000")),
                    ("RM-011", Decimal("1000"), Decimal("1000")),
                    ("RM-012", Decimal("1000"), Decimal("1000")),
                ],
                # Two partial entries: 500 on day 1, 485 on day 2
                "partial_entries": [
                    {"qty": Decimal("500"), "rejected": Decimal("8"), "offset": -36},
                    {"qty": Decimal("485"), "rejected": Decimal("7"), "offset": -34},
                ],
            },
            # Completed order — FOR-003, 2000 pots olives marinées
            {
                "number": "PO-2026-003",
                "product": fp["FP-003"],
                "formula": formulas["FOR-003"],
                "planned_qty": 2000,
                "start": _today(-28),
                "end": _today(-25),
                "status_final": "completed",
                "actual_produced": Decimal("1980"),
                "rejected": Decimal("20"),
                "completion_date": _today(-25),
                "ingredients": [
                    ("RM-001", Decimal("520"), Decimal("522")),
                    ("RM-004", Decimal("16"), Decimal("16")),
                    ("RM-005", Decimal("30"), Decimal("30")),
                    ("RM-015", Decimal("20"), Decimal("20")),
                    ("RM-008", Decimal("6"), Decimal("6")),
                    ("RM-009", Decimal("2000"), Decimal("2000")),
                    ("RM-011", Decimal("2000"), Decimal("2000")),
                    ("RM-012", Decimal("2000"), Decimal("2000")),
                ],
                "partial_entries": [],
            },
            # In-progress order — FOR-004 Harissa (not yet completed)
            {
                "number": "PO-2026-004",
                "product": fp["FP-004"],
                "formula": formulas["FOR-004"],
                "planned_qty": 1000,
                "start": _today(-5),
                "end": None,
                "status_final": "in_progress",
                "actual_produced": Decimal("0"),
                "rejected": Decimal("0"),
                "completion_date": None,
                "ingredients": [
                    ("RM-007", Decimal("240"), Decimal("0")),
                    ("RM-008", Decimal("20"), Decimal("0")),
                    ("RM-005", Decimal("16"), Decimal("0")),
                    ("RM-003", Decimal("1"), Decimal("0")),
                    ("RM-004", Decimal("6"), Decimal("0")),
                    ("RM-009", Decimal("1000"), Decimal("0")),
                    ("RM-011", Decimal("1000"), Decimal("0")),
                    ("RM-012", Decimal("1000"), Decimal("0")),
                ],
                "partial_entries": [],
            },
            # Draft order — FOR-005 Huile aromatisée
            {
                "number": "PO-2026-005",
                "product": fp["FP-005"],
                "formula": formulas["FOR-005"],
                "planned_qty": 400,
                "start": _today(3),
                "end": _today(5),
                "status_final": "draft",
                "actual_produced": Decimal("0"),
                "rejected": Decimal("0"),
                "completion_date": None,
                "ingredients": [],
                "partial_entries": [],
            },
        ]

        self.production_orders = {}
        for spec in orders_spec:
            order, created = ProductionOrder.objects.get_or_create(
                order_number=spec["number"],
                defaults=dict(
                    product=spec["product"],
                    formula=spec["formula"],
                    planned_quantity=Decimal(str(spec["planned_qty"])),
                    planned_start_date=spec["start"],
                    planned_end_date=spec["end"],
                    priority="normal",
                    status="draft",
                    actual_quantity_produced=Decimal("0"),
                    rejected_quantity=Decimal("0"),
                    created_by=pm,
                ),
            )

            if not created:
                self.production_orders[spec["number"]] = order
                continue

            # ── Ingredient lines ──────────────────────────────────────────────
            rm = self.raw_materials
            for rm_code, planned_qty, actual_qty in spec.get("ingredients", []):
                ProductionOrderIngredient.objects.create(
                    production_order=order,
                    raw_material=rm[rm_code],
                    planned_quantity=planned_qty,
                    actual_quantity=actual_qty,
                )

            # ── Transition to target status ───────────────────────────────────
            final = spec["status_final"]

            if final == "draft":
                pass  # already draft

            elif final in ("confirmed", "in_progress", "completed"):
                _transition(order, status="confirmed")
                if final in ("in_progress", "completed"):
                    _transition(order, status="in_progress")

                    # Partial entries (credited immediately by signal)
                    for entry_spec in spec.get("partial_entries", []):
                        ProductionCompletionEntry.objects.create(
                            production_order=order,
                            quantity_produced=entry_spec["qty"],
                            rejected_quantity=entry_spec["rejected"],
                            recorded_by=pm,
                            recorded_at=timezone.now()
                            + timedelta(days=entry_spec["offset"]),
                            notes="Partial completion batch",
                        )

                    if final == "completed":
                        # Set final actuals before transitioning
                        order.actual_quantity_produced = spec["actual_produced"]
                        order.rejected_quantity = spec["rejected"]
                        order.completion_date = spec["completion_date"]
                        order.completed_by = pm
                        order.save(
                            update_fields=[
                                "actual_quantity_produced",
                                "rejected_quantity",
                                "completion_date",
                                "completed_by",
                            ]
                        )
                        # Transition → completed (triggers raw material deduction + FP credit)
                        _transition(order, status="completed")

            self.production_orders[spec["number"]] = order

        self.stdout.write(
            "  ✓ Production Orders (5: 3 completed, 1 in_progress, 1 draft → stock updated)"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Clients
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_clients(self):
        from clients.models import Client

        specs = [
            # (code, name, contact, phone, email, del_addr, bill_addr, tax, terms, credit_limit)
            (
                "CLI-001",
                "GMS Distribution Alger",
                "Rachid Khelil",
                "+213 21 30 40 50",
                "gms@distribution.dz",
                "Rue Hassiba Ben Bouali, Alger",
                "Alger Centre",
                "099601700001111",
                30,
                Decimal("2000000"),
            ),
            (
                "CLI-002",
                "Épicerie Centrale Sétif",
                "Meriem Boukhalfa",
                "+213 36 84 12 34",
                "epicerie.setif@dz",
                "Boulevard de l'ALN, Sétif",
                "Sétif",
                "099701700002222",
                45,
                Decimal("800000"),
            ),
            (
                "CLI-003",
                "Grossiste Bejaia Nord",
                "Omar Chentouf",
                "+213 34 67 89 01",
                "grossiste.bejaia@dz",
                "Zone Commerciale, Béjaïa",
                "Béjaïa",
                "099801700003333",
                30,
                Decimal("1500000"),
            ),
            (
                "CLI-004",
                "Supermarché Atlas Oran",
                "Djamila Rahmani",
                "+213 41 55 66 77",
                "atlas.oran@dz",
                "Boulevard Millénium, Oran",
                "Oran",
                "099901700004444",
                30,
                Decimal("3000000"),
            ),
            (
                "CLI-005",
                "Coopérative Tigzirt",
                "Amar Idir",
                "+213 26 91 23 45",
                "coop.tigzirt@dz",
                "Village Tigzirt, Tizi Ouzou",
                "Tizi Ouzou",
                "099001700005555",
                60,
                None,
            ),
        ]

        self.clients = {}
        for (
            code,
            name,
            contact,
            phone,
            email,
            del_addr,
            bill_addr,
            tax,
            terms,
            credit,
        ) in specs:
            cli, _ = Client.objects.get_or_create(
                code=code,
                defaults=dict(
                    name=name,
                    contact_person=contact,
                    phone=phone,
                    email=email,
                    delivery_address=del_addr,
                    billing_address=bill_addr,
                    tax_registration_number=tax,
                    payment_terms_days=terms,
                    credit_limit=credit,
                    currency="DZD",
                    status="active",
                ),
            )
            self.clients[code] = cli

        self.stdout.write("  ✓ Clients (5)")

    # ─────────────────────────────────────────────────────────────────────────
    # Client Delivery Notes  (draft → confirmed → dispatched → delivered)
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_client_delivery_notes(self):
        from sales.models import ClientDeliveryNote, ClientDeliveryNoteLine

        sales = self.users["sales_staff"]
        sk = self.users["storekeeper"]
        fp = self.finished_products
        cli = self.clients

        notes_spec = [
            {
                "number": "CDN-2026-001",
                "client": "CLI-001",
                "date": _today(-42),
                "final_status": "delivered",
                "lines": [
                    ("FP-001", 500, "pot", Decimal("320.00"), Decimal("0")),
                    ("FP-002", 300, "bocal", Decimal("180.00"), Decimal("0")),
                ],
            },
            {
                "number": "CDN-2026-002",
                "client": "CLI-002",
                "date": _today(-30),
                "final_status": "delivered",
                "lines": [
                    ("FP-001", 300, "pot", Decimal("335.00"), Decimal("5000")),
                    ("FP-003", 200, "pot", Decimal("265.00"), Decimal("0")),
                ],
            },
            {
                "number": "CDN-2026-003",
                "client": "CLI-003",
                "date": _today(-20),
                "final_status": "delivered",
                "lines": [
                    ("FP-001", 400, "pot", Decimal("320.00"), Decimal("0")),
                    ("FP-002", 200, "bocal", Decimal("180.00"), Decimal("0")),
                    ("FP-003", 150, "pot", Decimal("250.00"), Decimal("0")),
                ],
            },
            {
                "number": "CDN-2026-004",
                "client": "CLI-004",
                "date": _today(-12),
                "final_status": "dispatched",
                "lines": [
                    ("FP-001", 600, "pot", Decimal("315.00"), Decimal("0")),
                    ("FP-004", 200, "pot", Decimal("195.00"), Decimal("0")),
                ],
            },
            {
                "number": "CDN-2026-005",
                "client": "CLI-001",
                "date": _today(-5),
                "final_status": "dispatched",
                "lines": [
                    ("FP-002", 250, "bocal", Decimal("180.00"), Decimal("0")),
                    ("FP-003", 300, "pot", Decimal("255.00"), Decimal("0")),
                ],
            },
            {
                "number": "CDN-2026-006",
                "client": "CLI-005",
                "date": _today(-2),
                "final_status": "confirmed",
                "lines": [
                    ("FP-001", 100, "pot", Decimal("320.00"), Decimal("0")),
                ],
            },
        ]

        self.client_delivery_notes = {}
        for spec in notes_spec:
            note, created = ClientDeliveryNote.objects.get_or_create(
                note_number=spec["number"],
                defaults=dict(
                    client=cli[spec["client"]],
                    delivery_date=spec["date"],
                    status="draft",
                    created_by=sales,
                ),
            )
            if created:
                for fp_code, qty, uom, price, disc in spec["lines"]:
                    ClientDeliveryNoteLine.objects.create(
                        delivery_note=note,
                        product=fp[fp_code],
                        quantity=Decimal(str(qty)),
                        unit_of_measure=uom,
                        unit_price=price,
                        discount_amount=disc,
                    )
                note.recalculate_total()

                final = spec["final_status"]
                if final in ("confirmed", "dispatched", "delivered"):
                    _transition(note, status="confirmed")
                    if final in ("dispatched", "delivered"):
                        # Dispatch reduces FP stock
                        _transition(
                            note,
                            status="dispatched",
                            dispatched_by=sk,
                            dispatched_at=timezone.now(),
                        )
                        if final == "delivered":
                            _transition(note, status="delivered")

            self.client_delivery_notes[spec["number"]] = note

        self.stdout.write(
            "  ✓ Client Delivery Notes (6: 3 delivered, 2 dispatched, 1 confirmed → stock updated)"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Supplier Invoices
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_supplier_invoices(self):
        from suppliers.models import SupplierInvoice

        accountant = self.users["accountant"]
        dn = self.delivery_notes
        sups = self.suppliers

        inv_specs = [
            {
                "number": "SINV-2026-001",
                "supplier": "SUP-001",
                "date": _today(-58),
                "due": _today(-28),
                "dns": ["DN-2026-001"],
                "subtotal": Decimal("374000.00"),
                "tax": Decimal("71060.00"),
                "total": Decimal("445060.00"),
                "status": "issued",
            },
            {
                "number": "SINV-2026-002",
                "supplier": "SUP-002",
                "date": _today(-53),
                "due": _today(-8),
                "dns": ["DN-2026-002"],
                "subtotal": Decimal("151000.00"),
                "tax": Decimal("28690.00"),
                "total": Decimal("179690.00"),
                "status": "issued",
            },
            {
                "number": "SINV-2026-003",
                "supplier": "SUP-003",
                "date": _today(-43),
                "due": _today(17),
                "dns": ["DN-2026-003"],
                "subtotal": Decimal("346000.00"),
                "tax": Decimal("65740.00"),
                "total": Decimal("411740.00"),
                "status": "issued",
            },
            {
                "number": "SINV-2026-004",
                "supplier": "SUP-004",
                "date": _today(-38),
                "due": _today(-8),
                "dns": ["DN-2026-004"],
                "subtotal": Decimal("67000.00"),
                "tax": Decimal("12730.00"),
                "total": Decimal("79730.00"),
                "status": "issued",
            },
            {
                "number": "SINV-2026-005",
                "supplier": "SUP-001",
                "date": _today(-18),
                "due": _today(12),
                "dns": ["DN-2026-006"],
                "subtotal": Decimal("395700.00"),
                "tax": Decimal("75183.00"),
                "total": Decimal("470883.00"),
                "status": "issued",
            },
            {
                "number": "SINV-2026-006",
                "supplier": "SUP-002",
                "date": _today(-8),
                "due": _today(37),
                "dns": ["DN-2026-007"],
                "subtotal": Decimal("96000.00"),
                "tax": Decimal("18240.00"),
                "total": Decimal("114240.00"),
                "status": "issued",
            },
        ]

        self.supplier_invoices = {}
        for spec in inv_specs:
            inv, created = SupplierInvoice.objects.get_or_create(
                invoice_number=spec["number"],
                defaults=dict(
                    supplier=sups[spec["supplier"]],
                    invoice_date=spec["date"],
                    due_date=spec["due"],
                    subtotal=spec["subtotal"],
                    tax_amount=spec["tax"],
                    total_amount=spec["total"],
                    balance_due=spec["total"],
                    status="draft",
                    created_by=accountant,
                ),
            )
            if created:
                inv.delivery_notes.set([self.delivery_notes[n] for n in spec["dns"]])
                _transition(inv, status=spec["status"])
            self.supplier_invoices[spec["number"]] = inv

        self.stdout.write("  ✓ Supplier Invoices (6, all issued)")

    # ─────────────────────────────────────────────────────────────────────────
    # Supplier Payments  (Mode 1 direct + Mode 2 FIFO)
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_supplier_payments(self):
        from suppliers.models import (
            SupplierPayment,
            SupplierAccountPayment,
            SupplierAccountPaymentAllocation,
        )

        accountant = self.users["accountant"]
        invs = self.supplier_invoices

        # ── Mode 1: direct payment on SINV-2026-002 (fully paid) ─────────────
        p1, created = SupplierPayment.objects.get_or_create(
            invoice=invs["SINV-2026-002"],
            defaults=dict(
                payment_date=_today(-20),
                amount_paid=Decimal("179690.00"),
                payment_method="bank_transfer",
                reference="VIR-CPA-20042026-002",
                status="draft",
                created_by=accountant,
            ),
        )
        if created:
            _transition(p1, status="applied")

        # ── Mode 2: FIFO settlement covering SINV-001 fully + partial SINV-004 ─
        sap, created = SupplierAccountPayment.objects.get_or_create(
            payment_number="SAP-2026-001",
            defaults=dict(
                supplier=self.suppliers["SUP-001"],
                payment_date=_today(-15),
                total_amount=Decimal("445060.00"),
                payment_method="bank_transfer",
                bank_reference="VIR-CPA-25042026-FIFO01",
                notes="Règlement mensuel — couverture INV-001",
                status="draft",
                created_by=accountant,
            ),
        )
        if created:
            # FIFO allocation: fully cover SINV-2026-001
            SupplierAccountPaymentAllocation.objects.create(
                account_payment=sap,
                invoice=invs["SINV-2026-001"],
                amount_applied=Decimal("445060.00"),
            )
            # Apply (triggers receipt + balance recalc signal)
            _transition(sap, status="applied")

        # ── Mode 1: partial payment on SINV-2026-004 ─────────────────────────
        p2, created = SupplierPayment.objects.get_or_create(
            invoice=invs["SINV-2026-004"],
            defaults=dict(
                payment_date=_today(-5),
                amount_paid=Decimal("40000.00"),
                payment_method="cheque",
                reference="CHQ-00214",
                status="draft",
                created_by=accountant,
            ),
        )
        if created:
            _transition(p2, status="applied")

        self.stdout.write(
            "  ✓ Supplier Payments (Mode 1: 2 payments; Mode 2: 1 FIFO settlement → receipts generated)"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Client Invoices
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_client_invoices(self):
        from sales.models import ClientInvoice, ClientInvoiceLine

        accountant = self.users["accountant"]
        cdn = self.client_delivery_notes
        cli = self.clients
        fp = self.finished_products

        inv_specs = [
            {
                "number": "CINV-2026-001",
                "client": "CLI-001",
                "date": _today(-40),
                "due": _today(-10),
                "dns": ["CDN-2026-001"],
                "lines": [
                    ("FP-001", 500, "pot", Decimal("320.00"), Decimal("0")),
                    ("FP-002", 300, "bocal", Decimal("180.00"), Decimal("0")),
                ],
                "subtotal": Decimal("214000.00"),
                "tax_rate": Decimal("19.00"),
                "tax_amount": Decimal("40660.00"),
                "total": Decimal("254660.00"),
            },
            {
                "number": "CINV-2026-002",
                "client": "CLI-002",
                "date": _today(-28),
                "due": _today(17),
                "dns": ["CDN-2026-002"],
                "lines": [
                    ("FP-001", 300, "pot", Decimal("335.00"), Decimal("5000")),
                    ("FP-003", 200, "pot", Decimal("265.00"), Decimal("0")),
                ],
                "subtotal": Decimal("148500.00"),
                "tax_rate": Decimal("19.00"),
                "tax_amount": Decimal("28215.00"),
                "total": Decimal("176715.00"),
            },
            {
                "number": "CINV-2026-003",
                "client": "CLI-003",
                "date": _today(-18),
                "due": _today(12),
                "dns": ["CDN-2026-003"],
                "lines": [
                    ("FP-001", 400, "pot", Decimal("320.00"), Decimal("0")),
                    ("FP-002", 200, "bocal", Decimal("180.00"), Decimal("0")),
                    ("FP-003", 150, "pot", Decimal("250.00"), Decimal("0")),
                ],
                "subtotal": Decimal("202000.00"),
                "tax_rate": Decimal("19.00"),
                "tax_amount": Decimal("38380.00"),
                "total": Decimal("240380.00"),
            },
            {
                "number": "CINV-2026-004",
                "client": "CLI-004",
                "date": _today(-10),
                "due": _today(20),
                "dns": ["CDN-2026-004"],
                "lines": [
                    ("FP-001", 600, "pot", Decimal("315.00"), Decimal("0")),
                    ("FP-004", 200, "pot", Decimal("195.00"), Decimal("0")),
                ],
                "subtotal": Decimal("228000.00"),
                "tax_rate": Decimal("19.00"),
                "tax_amount": Decimal("43320.00"),
                "total": Decimal("271320.00"),
            },
        ]

        self.client_invoices = {}
        for spec in inv_specs:
            inv, created = ClientInvoice.objects.get_or_create(
                invoice_number=spec["number"],
                defaults=dict(
                    client=cli[spec["client"]],
                    invoice_date=spec["date"],
                    due_date=spec["due"],
                    subtotal=spec["subtotal"],
                    tax_rate=spec["tax_rate"],
                    tax_amount=spec["tax_amount"],
                    total_amount_due=spec["total"],
                    balance_due=spec["total"],
                    status="draft",
                    created_by=accountant,
                ),
            )
            if created:
                inv.delivery_notes.set([cdn[n] for n in spec["dns"]])
                for fp_code, qty, uom, price, disc in spec["lines"]:
                    ClientInvoiceLine.objects.create(
                        invoice=inv,
                        product=fp[fp_code],
                        quantity=Decimal(str(qty)),
                        unit_of_measure=uom,
                        unit_price=price,
                        discount_amount=disc,
                    )
                _transition(inv, status="issued")
                # Mark associated CDNs as invoiced
                for dn_num in spec["dns"]:
                    cdn[dn_num].status = "invoiced"
                    cdn[dn_num].save(update_fields=["status"])

            self.client_invoices[spec["number"]] = inv

        self.stdout.write("  ✓ Client Invoices (4, all issued)")

    # ─────────────────────────────────────────────────────────────────────────
    # Client Payments  (applied → triggers SalesReceipt signal)
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_client_payments(self):
        from sales.models import ClientPayment

        accountant = self.users["accountant"]
        invs = self.client_invoices

        # Full payment — CINV-2026-001
        p1, created = ClientPayment.objects.get_or_create(
            invoice=invs["CINV-2026-001"],
            defaults=dict(
                payment_date=_today(-15),
                amount_paid=Decimal("254660.00"),
                payment_method="bank_transfer",
                reference="VIR-CLI001-15042026",
                status="draft",
                created_by=accountant,
            ),
        )
        if created:
            _transition(p1, status="applied")

        # Partial payment 1 — CINV-2026-002 (50%)
        p2, created = ClientPayment.objects.get_or_create(
            invoice=invs["CINV-2026-002"],
            defaults=dict(
                payment_date=_today(-10),
                amount_paid=Decimal("88357.50"),
                payment_method="cheque",
                reference="CHQ-CLI002-0088",
                status="draft",
                created_by=accountant,
            ),
        )
        if created:
            _transition(p2, status="applied")

        # Partial payment 2 — CINV-2026-002 (remaining 50%)
        p3, created = ClientPayment.objects.get_or_create(
            invoice=invs["CINV-2026-002"],
            amount_paid=Decimal("88357.50"),
            defaults=dict(
                payment_date=_today(-2),
                payment_method="bank_transfer",
                reference="VIR-CLI002-24042026",
                status="draft",
                created_by=accountant,
            ),
        )
        if created:
            _transition(p3, status="applied")

        # Partial payment — CINV-2026-003 (first instalment)
        p4, created = ClientPayment.objects.get_or_create(
            invoice=invs["CINV-2026-003"],
            defaults=dict(
                payment_date=_today(-5),
                amount_paid=Decimal("120190.00"),
                payment_method="bank_transfer",
                reference="VIR-CLI003-21042026",
                status="draft",
                created_by=accountant,
            ),
        )
        if created:
            _transition(p4, status="applied")

        # CINV-2026-004 — no payment yet (freshly issued)

        self.stdout.write(
            "  ✓ Client Payments (4 payments: 1 full, 1 split x2, 1 partial → sales receipts generated)"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Expenses
    # ─────────────────────────────────────────────────────────────────────────

    def _seed_expenses(self):
        from expenses.models import Expense

        accountant = self.users["accountant"]
        admin = self.users["administrator"]
        cats = self.expense_categories

        expense_specs = [
            # (date_offset, category_name, description, amount, method, ref, status, approved_by)
            (
                -45,
                "Électricité & Eau",
                "Facture Sonelgaz — Mars 2026",
                Decimal("28500.00"),
                "bank_transfer",
                "SON-2026-0312",
                "validated",
                None,
            ),
            (
                -45,
                "Électricité & Eau",
                "Facture ADE eau — Mars 2026",
                Decimal("4200.00"),
                "bank_transfer",
                "ADE-2026-0312",
                "validated",
                None,
            ),
            (
                -40,
                "Transport & Logistique",
                "Carburant livraison — semaine 12",
                Decimal("9800.00"),
                "cash",
                "TCH-0082",
                "validated",
                None,
            ),
            (
                -38,
                "Maintenance & Réparations",
                "Remplacement joint pompe remplissage",
                Decimal("15600.00"),
                "cash",
                "FAC-MAINT-001",
                "validated",
                None,
            ),
            (
                -35,
                "Emballage & Consommables",
                "Ruban adhésif, films étirable — stock mois",
                Decimal("7300.00"),
                "cash",
                "FCT-EMB-0044",
                "validated",
                None,
            ),
            (
                -30,
                "Loyer & Local",
                "Loyer atelier production — Avril 2026",
                Decimal("85000.00"),
                "bank_transfer",
                "LOY-AVR-2026",
                "validated",
                admin,
            ),
            (
                -28,
                "Main d'Œuvre & Salaires",
                "Salaires personnel production — Mars 2026",
                Decimal("312000.00"),
                "bank_transfer",
                "PAY-MAR-2026",
                "validated",
                admin,
            ),
            (
                -22,
                "Services Professionnels",
                "Honoraires cabinet comptable — T1 2026",
                Decimal("45000.00"),
                "cheque",
                "FCOMP-T1-2026",
                "validated",
                None,
            ),
            (
                -18,
                "Transport & Logistique",
                "Frais transporteur externe livraison Oran",
                Decimal("18500.00"),
                "bank_transfer",
                "TRS-ORN-002",
                "validated",
                None,
            ),
            (
                -15,
                "Frais Administratifs",
                "Fournitures bureau — résine, encre, ramettes",
                Decimal("3850.00"),
                "cash",
                "FAC-BURO-023",
                "validated",
                None,
            ),
            (
                -12,
                "Marketing & Commercial",
                "Participation Salon Agro-alimentaire Alger 2026",
                Decimal("120000.00"),
                "bank_transfer",
                "SALON-2026-001",
                "validated",
                admin,
            ),
            (
                -10,
                "Électricité & Eau",
                "Facture Sonelgaz — Avril 2026",
                Decimal("31200.00"),
                "bank_transfer",
                "SON-2026-0412",
                "validated",
                None,
            ),
            (
                -8,
                "Maintenance & Réparations",
                "Entretien préventif ligne embouteillage",
                Decimal("22000.00"),
                "cash",
                "FAC-MAINT-002",
                "validated",
                None,
            ),
            (
                -5,
                "Transport & Logistique",
                "Carburant livraison — semaine 17",
                Decimal("8600.00"),
                "cash",
                "TCH-0098",
                "validated",
                None,
            ),
            (
                -3,
                "Emballage & Consommables",
                "Gants nitrile, masques production — stock",
                Decimal("5900.00"),
                "cash",
                "FCT-EPI-0011",
                "validated",
                None,
            ),
            (
                -2,
                "Autres",
                "Frais enregistrement marque — INAPI",
                Decimal("35000.00"),
                "bank_transfer",
                "INAPI-2026-078",
                "draft",
                None,
            ),
            (
                -1,
                "Main d'Œuvre & Salaires",
                "Salaires personnel production — Avril 2026",
                Decimal("318000.00"),
                "bank_transfer",
                "PAY-AVR-2026",
                "draft",
                None,
            ),
        ]

        for (
            offset,
            cat_name,
            desc,
            amount,
            method,
            ref,
            status,
            approved_by,
        ) in expense_specs:
            if Expense.objects.filter(reference_number=ref).exists():
                continue
            exp = Expense.objects.create(
                expense_date=_today(offset),
                category=cats[cat_name],
                description=desc,
                amount=amount,
                currency="DZD",
                payment_method=method,
                reference_number=ref,
                status=status,
                created_by=accountant,
                approved_by=approved_by,
                approved_at=timezone.now() if approved_by else None,
            )

        self.stdout.write("  ✓ Expenses (17: 15 validated, 2 pending approval)")
