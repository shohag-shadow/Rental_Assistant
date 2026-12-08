"""SQLAlchemy models.

Importing this package registers every model on ``Base.metadata`` so
``create_all`` and Alembic autogeneration see the complete schema.
"""

from api.models.chat.model import Chat
from api.models.property.model import Property
from api.models.user.model import User

__all__ = ["Chat", "Property", "User"]
