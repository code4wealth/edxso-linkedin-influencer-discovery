from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from app.config import get_settings
from app.routes.runs import router

app = FastAPI(title="EDXSO LinkedIn School Influencer Discovery Tool")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[get_settings().frontend_origin],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)
app.include_router(router)


@app.get("/", include_in_schema=False)
def dashboard() -> RedirectResponse:
    return RedirectResponse(url=get_settings().frontend_origin)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": "Invalid request fields or values."})


@app.get("/health")
def health() -> dict[str, str]:
    """Report process liveness without querying the database or a provider."""
    return {"status": "ok"}
