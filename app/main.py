from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api.routes import routes_m
from api.routes import health_tracking
from api.routes import questions_generator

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
app.include_router(questions_generator.router, prefix="/api/questions") 