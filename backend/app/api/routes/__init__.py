from app.api.routes.admin import auth_router as admin_auth_router, router as admin_router
from app.api.routes.accounts import router as accounts_router
from app.api.routes.chat import router as chat_router
from app.api.routes.conversations import router as conversations_router
from app.api.routes.documents import router as documents_router
from app.api.routes.forecasts import router as forecasts_router
from app.api.routes.locations import router as locations_router
from app.api.routes.weather import router as weather_router

__all__ = ["accounts_router", "admin_auth_router", "admin_router", "chat_router", "conversations_router", "documents_router", "forecasts_router", "locations_router", "weather_router"]
