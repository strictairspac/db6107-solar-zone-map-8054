from src.config.resources import engine
from src.services import claims, warranty


def new_warranty(data, user):
    with engine.begin() as db:
        return warranty.create(db, data, user["username"])


def new_claim_list(data, user):
    with engine.begin() as db:
        return claims.open_list(db, data, user["username"])


def open_screen(list_id, user):
    with engine.begin() as db:
        return claims.current_screen(db, list_id, user["username"])


def confirm_screen(list_id, data, user):
    with engine.begin() as db:
        return claims.confirm_screen(db, list_id, user["username"], data.expected_screen_no)
