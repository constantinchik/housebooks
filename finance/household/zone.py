"""The household's time zone, for people without one of their own."""


def default_zone():
    """The admin's choice (Admin → Household), else FINANCE_TIMEZONE, else UTC."""
    from .settings import zone
    return zone()
