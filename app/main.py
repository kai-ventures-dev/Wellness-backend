from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api.routes import routes_m
from api.routes import health_tracking

app = FastAPI()

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(routes_m.router, prefix="/api")
app.include_router(health_tracking.router, prefix="/api/health") 