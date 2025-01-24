import uvicorn
from app.api.routes.routes_m import router as main_router
from app.api.routes.health_tracking import router as health_router
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

# Create FastAPI app
app = FastAPI(title="Wellness Backend API")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins in development
    allow_credentials=False,  # Must be False if allow_origins=["*"]
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
app.mount("/static", StaticFiles(directory="app/static"), name="static")

# Include routers
app.include_router(main_router, prefix="/api")
app.include_router(health_router, prefix="/api/health")

# Serve index.html at root
@app.get("/")
async def read_index():
    return FileResponse('app/static/index.html')

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8080,
        reload=True  # Enable auto-reload during development
    )