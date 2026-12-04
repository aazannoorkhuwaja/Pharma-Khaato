from pathlib import Path

from core import receipt_service


def _mock_settings(monkeypatch, selected="standard_80"):
    values = {
        "receipt_template": selected,
        "pharmacy_name": "Demo Pharmacy",
        "slogan": "Care Close to Home",
        "address": "Main Road",
        "phone": "03001234567",
        "license_number": "LIC-123",
        "ntn_number": "NTN-456",
        "receipt_footer": "Get well soon",
    }

    def fake_get_many(keys, defaults=None):
        defaults = defaults or {}
        return {key: values.get(key, defaults.get(key, "")) for key in keys}

    monkeypatch.setattr(
        receipt_service.SettingsService,
        "get_many",
        staticmethod(fake_get_many),
    )


def _render(monkeypatch, template):
    _mock_settings(monkeypatch, template)
    return receipt_service.generate_invoice_text(
        77,
        "Walk-in Customer",
        [{"name": "Panadol 500mg", "qty": 2, "price": 50.0}],
        total=100.0,
        tax=0.0,
        discount=0.0,
        payment_method="Cash",
        cashier_name="Admin",
        amount_received=200.0,
        change=100.0,
    )


def test_all_receipt_templates_render(monkeypatch):
    keys = [row[0] for row in receipt_service.get_receipt_template_options()]
    assert len(keys) == 5
    for key in keys:
        output = _render(monkeypatch, key)
        assert "Demo Pharmacy" in output
        assert "100.00" in output
        assert "Panadol" in output


def test_compact_receipt_uses_narrow_width(monkeypatch):
    output = _render(monkeypatch, "compact_58")
    assert max(len(line) for line in output.splitlines()) <= 32


def test_professional_receipt_has_structured_heading(monkeypatch):
    output = _render(monkeypatch, "professional_80")
    assert "SALES RECEIPT" in output
    assert "Amount received" in output
    assert "Change" in output


def test_tax_invoice_receipt_exposes_regulatory_fields(monkeypatch):
    output = _render(monkeypatch, "tax_invoice_80")
    assert "TAX INVOICE" in output
    assert "Licence: LIC-123" in output
    assert "NTN: NTN-456" in output


def test_unknown_saved_template_falls_back_safely(monkeypatch):
    output = _render(monkeypatch, "not-a-template")
    assert "Invoice ID:" in output


def test_receipt_renderer_uses_one_batched_settings_read(monkeypatch):
    calls = []

    def fake_get_many(keys, defaults=None):
        calls.append(tuple(keys))
        defaults = defaults or {}
        return {key: defaults.get(key, "") for key in keys}

    monkeypatch.setattr(receipt_service.SettingsService, "get_many", staticmethod(fake_get_many))
    receipt_service.generate_invoice_text(
        1,
        "Walk-in Customer",
        [{"name": "Test", "qty": 1, "price": 10}],
        total=10,
        tax=0,
        discount=0,
    )
    assert len(calls) == 1


def test_saved_receipt_uses_committed_tender_and_cashier(monkeypatch, tmp_path, fresh_db):
    _mock_settings(monkeypatch, "professional_80")
    monkeypatch.setattr(
        receipt_service.PathManager,
        "get_receipts_dir",
        staticmethod(lambda: str(tmp_path)),
    )
    monkeypatch.setattr(
        receipt_service,
        "_purchase_receipt_context",
        lambda purchase_id, payment, cashier: ("Easypaisa", "Sara Khan"),
    )

    path = receipt_service.generate_invoice_file(
        88,
        "Walk-in Customer",
        [{"name": "Panadol 500mg", "qty": 1, "price": 50.0}],
        total=50.0,
        tax=0.0,
        discount=0.0,
        # Historical caller may still pass Cash-vs-Credit class here. The file
        # must use the immutable Purchase context instead.
        payment_method="Cash",
        cashier_name="Cashier",
        template="professional_80",
    )

    assert path is not None
    text = Path(path).read_text(encoding="utf-8")
    assert "Payment:  Easypaisa" in text
    assert "Cashier: Sara Khan" in text


def test_unavailable_configured_printer_fails_safely(monkeypatch):
    monkeypatch.setattr(receipt_service, "available_printers", lambda: [])
    monkeypatch.setattr(
        receipt_service.SettingsService,
        "get_setting",
        staticmethod(lambda key, default=None: "Missing Thermal Printer" if key == "preferred_printer" else default),
    )
    assert receipt_service.print_receipt_spooler("TEST RECEIPT") is False


def test_long_names_and_address_wrap_instead_of_being_cut(monkeypatch):
    """Field test (v2.5.1): "Augmentin 625mg Tablet" printed as "Augmentin 625mg T"
    and a long shop address lost its city."""
    keys = [row[0] for row in receipt_service.get_receipt_template_options()]
    for key in keys:
        _mock_settings(monkeypatch, key)
        monkeypatch.setattr(receipt_service.SettingsService, "get_many", staticmethod(
            lambda wanted, defaults=None: {k: {
                "receipt_template": key, "pharmacy_name": "Demo Pharmacy",
                "address": "Shop 4, Main Boulevard, Gulberg III, Lahore Cantonment",
                "receipt_footer": "Medicines can be returned within 7 days with this receipt",
            }.get(k, (defaults or {}).get(k, "")) for k in wanted}))
        output = receipt_service.generate_invoice_text(
            9, "Walk-in Customer",
            [{"name": "Augmentin 625mg Tablet", "qty": 2, "price": 45.5},
             {"name": "Amoxicillin 500mg Capsule", "qty": 1, "price": 12.0}],
            total=103.0, tax=0.0, discount=0.0, payment_method="Cash", cashier_name="Admin")
        width = 32 if key == "compact_58" else 42
        lines = output.splitlines()
        assert max(len(line) for line in lines) <= width, key
        text = " ".join(" ".join(lines).split())
        for words in ("Augmentin 625mg", "Tablet", "Amoxicillin 500mg", "Capsule",
                      "Lahore Cantonment", "with this receipt"):
            assert words in text, (key, words)
        # Amounts stay on the item's first line, beside the start of its name.
        first = next(line for line in lines if line.startswith("Augmentin"))
        assert "91.00" in first or key == "compact_58"
