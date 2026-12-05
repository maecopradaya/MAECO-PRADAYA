  
from fastapi import FastAPI

app = FastAPI(
    title="MAECO API",
    description="Batik Production Optimizer Backend",
    version="1.0.0"
)


@app.get("/")
def home():
    return {
        "application": "MAECO",
        "message": "MAECO Backend is running",
        "status": "success"
    }


@app.get("/health")
def health():
    return {
        "service": "MAECO",
        "status": "healthy"
    }
