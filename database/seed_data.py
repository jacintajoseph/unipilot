from sqlalchemy.orm import Session
from database.repositories import get_profile, get_settings

def seed_database(db: Session, force: bool = False):
    """
    Initializes default empty profile and setting record.
    Zero fake subjects, zero fake logs, zero fake marks.
    App starts completely empty for the student to configure.
    """
    get_profile(db)
    get_settings(db)
