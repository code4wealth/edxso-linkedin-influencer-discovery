from fastapi import FastAPI

app = FastAPI(title="EDXSO LinkedIn School Influencer Discovery Tool")


@app.get("/health")
def health() -> dict[str, str]:
    """Report process liveness without querying the database or a provider."""
    return {"status": "ok"}
