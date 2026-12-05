from models import AuthModel


class AuthController:
    def __init__(self, model: AuthModel | None = None):
        self.model = model or AuthModel()

    def sign_in_overview(self):
        """This shop's name, backup and open shifts for the sign-in screen (call off the UI thread)."""
        return self.model.sign_in_overview()

    def enroll_owner_recovery(self, username, password):
        return self.model.enroll_owner_recovery(username.strip(), password)

    def recover_owner_access(self, username, code, password):
        return self.model.recover_owner_access(username.strip(), code, password)

    def login(self, username: str, password: str):
        return self.model.login(username.strip(), password)

    def register_initial_admin(self, username: str, password: str, first_name: str, last_name: str):
        return self.model.register_initial_admin(username.strip(), password, first_name.strip(), last_name.strip())

    def complete_initial_setup(self, username, password, first_name, last_name, settings):
        return self.model.complete_initial_setup(username.strip(), password, first_name.strip(), last_name.strip(), settings)

    def employees(self):
        return self.model.employees()

    def create_employee(self, username, password, first_name, last_name, occupation, actor_id=None):
        return self.model.create_employee(username.strip(), password, first_name.strip(), last_name.strip(), occupation, actor_id=actor_id)

    def reset_password(self, employee_id: int, new_password: str, actor_id=None):
        return self.model.reset_password(employee_id, new_password, actor_id=actor_id)
