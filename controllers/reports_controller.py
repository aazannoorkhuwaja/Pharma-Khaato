from models import ReportsModel


class ReportsController:
    def __init__(self, model: ReportsModel | None = None):
        self.model = model or ReportsModel()

    def daily_sales(self, selected_date):
        return self.model.daily_sales(selected_date)

    def credit_collections(self, selected_date):
        return self.model.credit_collections(selected_date)

    def expiry_alert(self, days=60):
        return self.model.expiry_alert(days)

    def reorder_stock(self):
        return self.model.reorder_stock()

    @staticmethod
    def spreadsheet_text(value):
        from core.export_safety import spreadsheet_text
        return spreadsheet_text(value)

    def audit_log(self, limit=50):
        return self.model.audit_log(limit)

    def export_report(self, path, sections):
        """Save report sections as an Excel-ready CSV at the path the user chose."""
        return self.model.export_report(path, sections)

    def open_dues_total(self):
        """Customer credit still owed across all customers, in rupees (Decimal)."""
        return self.model.open_dues_total()

    @staticmethod
    def _signed_in_employee():
        from ui.app.state.session_state import SessionState
        return (SessionState.get_instance().current_user or {}).get("id")

    def _require_owner(self):
        """The role is read from Employee, never trusted from the session's copy."""
        employee_id = self._signed_in_employee()
        if employee_id is None or not self.model.is_owner(employee_id):
            raise PermissionError("Only the shop owner can see profit.")

    def profit(self, start_date, end_date):
        self._require_owner()
        return self.model.profit(start_date, end_date)
